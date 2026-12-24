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
        self.channel_posts = {}
        self.obb_channel_posts = {}
        self.load_state()
        self.ip_index = 0

    def load_state(self):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                st = json.load(f)
            self.offset = int(st.get("offset", 0))
            self.channel_posts = dict(st.get("channel_posts") or {})
            self.obb_channel_posts = dict(st.get("obb_channel_posts") or {})
        except Exception:
            self.offset = 0
            self.channel_posts = {}
            self.obb_channel_posts = {}

    def save_state(self):
        try:
            tmp = STATE_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "offset": self.offset,
                        "channel_posts": self.channel_posts,
                        "obb_channel_posts": self.obb_channel_posts,
                    },
                    f,
                )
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

    def versions_text(self):
        return ", ".join(
            str(item.get("version", ""))
            for item in self.cfg.get("versions", [])
            if item.get("version")
        )

    def version_rows(self):
        rows = []
        for item in self.cfg.get("versions", []):
            v = item["version"]
            rows.append(
                [
                    {
                        "text": "APK %s" % v,
                        "callback_data": "apk:%s" % v,
                    },
                    {
                        "text": "OBB %s" % v,
                        "callback_data": "obb:%s" % v,
                    },
                ]
            )
        links = []
        if self.cfg.get("site_url"):
            links.append({"text": "Сайт", "url": self.cfg["site_url"]})
        if self.cfg.get("channel_invite"):
            links.append({"text": "Канал", "url": self.cfg["channel_invite"]})
        if links:
            rows.append(links)
        rows.append([{"text": "Проверка и VT", "callback_data": "proof"}])
        rows.append([{"text": "Баг-репорт", "callback_data": "bug"}])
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
            "Установи APK, затем скачай OBB этой версии кнопкой ниже и положи его по пути из сообщения OBB. "
            "Вход в игре: ник и пароль в окне DanyStand."
        ) % (item["version"], item.get("size_text", ""), item.get("sha256", ""))
        channel_id = self.cfg.get("channel_id")
        keyboard = {
            "inline_keyboard": [
                [
                    {"text": "OBB %s" % version, "callback_data": "obb:%s" % version},
                    {"text": "Проверка и VT", "callback_data": "proof"},
                ]
            ]
        }
        candidates = []
        mapped = self.channel_posts.get(version)
        if mapped:
            candidates.append(mapped)
        if item.get("channel_message_id"):
            candidates.append(item.get("channel_message_id"))
        for msg_id in candidates:
            if not (channel_id and msg_id):
                continue
            try:
                self.api(
                    "copyMessage",
                    {
                        "chat_id": chat_id,
                        "from_chat_id": channel_id,
                        "message_id": int(msg_id),
                        "caption": caption,
                        "reply_markup": keyboard,
                    },
                )
                log("sent APK %s to %s via copyMessage" % (version, chat_id))
                return
            except Exception as e:
                log("copyMessage failed %s id=%s: %r" % (version, msg_id, e))
        text = "APK DanyStand %s временно недоступен в боте. Скачай с сайта:\n%s" % (
            version,
            self.cfg.get("site_url", ""),
        )
        self.send_message(chat_id, text, reply_to=reply_to)

    def send_obb(self, chat_id, version, reply_to=None):
        item = self.find_version(version)
        if not item:
            self.send_message(
                chat_id,
                "Версия %s не найдена. Используй /versions." % version,
                reply_to=reply_to,
            )
            return
        caption = (
            "DanyStand %s OBB\n"
            "Размер: %s\n"
            "SHA-256: %s\n\n"
            "Путь: %s\n\n"
            "Сначала установи APK. Папка создается после установки, имя файла не менять."
        ) % (
            item["version"],
            item.get("obb_size_text", ""),
            item.get("obb_sha256", ""),
            item.get("obb_path", ""),
        )
        channel_id = self.cfg.get("channel_id")
        keyboard = {
            "inline_keyboard": [
                [
                    {"text": "APK %s" % version, "callback_data": "apk:%s" % version},
                    {"text": "Проверка и VT", "callback_data": "proof"},
                ]
            ]
        }
        candidates = []
        mapped = self.obb_channel_posts.get(version)
        if mapped:
            candidates.append(mapped)
        if item.get("obb_channel_message_id"):
            candidates.append(item.get("obb_channel_message_id"))
        for msg_id in candidates:
            if not (channel_id and msg_id):
                continue
            try:
                self.api(
                    "copyMessage",
                    {
                        "chat_id": chat_id,
                        "from_chat_id": channel_id,
                        "message_id": int(msg_id),
                        "caption": caption,
                        "reply_markup": keyboard,
                    },
                )
                log("sent OBB %s to %s via copyMessage" % (version, chat_id))
                return
            except Exception as e:
                log("copyMessage failed OBB %s id=%s: %r" % (version, msg_id, e))
        self.send_message(
            chat_id,
            "OBB DanyStand %s временно недоступен в боте. Повтори позже." % version,
            reply_to=reply_to,
        )

    def send_proof(self, chat_id, reply_to=None):
        lines = ["Проверка файлов DanyStand", ""]
        lines.append("APK собраны из официальных файлов и подписаны ключом DanyStand.")
        lines.append("Внутри есть Frida gadget для входа в клиент, на него 2 движка дают generic-срабатывания.")
        cert = self.cfg.get("cert_sha256")
        if cert:
            lines.append("Сертификат подписи SHA-256: %s" % cert)
        repo = self.cfg.get("repo_url")
        if repo:
            lines.append("Исходники: %s" % repo)
        lines.append("")
        lines.append("VirusTotal:")
        keyboard_rows = []
        for item in self.cfg.get("versions", []):
            v = item.get("version")
            pair = []
            vt_apk = item.get("vt_apk")
            vt_obb = item.get("vt_obb")
            if vt_apk:
                lines.append("%s APK: %s" % (v, vt_apk))
                if item.get("vt_apk_note"):
                    lines.append(item["vt_apk_note"])
                pair.append({"text": "VT APK %s" % v, "url": vt_apk})
            if vt_obb:
                lines.append("%s OBB: %s" % (v, vt_obb))
                pair.append({"text": "VT OBB %s" % v, "url": vt_obb})
            if pair:
                keyboard_rows.append(pair)
        if repo:
            keyboard_rows.append([{"text": "GitHub", "url": repo}])
        lines.append("")
        lines.append("SHA-256:")
        for item in self.cfg.get("versions", []):
            v = item.get("version")
            lines.append("%s APK: %s" % (v, item.get("sha256", "")))
            if item.get("obb_sha256"):
                lines.append("%s OBB: %s" % (v, item["obb_sha256"]))
        lines.append("")
        lines.append("Сверь SHA-256 после скачивания. Если хеш не совпал, файл не устанавливай.")
        markup = {"inline_keyboard": keyboard_rows} if keyboard_rows else None
        self.send_message(chat_id, "\n".join(lines), reply_markup=markup, reply_to=reply_to)

    def send_bug_help(self, chat_id, reply_to=None):
        self.send_message(
            chat_id,
            "Баг-репорт\n\n"
            "Опиши проблему одним сообщением:\n"
            "/bug текст проблемы\n\n"
            "Можно прикрепить скриншот: отправь фото с подписью /bug и описанием.",
            reply_to=reply_to,
        )

    def handle_bug_report(self, msg, chat_id, report):
        admin_id = self.cfg.get("admin_chat_id")
        if not admin_id:
            log("bug report: admin_chat_id is not configured")
            self.send_message(
                chat_id,
                "Баг-репорт временно недоступен.",
                reply_to=msg.get("message_id"),
            )
            return
        admin_id = int(admin_id)
        sender = msg.get("from") or {}
        username = sender.get("username")
        first_name = sender.get("first_name") or ""
        who = ("@" + username) if username else (first_name or "пользователь")
        uid = sender.get("id") or chat_id
        text = "Баг-репорт от %s (id %s)\n\n%s" % (who, uid, report)
        self.send_message(admin_id, text)
        media_keys = ("photo", "document", "video", "animation", "audio", "voice", "sticker")
        if any(msg.get(k) for k in media_keys):
            try:
                self.api(
                    "copyMessage",
                    {
                        "chat_id": admin_id,
                        "from_chat_id": chat_id,
                        "message_id": msg.get("message_id"),
                    },
                )
            except Exception as e:
                log("bug report media copy failed: %r" % (e,))
        self.send_message(
            chat_id,
            "Баг-репорт отправлен. Спасибо.",
            reply_to=msg.get("message_id"),
        )
        log("bug report forwarded from %s (%s)" % (who, uid))

    def handle_message(self, msg):
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            return
        text = (msg.get("text") or msg.get("caption") or "").strip()
        low = text.lower()
        if low.startswith("/start"):
            args = text.split()[1:]
            arg = args[0].lower() if args else ""
            if arg == "bug":
                self.send_bug_help(chat_id, msg.get("message_id"))
                return
            if arg in ("proof", "vt", "check"):
                self.send_proof(chat_id, reply_to=msg.get("message_id"))
                return
            versions = self.versions_text()
            out = (
                "Привет! Это бот DanyStand, приватный сервер Standoff 2.\n\n"
                "Доступные клиенты: %s.\n"
                "Выбери APK или OBB, файл придет прямо в чат.\n\n"
                "Вход в игре: ник и пароль в окне DanyStand (регистрация автоматическая).\n"
                "Проверка файлов и VirusTotal: кнопка Проверка и VT.\n"
                "Нашёл баг? Отправь /bug и опиши проблему." % versions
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
                "/start - меню и выбор версии\n"
                "/apk - список APK\n"
                "/versions - версии и SHA-256\n"
                "/status - статус DanyStand\n"
                "/proof - проверка файлов и VirusTotal\n"
                "/bug - сообщить о баге\n"
                "/site - ссылка на сайт\n"
                "/channel - ссылка на канал"
            )
            self.send_message(chat_id, out, reply_to=msg.get("message_id"))
        elif low.startswith("/bug"):
            report = text[4:].strip()
            if not report:
                self.send_bug_help(chat_id, msg.get("message_id"))
            else:
                self.handle_bug_report(msg, chat_id, report)
        elif low.startswith("/apk") or low.startswith("/versions"):
            self.send_message(
                chat_id,
                "Выбери версию и тип файла DanyStand:",
                reply_markup=self.main_keyboard(),
                reply_to=msg.get("message_id"),
            )
        elif low.startswith("/proof"):
            self.send_proof(chat_id, reply_to=msg.get("message_id"))
        elif low.startswith("/status"):
            out = "DanyStand работает.\nДоступные версии: %s." % self.versions_text()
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

    def handle_channel_post(self, post):
        text = (post.get("text") or post.get("caption") or "").strip()
        first = text.splitlines()[0].strip() if text else ""
        msg_id = post.get("message_id")
        chat = post.get("chat") or {}
        chat_id = chat.get("id")
        if first.startswith("DanyStand "):
            parts = first.split("DanyStand ", 1)[1].strip().split()
            ver = parts[0] if parts else ""
            if self.find_version(ver) and msg_id:
                if len(parts) >= 2 and parts[1].upper() == "OBB":
                    self.obb_channel_posts[ver] = int(msg_id)
                    log("channel OBB mapping %s -> message %s" % (ver, msg_id))
                else:
                    self.channel_posts[ver] = int(msg_id)
                    log("channel APK mapping %s -> message %s" % (ver, msg_id))
                self.save_state()
        elif first.startswith("Релиз первых 3 версий DanyStand"):
            if msg_id and chat_id:
                try:
                    self.api(
                        "pinChatMessage",
                        {
                            "chat_id": chat_id,
                            "message_id": msg_id,
                            "disable_notification": True,
                        },
                    )
                    log("pinned release post message %s" % msg_id)
                except Exception as e:
                    log("pin release failed: %r" % (e,))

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
        elif data.startswith("obb:"):
            self.send_obb(chat_id, data.split(":", 1)[1])
        elif data == "proof":
            self.send_proof(chat_id)
        elif data == "menu":
            self.send_message(
                chat_id, "Выбери версию DanyStand:", reply_markup=self.main_keyboard()
            )
        elif data == "bug":
            self.send_bug_help(chat_id)

    def run(self):
        try:
            self.api(
                "setMyCommands",
                {
                    "commands": [
                        {"command": "start", "description": "Меню и APK"},
                        {"command": "apk", "description": "Скачать APK"},
                        {"command": "versions", "description": "Версии и SHA-256"},
                        {"command": "status", "description": "Статус DanyStand"},
                        {"command": "proof", "description": "Проверка файлов и VirusTotal"},
                        {"command": "bug", "description": "Сообщить о баге"},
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
                        "allowed_updates": ["message", "callback_query", "channel_post"],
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
                    elif "channel_post" in upd:
                        try:
                            self.handle_channel_post(upd["channel_post"])
                        except Exception as e:
                            log("channel_post error: %r" % (e,))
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
