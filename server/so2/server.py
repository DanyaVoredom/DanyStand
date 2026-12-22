"""Asyncio TCP RPC server for Standoff 2 0.11.0 prototype."""

import asyncio
import logging
import struct
import time

from proto_gen import axlebolt_rpc_pb2 as rpc
from . import codec as C

BASE_CODEC = C.Codec(rpc)

log = logging.getLogger("so2.server")


class Session:
    def __init__(self, reader, writer, peer):
        self.reader = reader
        self.writer = writer
        self.peer = peer
        self.version = None
        self.handlers = None
        self.player_id = None
        self.ticket_player = None
        self.authenticated = False
        self.is_admin = False
        self.closed = False
        self.pending_events = []

    async def send_message(self, msg):
        data = msg.SerializeToString()
        self.writer.write(BASE_CODEC.frame(data))
        await self.writer.drain()

    async def send_raw(self, payload: bytes):
        self.writer.write(C.frame(payload))
        await self.writer.drain()

    async def flush_events(self):
        if not self.pending_events or self.closed:
            return
        events, self.pending_events = self.pending_events, []
        for msg in events:
            try:
                await self.send_message(msg)
            except Exception:
                self.closed = True
                return


class RpcServer:
    def __init__(self, handlers, host="0.0.0.0", port=2222):
        self.handlers = handlers
        self.host = host
        self.port = port
        self.server = None
        self.sessions = set()
        self._current_session = None
        try:
            if hasattr(handlers, "handlers"):
                for h in handlers.handlers.values():
                    h.rpc_server = self
            else:
                handlers.rpc_server = self
        except Exception:
            pass

    def push_event(self, player_ids, listener, event, params, version=None):
        wanted = set(player_ids or [])
        if not wanted:
            return
        loop = None
        for s in list(self.sessions):
            if s.closed or s.player_id not in wanted:
                continue
            if version is not None and s.version != version:
                continue
            if s.handlers is None:
                continue
            s.pending_events.append(
                s.handlers.codec.make_event(listener, event, list(params or []))
            )
            if s is not self._current_session:
                if loop is None:
                    try:
                        loop = asyncio.get_running_loop()
                    except Exception:
                        loop = None
                if loop is not None:
                    loop.create_task(s.flush_events())

    def push_event_to_all(self, listener, event, params, version=None):
        ids = [s.player_id for s in self.sessions if s.player_id and not s.closed]
        # dedupe while sending to every session (even multiple sessions per player)
        if not ids:
            return
        loop = None
        for s in list(self.sessions):
            if s.closed or not s.player_id:
                continue
            if version is not None and s.version != version:
                continue
            if s.handlers is None:
                continue
            s.pending_events.append(
                s.handlers.codec.make_event(listener, event, list(params or []))
            )
            if s is not self._current_session:
                if loop is None:
                    try:
                        loop = asyncio.get_running_loop()
                    except Exception:
                        loop = None
                if loop is not None:
                    loop.create_task(s.flush_events())

    async def handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ):
        peer = writer.get_extra_info("peername")
        sess = Session(reader, writer, peer)
        self.sessions.add(sess)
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
                    req = BASE_CODEC.parse_request(payload)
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
                self._current_session = sess
                try:
                    ret = self.handlers.dispatch(sess, req)
                finally:
                    self._current_session = None
                codec = sess.handlers.codec if sess.handlers is not None else BASE_CODEC
                resp = codec.make_response(req.id, ret)
                await sess.send_message(resp)
                if getattr(sess, "version", None):
                    log.debug("routed to %s", sess.version)
                await sess.flush_events()
        except asyncio.IncompleteReadError:
            pass
        except ConnectionResetError:
            pass
        except Exception:
            log.exception("connection error %s", peer)
        finally:
            self.sessions.discard(sess)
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
