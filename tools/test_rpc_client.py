#!/usr/bin/env python3
"""Simulated 0.11.0 client for testing the RPC prototype server."""

import os
import socket
import struct
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))

from proto_gen import axlebolt_rpc_pb2 as rpc  # noqa: E402
from proto_gen import axlebolt_bolt_pb2 as bolt  # noqa: E402


class Client:
    def __init__(self, host="127.0.0.1", port=2222):
        self.sock = socket.create_connection((host, port), timeout=5)

    def _recvall(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise EOFError
            buf += chunk
        return buf

    def ping(self):
        self.sock.sendall(b"\x00\x00\x00\x01\x01")
        hdr = self._recvall(4)
        (n,) = struct.unpack(">I", hdr)
        return self._recvall(n)

    def call(self, service, method, params=None):
        rid = str(uuid.uuid4())
        req = rpc.RpcRequest(
            id=rid, serviceName=service, methodName=method, params=params or []
        )
        data = req.SerializeToString()
        self.sock.sendall(struct.pack(">I", len(data)) + data)
        hdr = self._recvall(4)
        (n,) = struct.unpack(">I", hdr)
        payload = self._recvall(n)
        resp = rpc.ResponseMessage()
        resp.ParseFromString(payload)
        if not resp.HasField("rpcResponse"):
            raise RuntimeError(f"unexpected response: {resp}")
        rr = resp.rpcResponse
        if rr.HasField("exception"):
            raise RuntimeError(
                f"RPC exception code={rr.exception.code} id={rr.exception.id} params={dict(rr.exception.params)}"
            )
        return getattr(rr, "return")


def bv_msg(m):
    return rpc.BinaryValue(isNull=False, one=m.SerializeToString())


def bv_str(s):
    return rpc.BinaryValue(isNull=False, one=rpc.String(value=s).SerializeToString())


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 2222
    c = Client(host, port)
    print("ping ->", c.ping().hex())
    ret = c.call(
        "TestAuthRemoteService",
        "auth",
        [
            bv_str("com.axlebolt.standoff2"),
            bv_str("0.11.0"),
            rpc.BinaryValue(isNull=False, one=rpc.Enum(value=1).SerializeToString()),
            bv_str("devtoken"),
        ],
    )
    ticket = rpc.String()
    ticket.ParseFromString(ret.one)
    print("test auth -> ticket", ticket.value)
    ret = c.call(
        "HandshakeRemoteService",
        "protoHandshake",
        [bv_msg(bolt.Handshake(ticket=ticket.value))],
    )
    print("protoHandshake -> is_null", ret.isNull)
    ret = c.call("PlayerRemoteService", "getPlayer")
    p = bolt.Player()
    p.ParseFromString(ret.one)
    print(
        "getPlayer ->",
        p.id,
        p.name,
        "uid",
        p.uid,
        "online",
        p.playerStatus.onlineStatus,
    )
    ret = c.call("GameSettingsRemoteService", "getGameSettings")
    print("getGameSettings -> array", len(ret.array))
    for raw in ret.array:
        gs = bolt.GameSetting()
        gs.ParseFromString(raw)
        print("  setting", gs.key, "type", gs.type, "=>", gs.value[:80])
    ret = c.call("PlayerStatsRemoteService", "getStats")
    st = bolt.Stats()
    st.ParseFromString(ret.one)
    print(
        "getStats -> stats", len(st.stat), "first", st.stat[0].name, st.stat[0].intValue
    )
    ret = c.call("InventoryRemoteService", "getPlayerInventory")
    inv = bolt.PlayerInventory()
    inv.ParseFromString(ret.one)
    print(
        "getPlayerInventory -> currencies",
        [(x.currencyId, x.value) for x in inv.currencies],
        "items",
        len(inv.inventoryItems),
    )
    ret = c.call("StorageRemoteService", "readAllFiles")
    print("readAllFiles -> array", len(ret.array))
    ret = c.call("BoltRemoteService", "systemTime")
    tm = rpc.Long()
    tm.ParseFromString(ret.one)
    print("systemTime ->", tm.value)
    ret = c.call("PlayerRemoteService", "setPlayerName", [bv_str("Tester")])
    ret = c.call("PlayerRemoteService", "getPlayer")
    p = bolt.Player()
    p.ParseFromString(ret.one)
    print("rename -> getPlayer name", p.name)
    print("ALL OK")


if __name__ == "__main__":
    main()
