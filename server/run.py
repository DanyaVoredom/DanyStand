#!/usr/bin/env python3
"""Entry point: Standoff 2 0.11.0 private server prototype (RPC + Photon)."""

import argparse
import asyncio
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from so2.handlers import Handlers  # noqa: E402
from so2.photon_server import start_photon_server  # noqa: E402
from so2.server import RpcServer  # noqa: E402
from so2.store import Store  # noqa: E402


async def amain(args, handlers):
    rpc = RpcServer(handlers, args.host, args.port)
    photon = None
    if not args.no_photon:
        advertise = args.photon_advertise or args.photon_host
        photon = await start_photon_server(
            args.photon_bind, args.photon_port, advertise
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
    store = Store(args.data)
    config = {"photon_host": args.photon_host}
    handlers = Handlers(store, config)
    try:
        asyncio.run(amain(args, handlers))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
