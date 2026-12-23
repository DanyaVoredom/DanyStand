#!/usr/bin/env python3
"""DanyStand Telegram bot: distributes APK files stored in the DanyStand channel.

Hosted on j6. Telegram Bot API is accessed through a fixed Telegram endpoint IP
with proper SNI because the device resolver/route to api.telegram.org is broken.
"""

import http.client
import json
import os
import socket
import ssl
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("DS_BOT_CONFIG", os.path.join(HERE, "config.json"))
STATE_PATH = os.environ.get("DS_BOT_STATE", os.path.join(HERE, "state.json"))
API_HOST = "api.telegram.org"
API_IPS = [
    "149.154.167.220",
    "149.154.167.221",
    "149.154.166.110",
]
API_TIMEOUT = 45


class TgHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, ip, timeout=API_TIMEOUT):
        ctx = ssl.create_default_context()
        super().__init__(ip, 443, timeout=timeout, context=ctx)
        self._api_host = API_HOST

    def connect(self):
        sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self._api_host)


def log(msg):
    print(time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg), flush=True)


class Bot:
    def __init__(self, config):
        self.cfg = config
        self.token = config["token"]
        self.offset = 0
        self.load_state()
        self.ip_index = 0

    def load_state(self):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                st = json.load(f)
            self.offset = int(st.get("offset", 0))
        except Exception:
            self.offset = 0

    def save_state(self):
        try:
            tmp = STATE_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"offset": self.offset}, f)
            os.replace(tmp, STATE_PATH)
        except Exception as e:
            log("state save error: %r" % (e,))

    def api(self, method, payload=None, timeout=API_TIMEOUT):
        body = json.dumps(payload or {}).encode("utf-8")
        last_err = None
        order = API_IPS[self.ip_index :] + API_IPS[: self.ip_index]
        for ip in order:
            conn = None
            try:
                conn = TgHTTPSConnection(ip, timeout=timeout)
                conn.request(
                    "POST",
                    "/bot%s/%s" % (self.token, method),
                    body=body,
                    headers={
                        "Host": API_HOST,
                        "Content-Type": "application/json",
                        "Content-Length": str(len(body)),
                        "Connection": "close",
                    },
                )
                resp = conn.getresponse()
                raw = resp.read()
                data = json.loads(raw.decode("utf-8"))
                if not data.get("ok"):
                    raise RuntimeError("api %s: %s" % (method, data))
                if ip != API_IPS[self.ip_index]:
                    self.ip_index = API_IPS.index(ip)
                return data.get("result")
            except Exception as e:
                last_err = e
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
        raise RuntimeError("telegram api failed %s: %r" % (method, last_err))

    def version_rows(self):
        rows = []
        for item in self.cfg.get("versions", []):
            v = item["version"]
            rows.append(
                [
                    {
                        "text": "APK %s" % v,
                        "callback_data": "apk:%s" % v,
                    }
                ]
            )
        links = []
        if self.cfg.get("site_url"):
            links.append({"text": "Сайт", "url": self.cfg["site_url"]})
        if self.cfg.get("channel_invite"):
            links.append({"text": "Канал", "url": self.cfg["channel_invite"]})
        if links:
            rows.append(links)
        return rows

    def main_keyboard(self):
        return {"inline_keyboard": self.version_rows()}

    def send_message(
        self, chat_id, text, reply_markup=None, reply_to=None, disable_preview=True
    ):
        payload = {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": disable_preview,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        if reply_to:
            payload["reply_to_message_id"] = reply_to
            payload["allow_sending_without_reply"] = True
        return self.api("sendMessage", payload)

    def find_version(self, version):
        for item in self.cfg.get("versions", []):
            if item.get("version") == version:
                return item
        return None

    def send_apk(self, chat_id, version, reply_to=None):
        item = self.find_version(version)
        if not item:
            self.send_message(
                chat_id,
                "Версия %s не найдена. Используй /versions." % version,
                reply_to=reply_to,
            )
            return
        caption = (
            "DanyStand %s\n"
            "Размер: %s\n"
            "SHA-256: %s\n\n"
            "Установи APK и запусти клиент. Вход выполняется в окне DanyStand (ник + пароль)."
        ) % (item["version"], item.get("size_text", ""), item.get("sha256", ""))
        channel_id = self.cfg.get("channel_id")
        msg_id = item.get("channel_message_id")
        if channel_id and msg_id:
            try:
                self.api(
                    "copyMessage",
                    {
                        "chat_id": chat_id,
                        "from_chat_id": channel_id,
                        "message_id": int(msg_id),
                        "caption": caption,
                    },
                )
                log("sent APK %s to %s via copyMessage" % (version, chat_id))
                return
            except Exception as e:
                log("copyMessage failed %s: %r" % (version, e))
        text = "APK DanyStand %s временно недоступен в боте. Скачай с сайта:\n%s" % (
            version,
            self.cfg.get("site_url", ""),
        )
        self.send_message(chat_id, text, reply_to=reply_to)

    def handle_message(self, msg):
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            return
        text = (msg.get("text") or "").strip()
        low = text.lower()
        if low.startswith("/start"):
            args = text.split()[1:]
            out = (
                "Привет! Это бот DanyStand — приватного сервера Standoff 2.\n\n"
                "Доступные клиенты: 0.10.11, 0.11.0, 0.12.0, 0.15.6, 0.26.0.\n"
                "Выбери версию — пришлю APK прямо в чат.\n\n"
                "Сервер: 185.105.117.230:2222 (RPC), UDP 5055 (Photon).\n"
                "Вход в игре: ник + пароль в окне DanyStand (регистрация автоматическая)."
            )
            if args and self.find_version(args[0]):
                self.send_apk(chat_id, args[0], reply_to=msg.get("message_id"))
            else:
                self.send_message(
                    chat_id,
                    out,
                    reply_markup=self.main_keyboard(),
                    reply_to=msg.get("message_id"),
                )
        elif low.startswith("/help"):
            out = (
                "Команды:\n"
                "/start — меню и выбор версии\n"
                "/apk — список APK\n"
                "/versions — версии и SHA-256\n"
                "/status — адрес сервера\n"
                "/site — ссылка на сайт\n"
                "/channel — ссылка на канал"
            )
            self.send_message(chat_id, out, reply_to=msg.get("message_id"))
        elif low.startswith("/apk") or low.startswith("/versions"):
            self.send_message(
                chat_id,
                "Выбери версию DanyStand:",
                reply_markup=self.main_keyboard(),
                reply_to=msg.get("message_id"),
            )
        elif low.startswith("/status"):
            out = (
                "DanyStand сервер онлайн.\n"
                "RPC: 185.105.117.230:2222\n"
                "Photon: 185.105.117.230:5055/UDP\n"
                "Клиенты: 0.10.11, 0.11.0, 0.12.0, 0.15.6, 0.26.0"
            )
            self.send_message(chat_id, out, reply_to=msg.get("message_id"))
        elif low.startswith("/site"):
            url = self.cfg.get("site_url") or "сайт скоро будет доступен"
            self.send_message(chat_id, url, reply_to=msg.get("message_id"))
        elif low.startswith("/channel"):
            url = self.cfg.get("channel_invite") or "канал DanyStand"
            self.send_message(chat_id, url, reply_to=msg.get("message_id"))
        elif text.startswith("/"):
            self.send_message(
                chat_id,
                "Неизвестная команда. Используй /apk, чтобы выбрать версию.",
                reply_markup=self.main_keyboard(),
                reply_to=msg.get("message_id"),
            )

    def handle_callback(self, cb):
        cb_id = cb.get("id")
        data = cb.get("data") or ""
        msg = cb.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        try:
            self.api("answerCallbackQuery", {"callback_query_id": cb_id})
        except Exception as e:
            log("answerCallbackQuery error: %r" % (e,))
        if chat_id is None:
            return
        if data.startswith("apk:"):
            self.send_apk(chat_id, data.split(":", 1)[1])
        elif data == "menu":
            self.send_message(
                chat_id, "Выбери версию DanyStand:", reply_markup=self.main_keyboard()
            )

    def run(self):
        try:
            self.api(
                "setMyCommands",
                {
                    "commands": [
                        {"command": "start", "description": "Меню и APK"},
                        {"command": "apk", "description": "Скачать APK"},
                        {"command": "versions", "description": "Версии и SHA-256"},
                        {"command": "status", "description": "Статус сервера"},
                        {"command": "site", "description": "Сайт DanyStand"},
                        {"command": "channel", "description": "Telegram-канал"},
                        {"command": "help", "description": "Помощь"},
                    ]
                },
            )
            site_url = (self.cfg.get("site_url") or "").strip()
            if site_url.startswith("https://"):
                try:
                    self.api(
                        "setChatMenuButton",
                        {
                            "menu_button": {
                                "type": "web_app",
                                "text": "DanyStand",
                                "web_app": {"url": site_url},
                            }
                        },
                    )
                except Exception as e:
                    log("menu button warning: %r" % (e,))
            me = self.api("getMe")
            log("bot started @%s id=%s" % (me.get("username"), me.get("id")))
        except Exception as e:
            log("startup warning: %r" % (e,))
        while True:
            try:
                updates = self.api(
                    "getUpdates",
                    {
                        "offset": self.offset,
                        "timeout": 25,
                        "allowed_updates": ["message", "callback_query"],
                    },
                    timeout=35,
                )
                for upd in updates or []:
                    uid = int(upd.get("update_id", 0))
                    if uid >= self.offset:
                        self.offset = uid + 1
                        self.save_state()
                    if "message" in upd:
                        try:
                            self.handle_message(upd["message"])
                        except Exception as e:
                            log("message error: %r" % (e,))
                    elif "callback_query" in upd:
                        try:
                            self.handle_callback(upd["callback_query"])
                        except Exception as e:
                            log("callback error: %r" % (e,))
            except Exception as e:
                log("poll error: %r" % (e,))
                time.sleep(3)


def main():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        log("config load error %s: %r" % (CONFIG_PATH, e))
        sys.exit(1)
    Bot(cfg).run()


if __name__ == "__main__":
    main()
