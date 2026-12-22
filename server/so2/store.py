"""Tiny JSON-backed store for the prototype server."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import uuid


class Store:
    def __init__(self, path: str, admin_path: str | None = None):
        self.path = path
        self.admin_path = admin_path or os.path.join(
            os.path.dirname(os.path.abspath(path)), "admin.json"
        )
        self.lock = threading.RLock()
        self.data = {"players": {}, "tickets": {}, "next_player": 1}
        if os.path.exists(path):
            try:
                with open(path) as fh:
                    self.data = json.load(fh)
            except Exception:
                pass
        self.data.setdefault("players", {})
        self.data.setdefault("tickets", {})
        self.data.setdefault("next_player", 1)
        self.data.setdefault("clans", {})
        self.data.setdefault("lobbies", {})
        self.data.setdefault("next_item", 1)
        self.data.setdefault("next_clan", 1)
        self.admin = None
        if os.path.exists(self.admin_path):
            try:
                with open(self.admin_path) as fh:
                    self.admin = json.load(fh)
            except Exception:
                self.admin = None

    def save(self):
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(self.data, fh, indent=1)
            os.replace(tmp, self.path)

    def _new_player(self, key: str, name: str | None = None, is_admin: bool = False):
        pid = f"p{self.data['next_player']:06d}"
        self.data["next_player"] += 1
        now = int(time.time() * 1000)
        p = {
            "id": pid,
            "uid": str(100000 + int(pid[1:])),
            "name": name or f"Player{pid[1:]}",
            "auth_key": key,
            "is_admin": bool(is_admin),
            "avatar_id": "",
            "time_in_game": 0,
            "registration_date": now,
            "logout_date": 0,
            "online_status": 1,
            "attributes": {},
            "currencies": {"101": 10000, "102": 1000},
            "items": [],
            "stats": {},
            "achievements": {},
            "storage": {},
        }
        self.data["players"][pid] = p
        return p

    def player_by_token(self, token: str, name: str | None = None):
        """Get or create a player for an auth token (e.g. test token / Google authCode)."""
        key = token or "default"
        with self.lock:
            for p in self.data["players"].values():
                if p.get("auth_key") == key:
                    return p
            p = self._new_player(key, name)
            self.save()
            return p

    @staticmethod
    def _hash_password(password: str, salt: bytes | None = None):
        salt = salt or secrets.token_bytes(16)
        dk = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32
        )
        return base64.b64encode(salt).decode(), base64.b64encode(dk).decode()

    @staticmethod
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

    def login_or_register(self, nickname: str, password: str):
        """Login by nickname/password; register automatically if the nickname is new."""
        nickname = (nickname or "").strip()[:32]
        if not nickname or not password:
            return None
        key = "password:" + nickname.lower()
        with self.lock:
            for p in self.data["players"].values():
                if p.get("auth_key") == key:
                    if self._check_password(password, p.get("password", {})):
                        return p
                    return None
            if any(
                p.get("name", "").lower() == nickname.lower()
                for p in self.data["players"].values()
            ):
                return None
            salt, digest = self._hash_password(password)
            p = self._new_player(key, nickname)
            p["password"] = {
                "algo": "scrypt",
                "n": 16384,
                "r": 8,
                "p": 1,
                "salt": salt,
                "hash": digest,
            }
            self.save()
            return p

    def verify_admin(self, password: str) -> bool:
        if not self.admin or not password:
            return False
        try:
            salt = base64.b64decode(self.admin["salt"])
            expected = base64.b64decode(self.admin["hash"])
            dk = hashlib.scrypt(
                password.encode("utf-8"),
                salt=salt,
                n=int(self.admin.get("n", 16384)),
                r=int(self.admin.get("r", 8)),
                p=int(self.admin.get("p", 1)),
                dklen=len(expected),
            )
            return hmac.compare_digest(dk, expected)
        except Exception:
            return False

    def admin_nickname(self) -> str:
        return str((self.admin or {}).get("nickname") or "")

    def admin_player(self):
        """Get or create the single admin player described by admin.json."""
        nick = self.admin_nickname()
        if not nick:
            return None
        with self.lock:
            for p in self.data["players"].values():
                if p.get("is_admin"):
                    p["name"] = nick
                    return p
            p = self._new_player("admin", nick, is_admin=True)
            self.save()
            return p

    def create_ticket(self, player_id: str) -> str:
        with self.lock:
            ticket = "t_" + uuid.uuid4().hex[:24]
            self.data["tickets"][ticket] = {"player_id": player_id, "time": time.time()}
            self.save()
            return ticket

    def player_by_ticket(self, ticket: str):
        with self.lock:
            t = self.data["tickets"].get(ticket)
            if not t:
                return None
            return self.data["players"].get(t["player_id"])

    def get_player(self, player_id: str):
        with self.lock:
            return self.data["players"].get(player_id)

    def all_players(self):
        with self.lock:
            return list(self.data["players"].values())
