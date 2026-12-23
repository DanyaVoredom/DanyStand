"""Shared SQLite account registry used by every game version."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time


def _hash_password(password: str, salt: bytes | None = None, n=16384, r=8, p=1):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=32
    )
    return base64.b64encode(salt).decode(), base64.b64encode(dk).decode()


def _check_password(password: str, cfg: dict) -> bool:
    try:
        salt = base64.b64decode(cfg["salt"])
        expected = base64.b64decode(cfg["hash"])
        dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(cfg.get("n", 16384)),
            r=int(cfg.get("r", 8)),
            p=int(cfg.get("p", 1)),
            dklen=len(expected),
        )
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


class Accounts:
    def __init__(self, db_path: str, admin_path: str | None = None):
        self.db_path = db_path
        self.admin_path = admin_path
        self.lock = threading.RLock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.admin = None
        if admin_path and os.path.exists(admin_path):
            try:
                with open(admin_path) as fh:
                    self.admin = json.load(fh)
            except Exception:
                self.admin = None
        with self.lock:
            self._init_schema()
            self._ensure_admin()

    def _init_schema(self):
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                uid TEXT NOT NULL UNIQUE,
                nickname TEXT NOT NULL,
                auth_key TEXT UNIQUE,
                is_admin INTEGER NOT NULL DEFAULT 0,
                password TEXT,
                created_at INTEGER NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_accounts_nickname
                ON accounts(nickname COLLATE NOCASE);
            CREATE TABLE IF NOT EXISTS identities (
                identity_key TEXT PRIMARY KEY,
                account_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        if self._meta("next_account") is None:
            self._set_meta("next_account", "2")
        self.conn.commit()

    def _meta(self, key):
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_meta(self, key, value):
        self.conn.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def _admin_nickname_from_file(self):
        return str((self.admin or {}).get("nickname") or "")

    def _ensure_admin(self):
        nick = self._admin_nickname_from_file()
        if not nick:
            return
        row = self.conn.execute("SELECT * FROM accounts WHERE id='dev'").fetchone()
        if row is None:
            self.conn.execute(
                "INSERT INTO accounts(id,uid,nickname,auth_key,is_admin,password,created_at) "
                "VALUES('dev','dev',?,'admin',1,?,?)",
                (
                    nick,
                    json.dumps(self.admin, separators=(",", ":"))
                    if self.admin
                    else None,
                    int(time.time() * 1000),
                ),
            )
        else:
            self.conn.execute(
                "UPDATE accounts SET nickname=?, auth_key='admin', is_admin=1, password=? "
                "WHERE id='dev'",
                (
                    nick,
                    json.dumps(self.admin, separators=(",", ":"))
                    if self.admin
                    else None,
                ),
            )
        self.conn.commit()

    def reload_admin(self):
        if self.admin_path and os.path.exists(self.admin_path):
            try:
                with open(self.admin_path) as fh:
                    self.admin = json.load(fh)
            except Exception:
                pass
        with self.lock:
            self._ensure_admin()

    @staticmethod
    def _row_to_account(row):
        if row is None:
            return None
        return {
            "id": row["id"],
            "uid": row["uid"],
            "nickname": row["nickname"],
            "auth_key": row["auth_key"],
            "is_admin": bool(row["is_admin"]),
            "created_at": row["created_at"],
        }

    def get_account(self, account_id: str):
        if not account_id:
            return None
        with self.lock:
            return self._row_to_account(
                self.conn.execute(
                    "SELECT * FROM accounts WHERE id=?", (account_id,)
                ).fetchone()
            )

    def account_by_nickname(self, nickname: str):
        nickname = (nickname or "").strip()
        if not nickname:
            return None
        with self.lock:
            return self._row_to_account(
                self.conn.execute(
                    "SELECT * FROM accounts WHERE nickname=? COLLATE NOCASE",
                    (nickname,),
                ).fetchone()
            )

    def _new_account(
        self, nickname: str, auth_key: str | None = None, name: str | None = None
    ):
        with self.lock:
            while True:
                num = int(self._meta("next_account") or 2)
                self._set_meta("next_account", num + 1)
                aid = f"p{num:06d}"
                if not self.conn.execute(
                    "SELECT 1 FROM accounts WHERE id=?", (aid,)
                ).fetchone():
                    break
            uid = str(100000 + num)
            shown = (name or nickname or f"Player{num:06d}")[:32]
            self.conn.execute(
                "INSERT INTO accounts(id,uid,nickname,auth_key,is_admin,password,created_at) "
                "VALUES(?,?,?,?,0,NULL,?)",
                (aid, uid, shown, auth_key, int(time.time() * 1000)),
            )
            return self.get_account(aid)

    def _password_config(self, account_id: str):
        row = self.conn.execute(
            "SELECT password FROM accounts WHERE id=?", (account_id,)
        ).fetchone()
        if not row or not row["password"]:
            return None
        try:
            return json.loads(row["password"])
        except Exception:
            return None

    def login_or_register(self, nickname: str, password: str):
        nickname = (nickname or "").strip()[:32]
        if not nickname or not password:
            return None
        admin_nick = self._admin_nickname_from_file()
        if admin_nick and nickname.lower() == admin_nick.lower():
            return None
        with self.lock:
            acc = self.account_by_nickname(nickname)
            if acc is not None:
                cfg = self._password_config(acc["id"])
                if cfg and _check_password(password, cfg):
                    return acc
                return None
            row = self.conn.execute(
                "SELECT * FROM accounts WHERE auth_key=?",
                ("password:" + nickname.lower(),),
            ).fetchone()
            if row is not None:
                acc = self._row_to_account(row)
                cfg = self._password_config(acc["id"]) if acc else None
                if cfg and _check_password(password, cfg):
                    return acc
                return None
            acc = self._new_account(nickname, "password:" + nickname.lower(), nickname)
            salt, digest = _hash_password(password)
            cfg = {
                "algo": "scrypt",
                "n": 16384,
                "r": 8,
                "p": 1,
                "salt": salt,
                "hash": digest,
            }
            self.conn.execute(
                "UPDATE accounts SET password=? WHERE id=?",
                (json.dumps(cfg, separators=(",", ":")), acc["id"]),
            )
            self.conn.commit()
            return self.get_account(acc["id"])

    def identity_login_or_register(self, key: str, name: str | None = None):
        key = key or "default"
        with self.lock:
            row = self.conn.execute(
                "SELECT account_id FROM identities WHERE identity_key=?", (key,)
            ).fetchone()
            if row:
                return self.get_account(row["account_id"])
            acc = self._new_account(key, None, name)
            self.conn.execute(
                "INSERT INTO identities(identity_key,account_id) VALUES(?,?)",
                (key, acc["id"]),
            )
            self.conn.commit()
            return acc

    def create_account(
        self, account_id, uid, nickname, auth_key=None, password=None, is_admin=False
    ):
        with self.lock:
            existing = self.get_account(account_id)
            if existing:
                return existing
            self.conn.execute(
                "INSERT INTO accounts(id,uid,nickname,auth_key,is_admin,password,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    account_id,
                    uid,
                    nickname,
                    auth_key,
                    1 if is_admin else 0,
                    json.dumps(password, separators=(",", ":")) if password else None,
                    int(time.time() * 1000),
                ),
            )
            self.conn.commit()
            return self.get_account(account_id)

    def bootstrap_player(self, p: dict):
        """Import a pre-multiversion player (e.g. 0.11.0 players.json) once."""
        if not p:
            return None
        pid = p.get("id")
        if not pid or pid == "dev":
            return None
        with self.lock:
            existing = self.get_account(pid)
            if existing:
                return existing
            if self.account_by_nickname(p.get("name", "")):
                return self.account_by_nickname(p.get("name", ""))
            if (
                p.get("auth_key")
                and self.conn.execute(
                    "SELECT 1 FROM accounts WHERE auth_key=?", (p["auth_key"],)
                ).fetchone()
            ):
                return None
            self.conn.execute(
                "INSERT OR IGNORE INTO accounts(id,uid,nickname,auth_key,is_admin,password,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    pid,
                    p.get("uid", pid),
                    p.get("name", pid),
                    p.get("auth_key"),
                    1 if p.get("is_admin") else 0,
                    json.dumps(p.get("password"), separators=(",", ":"))
                    if p.get("password")
                    else None,
                    int(p.get("registration_date", int(time.time() * 1000))),
                ),
            )
            self.conn.commit()
            return self.get_account(pid)

    def set_nickname(self, account_id: str, nickname: str):
        nickname = (nickname or "").strip()[:32]
        if not nickname or account_id == "dev":
            return False
        with self.lock:
            row = self.conn.execute(
                "SELECT 1 FROM accounts WHERE nickname=? COLLATE NOCASE AND id != ?",
                (nickname, account_id),
            ).fetchone()
            if row:
                return False
            self.conn.execute(
                "UPDATE accounts SET nickname=? WHERE id=?", (nickname, account_id)
            )
            self.conn.commit()
            return True

    def verify_admin(self, password: str) -> bool:
        if not self.admin or not password:
            return False
        return _check_password(password, self.admin)

    def admin_nickname(self) -> str:
        return self._admin_nickname_from_file()

    def admin_account(self):
        with self.lock:
            self._ensure_admin()
            return self.get_account("dev")
