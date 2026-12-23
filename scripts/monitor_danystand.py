#!/usr/bin/env python3
"""Monitor DanyStand RPC and site on j6, alert admin via the DanyStand bot."""

import http.client
import json
import os
import socket
import ssl
import sys
import time
import urllib.request

API_HOST = "api.telegram.org"
API_IPS = ["149.154.167.220", "149.154.167.221", "149.154.166.110"]
ADMIN_CHAT_ID = int(os.environ.get("DS_ADMIN_CHAT_ID", "7591254790"))
RPC_HOST = os.environ.get("DS_RPC_HOST", "185.105.117.230")
RPC_PORT = int(os.environ.get("DS_RPC_PORT", "2222"))
SITE_HEALTH = os.environ.get("DS_SITE_HEALTH", "http://127.0.0.1:8097/healthz")
INTERVAL = int(os.environ.get("DS_MONITOR_INTERVAL", "60"))
CONFIG_PATH = os.environ.get(
    "DS_BOT_CONFIG",
    os.path.expanduser("~/danystand/bot/config.json"),
)
STATE_PATH = os.environ.get(
    "DS_MONITOR_STATE",
    os.path.expanduser("~/danystand/monitor/state.json"),
)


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


def check_rpc():
    try:
        with socket.create_connection((RPC_HOST, RPC_PORT), timeout=5):
            return True
    except OSError as e:
        log("rpc check failed: %r" % (e,))
        return False


def check_site():
    try:
        with urllib.request.urlopen(SITE_HEALTH, timeout=5) as resp:
            data = resp.read(64).strip()
            return resp.status == 200 and data == b"ok"
    except Exception as e:
        log("site check failed: %r" % (e,))
        return False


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


def load_state():
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_state(state):
    os.makedirs(os.path.dirname(STATE_PATH), mode=0o700, exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_PATH)


def status_text(rpc_ok, site_ok):
    lines = [
        "DanyStand monitor",
        "RPC %s:%d - %s" % (RPC_HOST, RPC_PORT, "OK" if rpc_ok else "DOWN"),
        "Сайт j6 - %s" % ("OK" if site_ok else "DOWN"),
    ]
    return "\n".join(lines)


def check_and_notify(token, startup=False):
    state = load_state()
    rpc_ok = check_rpc()
    site_ok = check_site()
    current = {"rpc": rpc_ok, "site": site_ok}
    if startup or state != current:
        text = status_text(rpc_ok, site_ok)
        if startup:
            text = "Мониторинг DanyStand запущен.\n" + text
        tg_api(token, "sendMessage", {"chat_id": ADMIN_CHAT_ID, "text": text})
        save_state(current)
        log("notified admin: rpc=%s site=%s startup=%s" % (rpc_ok, site_ok, startup))
    else:
        log("ok: rpc=%s site=%s" % (rpc_ok, site_ok))
    return current


def main():
    once = "--once" in sys.argv
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        token = json.load(f)["token"]
    if once:
        check_and_notify(token, startup="--startup" in sys.argv)
        return 0
    first = True
    while True:
        try:
            check_and_notify(token, startup=first)
            first = False
        except Exception as e:
            log("monitor error: %r" % (e,))
        time.sleep(INTERVAL)


if __name__ == "__main__":
    sys.exit(main())
