#!/usr/bin/env python3
"""Activate the prepared DanyStand release at 2026-12-24 10:00 MSK."""

import datetime
import http.client
import json
import os
import shutil
import signal
import socket
import ssl
import time

HOME = os.path.expanduser("~")
BASE = os.path.join(HOME, "danystand")
STAGE = os.path.join(BASE, "stage")
LIVE_SITE = os.path.join(BASE, "site", "public")
STAGE_SITE = os.path.join(STAGE, "site_public")
LIVE_BOT = os.path.join(BASE, "bot")
STAGE_BOT = os.path.join(STAGE, "bot")
DONE = os.path.join(BASE, "release.done")
BACKUP = os.path.join(BASE, "backup_pre_release")
TZ = datetime.timezone(datetime.timedelta(hours=3), "MSK")
TARGET = datetime.datetime(2026, 12, 24, 10, 0, 0, tzinfo=TZ)

API_HOST = "api.telegram.org"
API_IPS = ["149.154.167.220", "149.154.167.221", "149.154.166.110"]


class TgHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, ip, timeout=20):
        ctx = ssl.create_default_context()
        super().__init__(ip, 443, timeout=timeout, context=ctx)
        self._api_host = API_HOST

    def connect(self):
        sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self._api_host)


def log(msg):
    print(time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg), flush=True)


def tg_api(token, method, payload):
    body = json.dumps(payload).encode("utf-8")
    last_err = None
    for ip in API_IPS:
        conn = None
        try:
            conn = TgHTTPSConnection(ip)
            conn.request(
                "POST",
                "/bot%s/%s" % (token, method),
                body=body,
                headers={
                    "Host": API_HOST,
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                    "Connection": "close",
                },
            )
            resp = conn.getresponse()
            data = json.loads(resp.read().decode("utf-8"))
            if not data.get("ok"):
                raise RuntimeError("api %s: %s" % (method, data))
            return data.get("result")
        except Exception as e:
            last_err = e
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    raise RuntimeError("telegram api failed %s: %r" % (method, last_err))


def backup_live():
    try:
        os.makedirs(BACKUP, exist_ok=True)
        for rel in [
            ("site/public/index.html", "index.html"),
            ("bot/bot.py", "bot.py"),
            ("bot/config.json", "config.json"),
        ]:
            src = os.path.join(BASE, rel[0])
            dst = os.path.join(BACKUP, rel[1])
            if os.path.exists(src):
                shutil.copy2(src, dst)
        os.chmod(os.path.join(BACKUP, "config.json"), 0o600)
        log("backup saved to %s" % BACKUP)
    except Exception as e:
        log("backup warning: %r" % (e,))


def kill_bot():
    marker = os.path.join(BASE, "bot", "bot.py")
    me = os.getpid()
    killed = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == me:
            continue
        try:
            raw = open("/proc/%d/cmdline" % pid, "rb").read()
        except OSError:
            continue
        if marker.encode() in raw:
            try:
                os.kill(pid, signal.SIGTERM)
                killed.append(pid)
            except OSError:
                pass
    log("bot restart requested, killed=%s" % killed)


def activate():
    cfg = json.load(open(os.path.join(STAGE_BOT, "config.json"), encoding="utf-8"))
    backup_live()

    shutil.copytree(STAGE_SITE, LIVE_SITE, dirs_exist_ok=True)
    log("site files activated from %s" % STAGE_SITE)

    for name in ("bot.py", "config.json"):
        src = os.path.join(STAGE_BOT, name)
        dst = os.path.join(LIVE_BOT, name)
        shutil.copy2(src, dst)
    os.chmod(os.path.join(LIVE_BOT, "config.json"), 0o600)
    os.chmod(os.path.join(LIVE_BOT, "bot.py"), 0o600)
    kill_bot()
    log("bot files activated")

    release_id = cfg.get("release_message_id")
    channel_id = cfg.get("channel_id")
    if release_id and channel_id:
        try:
            tg_api(
                cfg["token"],
                "pinChatMessage",
                {
                    "chat_id": int(channel_id),
                    "message_id": int(release_id),
                    "disable_notification": True,
                },
            )
            log("release post pinned: %s" % release_id)
        except Exception as e:
            log("pin release post failed: %r" % (e,))
    with open(DONE, "w", encoding="utf-8") as f:
        f.write(datetime.datetime.now(TZ).isoformat() + "\n")
    log("release activation finished")


def main():
    log("release runner started, target=%s" % TARGET.isoformat())
    if os.path.exists(DONE):
        log("release already done: %s" % open(DONE).read().strip())
        while True:
            time.sleep(3600)
    while datetime.datetime.now(TZ) < TARGET:
        remaining = (TARGET - datetime.datetime.now(TZ)).total_seconds()
        time.sleep(min(max(1.0, remaining), 30.0))
    try:
        activate()
    except Exception as e:
        log("release activation failed: %r" % (e,))
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
