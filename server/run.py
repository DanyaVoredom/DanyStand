#!/usr/bin/env python3
"""Entry point: Standoff 2 0.11.0 private server prototype (RPC)."""

import argparse
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from so2.handlers import Handlers  # noqa: E402
from so2.server import RpcServer  # noqa: E402
from so2.store import Store  # noqa: E402
import asyncio  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("RPC_HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("RPC_PORT", "2222")))
    ap.add_argument("--data", default=os.path.join(HERE, "data", "players.json"))
    ap.add_argument("--photon-host", default=os.environ.get("PHOTON_HOST", "127.0.0.1"))
    ap.add_argument("--log", default=os.environ.get("SO2_LOG", "INFO"))
    args = ap.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    store = Store(args.data)
    config = {"photon_host": args.photon_host}
    handlers = Handlers(store, config)
    srv = RpcServer(handlers, args.host, args.port)
    try:
        asyncio.run(srv.start())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
