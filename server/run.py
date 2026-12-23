#!/usr/bin/env python3
"""Entry point: multiversion Standoff 2 private server (RPC + Photon)."""

import argparse
import asyncio
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from so2.accounts import Accounts  # noqa: E402
from so2.handlers import Handlers  # noqa: E402
from so2.handlers026 import Handlers026  # noqa: E402
from so2.photon_server import start_photon_server  # noqa: E402
from so2.router import VersionRouter  # noqa: E402
from so2.schema import ORDER  # noqa: E402
from so2.server import RpcServer  # noqa: E402
from so2.store import Store  # noqa: E402


async def amain(args, router, photon_config):
    rpc = RpcServer(router, args.host, args.port)
    photon = None
    if not args.no_photon:
        advertise = args.photon_advertise or args.photon_host
        photon = await start_photon_server(
            args.photon_bind,
            args.photon_port,
            advertise,
            version_config=photon_config,
        )
    try:
        await rpc.start()
    finally:
        if photon is not None and photon._tick_task is not None:
            photon._tick_task.cancel()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("RPC_HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("RPC_PORT", "2222")))
    ap.add_argument("--data", default=os.path.join(HERE, "data", "players.json"))
    ap.add_argument("--data-dir", default=os.path.join(HERE, "data"))
    ap.add_argument(
        "--accounts",
        default=os.environ.get(
            "ACCOUNTS_DB", os.path.join(HERE, "data", "accounts.sqlite3")
        ),
    )
    ap.add_argument(
        "--admin",
        default=os.environ.get("ADMIN_JSON", os.path.join(HERE, "data", "admin.json")),
    )
    ap.add_argument(
        "--versions",
        default=os.environ.get("SO2_VERSIONS", ",".join(ORDER)),
        help="comma-separated versions served by this process",
    )
    ap.add_argument("--photon-host", default=os.environ.get("PHOTON_HOST", "127.0.0.1"))
    ap.add_argument("--photon-bind", default=os.environ.get("PHOTON_BIND", "0.0.0.0"))
    ap.add_argument(
        "--photon-port", type=int, default=int(os.environ.get("PHOTON_PORT", "5055"))
    )
    ap.add_argument(
        "--photon-advertise", default=os.environ.get("PHOTON_ADVERTISE", "")
    )
    ap.add_argument("--no-photon", action="store_true")
    ap.add_argument("--log", default=os.environ.get("SO2_LOG", "INFO"))
    args = ap.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    versions = [v.strip() for v in args.versions.split(",") if v.strip()]
    data_dir = os.path.abspath(args.data_dir)
    accounts = Accounts(args.accounts, args.admin)

    # Load the legacy 0.11.0 store first so existing players are imported into
    # the shared account registry before any version store runs its setup.
    stores = {}
    handlers = {}
    photon_config = {"photon_host": args.photon_host, "versions": {}}
    for ver in versions:
        if ver == "0.11.0":
            path = os.path.abspath(args.data)
        else:
            path = os.path.join(data_dir, "versions", ver, "players.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        store = Store(path, admin_path=args.admin, accounts=accounts, version=ver)
        if ver == "0.11.0":
            for p in store.all_players():
                accounts.bootstrap_player(p)
        stores[ver] = store
        config = {
            "photon_host": args.photon_host,
            "version": ver,
        }
        if ver == "0.26.0":
            handlers[ver] = Handlers026(store, config, version=ver)
        else:
            handlers[ver] = Handlers(store, config, version=ver)
        photon_config["versions"][ver] = store
    router = VersionRouter(handlers)
    try:
        asyncio.run(amain(args, router, photon_config))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
