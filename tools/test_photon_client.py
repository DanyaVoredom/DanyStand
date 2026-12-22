#!/usr/bin/env python3
"""Minimal PUN 1.96 style Photon UDP client to test the prototype Photon server."""

import os
import random
import socket
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))

from so2 import photon_proto as P  # noqa: E402

APP_ID = "d93f4564c41d463ed3d3cd207594ee1b"


class PhotonClient:
    def __init__(self, host="127.0.0.1", port=5055, user_id=None):
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", 0))
        self.sock.settimeout(0.2)
        self.challenge = random.randint(1, 0x7FFFFFFF)
        self.peer_id = -1
        self.out_seq = 0
        self.in_seq = 0
        self.uid = user_id or f"user-{random.randint(1000, 9999)}"
        self.events = []
        self.responses = {}
        self.fragments = {}
        self.next_op = 0

    def _send_raw(self, commands):
        hdr = P.build_header(
            self.peer_id,
            self.challenge,
            len(commands),
            int(time.monotonic() * 1000) & 0x7FFFFFFF,
        )
        self.sock.sendto(hdr + b"".join(commands), self.addr)

    def _send_reliable(self, payload, channel=0):
        self.out_seq += 1
        cmd = P.build_command(P.CT_SENDRELIABLE, channel, 1, 4, self.out_seq, payload)
        self._send_raw([cmd])

    def _send_ack(self, cmd, sent_time):
        ack = P.build_command(
            P.CT_ACK,
            cmd["channel"],
            0,
            cmd["reserved"],
            0,
            ack_seq=cmd["reliable_seq"],
            ack_time=sent_time & 0x7FFFFFFF,
        )
        self._send_raw([ack])

    def pump(self, timeout=1.5):
        """Read datagrams until timeout, auto-ack reliable commands, collect events/responses."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                data, _ = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            hdr, cmds = P.parse_datagram(data)
            for cmd in cmds:
                if cmd["flags"] & 1 and cmd["type"] not in (
                    P.CT_ACK,
                    P.CT_ACK_UNSEQUENCED,
                ):
                    self._send_ack(cmd, hdr["time"])
                t = cmd["type"]
                if t == P.CT_VERIFYCONNECT:
                    self.peer_id = cmd["peer_id"]
                    self.on_verify_connect()
                elif t in (P.CT_SENDRELIABLE, P.CT_SEND_RELIABLE_UNSEQUENCED):
                    self.on_payload(cmd["payload"])
                elif t in (P.CT_SENDFRAGMENT, P.CT_SEND_FRAGMENT_UNSEQUENCED):
                    self.on_fragment(cmd, hdr)
                elif t == P.CT_PING:
                    pass
                elif t == P.CT_DISCONNECT:
                    pass

    def on_fragment(self, cmd, hdr):
        start = cmd["start_seq"]
        ent = self.fragments.setdefault(
            start,
            {"count": cmd["fragment_count"], "total": cmd["total_length"], "parts": {}},
        )
        ent["parts"][cmd["fragment_number"]] = cmd["payload"]
        if len(ent["parts"]) == ent["count"]:
            payload = b"".join(ent["parts"][i] for i in range(ent["count"]))
            self.fragments.pop(start)
            self.on_payload(payload)

    def on_payload(self, payload):
        if payload[0] not in (0xF3, 0xFD):
            print("bad magic", payload[:8].hex())
            return
        mt = payload[1] & 0x7F
        body = payload[2:]
        if mt == P.EG_INIT_RESPONSE:
            self.init_done = True
        elif mt == P.EG_OPERATION_RESPONSE:
            op, rc, debug, params = P.decode_operation_response(body)
            self.responses[op] = (rc, debug, params)
        elif mt == P.EG_INTERNAL_OPERATION_RESPONSE:
            op, rc, debug, params = P.decode_operation_response(body)
            self.responses[("internal", op)] = (rc, debug, params)
        elif mt == P.EG_EVENT:
            code, params = P.decode_event_data(body)
            self.events.append((code, params))
        else:
            print("unexpected message type", mt, body[:20].hex())

    def send_connect_data(self):
        init = bytearray(41)
        init[0] = 0xF3
        init[1] = 0x00
        init[2] = 1
        init[3] = 6
        init[4] = 15 << 1  # sdk id shifted
        init[5] = (4 << 4) | 0  # client version 4.0.0.0 mangled
        init[6] = 0
        init[7] = 0
        init[8] = 0
        app = APP_ID.encode()
        init[9 : 9 + len(app)] = app
        self._send_reliable(bytes(init))

    def on_verify_connect(self):
        self.send_connect_data()

    def connect(self):
        self.init_done = False
        conn = bytearray(32)
        struct.pack_into(">H", conn, 2, 1200)
        conn[6] = 128
        conn[11] = 4
        conn[22] = 19
        conn[23] = 136
        conn[27] = 2
        conn[31] = 2
        self.out_seq = 1
        cmd = P.build_command(P.CT_CONNECT, 0, 1, 4, 1, bytes(conn))
        self._send_raw([cmd])
        # wait verify + init response
        for _ in range(20):
            self.pump(0.3)
            if self.peer_id != -1 and self.init_done:
                break
        if self.peer_id == -1 or not self.init_done:
            raise RuntimeError(
                f"connect failed peer={self.peer_id} init={self.init_done}"
            )
        # emulate client establishing encryption, expect failure response
        self._send_reliable(
            P.eg_message(
                P.EG_INTERNAL_OPERATION_REQUEST,
                P.encode_operation_request(0, {1: b"pubkey"}),
            )
        )
        for _ in range(10):
            self.pump(0.2)
            if ("internal", 0) in self.responses:
                break
        assert ("internal", 0) in self.responses, "no internal response"
        rc, debug, _ = self.responses[("internal", 0)]
        assert rc != 0, "expected encryption failure response"
        # authenticate
        self.op(230, {220: "0.11.0", 224: APP_ID, 225: self.uid})
        self.expect_response(230, 0)
        print(f"connected {self.addr} as {self.uid} peerId={self.peer_id}")

    def op(self, code, params):
        self._send_reliable(
            P.eg_message(P.EG_OPERATION, P.encode_operation_request(code, params))
        )

    def expect_response(self, op, rc=0, timeout=2.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.pump(0.15)
            if op in self.responses:
                got = self.responses.pop(op)
                if got[0] != rc:
                    raise RuntimeError(
                        f"op {op}: rc={got[0]} debug={got[1]} params={got[2]}"
                    )
                return got[2]
        raise RuntimeError(f"timeout waiting response op={op}")

    def expect_event(self, code, timeout=2.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.pump(0.15)
            for i, (c, p) in enumerate(self.events):
                if c == code:
                    self.events.pop(i)
                    return p
        raise RuntimeError(
            f"timeout waiting event {code}; have {[c for c, _ in self.events]}"
        )

    def close(self):
        self.sock.close()


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 5055
    c1 = PhotonClient(host, port, user_id="alice")
    c1.connect()
    c1.op(229, {})  # JoinLobby
    c1.expect_response(229)
    gl = c1.expect_event(230)
    print("join lobby game list:", gl)
    # Create room on master -> get Address redirect
    c1.op(227, {255: "testroom"})
    p = c1.expect_response(227)
    print("master create ->", p)
    assert p[255] == "testroom" and 230 in p
    c1.close()

    # Game server session (new socket, same user id)
    g1 = PhotonClient(host, port, user_id="alice")
    g1.connect()
    g1.op(
        227,
        {
            255: "testroom",
            248: {P.GpByte(255): P.GpByte(8), P.GpByte(253): True, P.GpByte(254): True},
            249: {P.GpByte(255): "Alice"},
            191: 0x01,
        },
    )
    p = g1.expect_response(227)
    print("game create ->", p)
    assert p[254] == 1 and p[252] == [1] and p.get(248) and p.get(249)
    ev = g1.expect_event(255)
    print("alice join event ->", ev)
    assert ev[254] == 1 and ev[252] == [1]
    # Alice sets custom property and raises event
    g1.op(252, {251: {"color": "red"}, 250: True})
    g1.expect_response(252)
    ev = g1.expect_event(253)
    print("properties changed ->", ev)

    # Bob: master redirect via JoinGame
    m2 = PhotonClient(host, port, user_id="bob")
    m2.connect()
    m2.op(229, {})
    m2.expect_response(229)
    m2.expect_event(230)
    m2.op(226, {255: "testroom"})
    p = m2.expect_response(226)
    print("master join ->", p)
    assert 230 in p
    m2.close()

    g2 = PhotonClient(host, port, user_id="bob")
    g2.connect()
    g2.op(226, {255: "testroom", 249: {P.GpByte(255): "Bob", "color": "red"}})
    p = g2.expect_response(226)
    print("game join -> actor", p[254], "actors", p[252])
    assert p[254] == 2 and p[252] == [1, 2]
    ev2 = g2.expect_event(255)
    ev1 = g1.expect_event(255)
    print("bob join event (bob) ->", ev2)
    print("bob join event (alice) ->", ev1)
    assert ev2[254] == 2 and ev2[252] == [1, 2]

    # Alice raises RPC-like event to all (200, data hashtable)
    g1.op(253, {244: 200, 245: {"viewId": 100, "method": "Test"}, 246: 1})
    e1 = g1.expect_event(200)
    e2 = g2.expect_event(200)
    print("rpc event alice ->", e1)
    print("rpc event bob ->", e2)
    assert e1[254] == 1 and e2[254] == 1 and e2[245]["method"] == "Test"

    # Bob sets actor property -> both get PropertiesChanged
    g2.op(252, {254: 2, 251: {"hp": 100}, 250: True})
    g2.expect_response(252)
    pc1 = g1.expect_event(253)
    pc2 = g2.expect_event(253)
    print("prop change alice ->", pc1)

    # Bob leaves -> Alice gets Leave event with new master id
    g2.op(254, {})
    g2.expect_response(254)
    lv = g1.expect_event(254)
    print("leave event ->", lv)
    assert lv[254] == 2 and lv[203] == 1
    g1.close()
    g2.close()
    print("PHOTON TEST OK")


if __name__ == "__main__":
    main()
