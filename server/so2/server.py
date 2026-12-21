"""Asyncio TCP RPC server for Standoff 2 0.11.0 prototype."""

import asyncio
import logging
import struct
import time

from proto_gen import axlebolt_rpc_pb2 as rpc
from . import codec as C

log = logging.getLogger("so2.server")


class Session:
    def __init__(self, reader, writer, peer):
        self.reader = reader
        self.writer = writer
        self.peer = peer
        self.player_id = None
        self.ticket_player = None
        self.authenticated = False
        self.is_admin = False
        self.closed = False

    async def send_message(self, msg: rpc.ResponseMessage):
        data = msg.SerializeToString()
        self.writer.write(C.frame(data))
        await self.writer.drain()

    async def send_raw(self, payload: bytes):
        self.writer.write(C.frame(payload))
        await self.writer.drain()


class RpcServer:
    def __init__(self, handlers, host="0.0.0.0", port=2222):
        self.handlers = handlers
        self.host = host
        self.port = port
        self.server = None

    async def handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ):
        peer = writer.get_extra_info("peername")
        sess = Session(reader, writer, peer)
        log.info("client connected: %s", peer)
        try:
            while True:
                hdr = await reader.readexactly(4)
                (length,) = struct.unpack(">I", hdr)
                if length == 0 or length > C.MAX_FRAME:
                    log.warning("bad frame length %s from %s", length, peer)
                    break
                payload = await reader.readexactly(length)
                if length == 1:
                    # ping: answer pong (len=1, byte=1)
                    await sess.send_raw(b"\x01")
                    continue
                try:
                    req = C.parse_request(payload)
                except Exception as e:
                    log.warning(
                        "cannot parse RpcRequest from %s: %s (%s)",
                        peer,
                        e,
                        payload[:32].hex(),
                    )
                    continue
                log.info(
                    "REQ %s.%s id=%s params=%s",
                    req.serviceName,
                    req.methodName,
                    req.id,
                    [self._short(p) for p in req.params],
                )
                ret = self.handlers.dispatch(sess, req)
                resp = C.make_response(req.id, ret)
                await sess.send_message(resp)
        except asyncio.IncompleteReadError:
            pass
        except ConnectionResetError:
            pass
        except Exception:
            log.exception("connection error %s", peer)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            log.info("client disconnected: %s", peer)

    @staticmethod
    def _short(bv):
        if bv.isNull:
            return "null"
        if bv.array:
            return f"array[{len(bv.array)}]"
        return bv.one[:40].hex()

    async def start(self):
        self.server = await asyncio.start_server(
            self.handle_client, self.host, self.port
        )
        addrs = ", ".join(str(s.getsockname()) for s in self.server.sockets)
        log.info("RPC server listening on %s", addrs)
        async with self.server:
            await self.server.serve_forever()
