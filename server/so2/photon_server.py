"""Photon PUN 1.96 (Lite/LoadBalancing) compatible UDP server for Standoff 2 0.11.0.

Implements enough of the EG protocol and LoadBalancing operations for the client:
Connect/VerifyConnect, Init/InitResponse, Authenticate, JoinLobby, CreateRoom,
JoinRoom, JoinRandomRoom, Leave, RaiseEvent relay, SetProperties, FindFriends,
GameList and server-driven Join/Leave/PropertiesChanged events.
"""

import asyncio
import logging
import random
import re
import time
import uuid

from . import photon_proto as P

log = logging.getLogger("so2.photon")

# Operation codes
OP_AUTHENTICATE = 230
OP_AUTHENTICATE_ONCE = 231
OP_JOIN_LOBBY = 229
OP_LEAVE_LOBBY = 228
OP_CREATE_GAME = 227
OP_JOIN_GAME = 226
OP_JOIN_RANDOM = 225
OP_LEAVE = 254
OP_RAISE_EVENT = 253
OP_SET_PROPERTIES = 252
OP_GET_PROPERTIES = 251
OP_CHANGE_GROUPS = 248
OP_FIND_FRIENDS = 222
OP_GET_REGIONS = 220
OP_GET_GAME_LIST = 217

# Event codes
EV_JOIN = 255
EV_LEAVE = 254
EV_PROPERTIES_CHANGED = 253
EV_GAME_LIST = 230
EV_GAME_LIST_UPDATE = 229
EV_LOBBY_STATS = 224

# Parameter codes
PC_ACTOR_NR = 254
PC_TARGET_ACTOR_NR = 253
PC_ACTOR_LIST = 252
PC_PLAYER_PROPERTIES = 249
PC_GAME_PROPERTIES = 248
PC_PROPERTIES = 251
PC_BROADCAST = 250
PC_CODE = 244
PC_DATA = 245
PC_RECEIVER_GROUP = 246
PC_CACHE = 247
PC_ROOM_NAME = 255
PC_ADDRESS = 230
PC_USER_ID = 225
PC_APPLICATION_ID = 224
PC_APP_VERSION = 220
PC_SECRET = 221
PC_CLIENT_AUTH_TYPE = 217
PC_FIND_FRIENDS_REQ = 1
PC_FIND_FRIENDS_ONLINE = 1
PC_FIND_FRIENDS_ROOMS = 2
PC_MASTER_CLIENT_ID = 203
PC_GAME_LIST = 222
PC_IS_INACTIVE = 233
PC_EXPECTED_VALUES = 231
PC_JOIN_MODE = 215
PC_ROOM_OPTION_FLAGS = 191
PC_CLEANUP_CACHE_ON_LEAVE = 241
PC_PUBLISH_USER_ID = 239
PC_PLUGINS = 204

# Game property keys (byte keys in Hashtable)
GK_MAX_PLAYERS = 255
GK_IS_VISIBLE = 254
GK_IS_OPEN = 253
GK_PLAYER_COUNT = 252
GK_REMOVED = 251
GK_PROPS_LISTED_IN_LOBBY = 250
GK_CLEANUP_CACHE_ON_LEAVE = 249
GK_MASTER_CLIENT_ID = 248
GK_EXPECTED_USERS = 247
GK_PLAYER_TTL = 246
GK_EMPTY_ROOM_TTL = 245

# Actor property keys (byte keys)
AK_PLAYER_NAME = 255
AK_IS_INACTIVE = 254
AK_USER_ID = 253

# Error codes
ERR_OK = 0
ERR_INVALID_AUTH = 0x7FFF
ERR_GAME_ID_EXISTS = 0x7FFF - 1
ERR_GAME_FULL = 0x7FFF - 2
ERR_GAME_CLOSED = 0x7FFF - 3
ERR_NO_RANDOM_MATCH = 0x7FFF - 7
ERR_GAME_DOES_NOT_EXIST = 0x7FFF - 9

RESEND_INTERVAL = 0.5
MAX_PENDING_TRIES = 40
SESSION_TIMEOUT = 30.0
FRAGMENT_SIZE = 700


class Channel:
    def __init__(self, cid: int):
        self.cid = cid
        self.out_seq = 0
        self.in_seq = 0
        self.pending = {}  # seq -> [cmd_bytes, last_sent, tries]
        self.fragments = {}  # start_seq -> {fragment_count, total_length, parts: {num: bytes}, max_seq}


class Actor:
    def __init__(self, session, props=None):
        self.session = session
        self.props = dict(props or {})

    def name(self):
        return str(self.props.get(AK_PLAYER_NAME, self.props.get("name", "")))


class Room:
    def __init__(self, name: str, app_id: str, version: str = ""):
        self.name = name
        self.app_id = app_id
        self.version = version or ""
        self.key = f"{self.version}\x00{self.name}"
        self.max_players = 10
        self.lobby_name = ""
        self.is_open = True
        self.is_visible = True
        self.props_listed_in_lobby = P.GpStringArray([])
        self.cleanup_cache_on_leave = True
        self.extra_props = {}
        self.option_flags = 0
        self.actors = {}  # actor_nr -> Actor
        self.next_actor_hint = 1
        self.cached_events = []  # list of (event_code, params)
        self.created_at = time.monotonic()
        self.fake_allowed = False
        self.fake_actor_nr = None

    def master_actor_nr(self):
        return min(self.actors) if self.actors else 0

    def real_actor_count(self):
        return len(self.actors) - (1 if self.fake_actor_nr is not None else 0)

    def actor_nr_for_user(self, user_id):
        for nr, actor in self.actors.items():
            if actor.session is not None and actor.session.user_id == user_id:
                return nr
        return None

    def alloc_actor_nr(self):
        nr = 1
        while nr in self.actors:
            nr += 1
        return nr

    def info_props(self):
        d = {
            P.GpByte(GK_MAX_PLAYERS): P.GpByte(int(self.max_players) & 0xFF),
            P.GpByte(GK_IS_VISIBLE): bool(self.is_visible),
            P.GpByte(GK_IS_OPEN): bool(self.is_open),
            P.GpByte(GK_PLAYER_COUNT): P.GpByte(len(self.actors) & 0xFF),
            P.GpByte(GK_REMOVED): False,
            P.GpByte(GK_PROPS_LISTED_IN_LOBBY): self.props_listed_in_lobby,
            P.GpByte(GK_CLEANUP_CACHE_ON_LEAVE): bool(self.cleanup_cache_on_leave),
            P.GpByte(GK_MASTER_CLIENT_ID): int(self.master_actor_nr()),
        }
        for k, v in self.extra_props.items():
            if isinstance(k, str):
                d[k] = v
        return P.GpHashtable(d)

    def read_options(self, params: dict):
        gprops = params.get(PC_GAME_PROPERTIES)
        if isinstance(gprops, dict):
            for k, v in gprops.items():
                ik = int(k) if isinstance(k, (int,)) and not isinstance(k, str) else k
                if isinstance(ik, int) and not isinstance(ik, bool):
                    if ik == GK_MAX_PLAYERS:
                        self.max_players = int(v) & 0xFF
                    elif ik == GK_IS_VISIBLE:
                        self.is_visible = bool(v)
                    elif ik == GK_IS_OPEN:
                        self.is_open = bool(v)
                    elif ik == GK_PROPS_LISTED_IN_LOBBY and isinstance(
                        v, (list, tuple)
                    ):
                        self.props_listed_in_lobby = P.GpStringArray(
                            [str(x) for x in v]
                        )
                    elif ik == GK_CLEANUP_CACHE_ON_LEAVE:
                        self.cleanup_cache_on_leave = bool(v)
                elif isinstance(ik, str):
                    self.extra_props[ik] = v
        if PC_ROOM_OPTION_FLAGS in params:
            self.option_flags = int(params.get(PC_ROOM_OPTION_FLAGS) or 0)
        if PC_CLEANUP_CACHE_ON_LEAVE in params:
            self.cleanup_cache_on_leave = bool(params.get(PC_CLEANUP_CACHE_ON_LEAVE))
        if 213 in params:
            self.lobby_name = str(params.get(213) or "")


class Session:
    def __init__(self, server, addr):
        self.server = server
        self.addr = addr
        self.reset()

    def reset(self):
        self.challenge = 0
        self.peer_id = 0
        self.state = "none"  # none -> connected -> initialized -> authenticated
        self.version_key = ""
        self.role = "master"
        self.user_id = None
        self.app_id = ""
        self.app_version = ""
        self.room = None
        self.actor_nr = 0
        self.in_lobby = False
        self.channels = {}
        self.connect_payload = b""
        self.last_recv = time.monotonic()
        self.post_actions = []
        self.closed = False

    def channel(self, cid: int) -> Channel:
        ch = self.channels.get(cid)
        if ch is None:
            ch = self.channels[cid] = Channel(cid)
        return ch

    def defer(self, fn):
        self.post_actions.append(fn)

    def flush_actions(self):
        actions, self.post_actions = self.post_actions, []
        for fn in actions:
            try:
                fn()
            except Exception:
                log.exception("photon deferred action failed")

    # --- sending ---
    def _send_cmds(self, cmds):
        if not cmds or self.closed:
            return
        self.server.send_to(self.addr, cmds)

    def send_reliable(self, payload: bytes, channel: int = 0):
        if self.closed:
            return
        ch = self.channel(channel)
        now = time.monotonic()
        if len(payload) <= FRAGMENT_SIZE:
            ch.out_seq += 1
            seq = ch.out_seq
            cmd = P.build_command(
                P.CT_SENDRELIABLE, channel, P.CMD_FLAG_RELIABLE, 4, seq, payload
            )
            ch.pending[seq] = [cmd, now, 0]
            self._send_cmds([cmd])
        else:
            total = len(payload)
            count = (total + FRAGMENT_SIZE - 1) // FRAGMENT_SIZE
            start_seq = ch.out_seq + 1
            cmds = []
            for i in range(count):
                ch.out_seq += 1
                seq = ch.out_seq
                part = payload[i * FRAGMENT_SIZE : (i + 1) * FRAGMENT_SIZE]
                cmd = P.build_command(
                    P.CT_SENDFRAGMENT,
                    channel,
                    P.CMD_FLAG_RELIABLE,
                    4,
                    seq,
                    part,
                    start_seq=start_seq,
                    fragment_count=count,
                    fragment_number=i,
                    total_length=total,
                    fragment_offset=i * FRAGMENT_SIZE,
                )
                ch.pending[seq] = [cmd, now, 0]
                cmds.append(cmd)
            self._send_cmds(cmds)

    def send_ack(self, cmd, sent_time):
        ack_type = P.CT_ACK_UNSEQUENCED if (cmd["flags"] & 2) else P.CT_ACK
        ack = P.build_command(
            ack_type,
            cmd["channel"],
            0,
            cmd["reserved"],
            0,
            ack_seq=cmd["reliable_seq"],
            ack_time=sent_time & 0x7FFFFFFF,
        )
        self._send_cmds([ack])

    def send_event(self, code: int, params: dict):
        self.send_reliable(P.eg_event(code, params))

    def send_operation_response(self, op_code, rc=0, debug="", params=None):
        self.send_reliable(P.eg_operation_response(op_code, rc, debug, params))


class PhotonServer(asyncio.DatagramProtocol):
    def __init__(self, host="0.0.0.0", port=5055, advertise_host=None, version_config=None):
        self.host = host
        self.port = port
        self.advertise_host = advertise_host or (
            "127.0.0.1" if host in ("0.0.0.0", "") else host
        )
        self.transport = None
        self.sessions = {}  # addr -> Session
        self.rooms = {}  # (version, room_name) -> Room
        self.version_config = version_config or {}
        self.next_room_id = 1
        self._tick_task = None

    @property
    def advertise_addr(self):
        return f"{self.advertise_host}:{self.port}"

    def connection_made(self, transport):
        self.transport = transport
        log.info(
            "Photon UDP server listening on %s:%s (advertise %s)",
            self.host,
            self.port,
            self.advertise_addr,
        )

    def start_ticks(self):
        self._tick_task = asyncio.create_task(self._tick_loop())

    async def _tick_loop(self):
        try:
            while True:
                await asyncio.sleep(0.25)
                self.tick()
        except asyncio.CancelledError:
            pass

    def send_to(self, addr, cmds):
        if self.transport is None:
            return
        header = P.build_header(
            0, self._challenge_for(addr), len(cmds), self._server_time()
        )
        self.transport.sendto(header + b"".join(cmds), addr)

    def _challenge_for(self, addr):
        s = self.sessions.get(addr)
        return s.challenge if s else 0

    @staticmethod
    def _server_time():
        return int(time.monotonic() * 1000) & 0x7FFFFFFF

    def tick(self):
        now = time.monotonic()
        for addr, sess in list(self.sessions.items()):
            if sess.closed or (now - sess.last_recv) > SESSION_TIMEOUT:
                self.drop_session(sess)
                continue
            for ch in list(sess.channels.values()):
                for seq, entry in list(ch.pending.items()):
                    if now - entry[1] >= RESEND_INTERVAL:
                        entry[1] = now
                        entry[2] += 1
                        if entry[2] > MAX_PENDING_TRIES:
                            log.warning(
                                "photon: dropping unacked command seq=%s addr=%s",
                                seq,
                                addr,
                            )
                            sess.closed = True
                            break
                        self.send_to(addr, [entry[0]])
                if sess.closed:
                    break
        for room in list(self.rooms.values()):
            if (
                room.fake_allowed
                and room.fake_actor_nr is None
                and room.real_actor_count() == 1
                and (now - room.created_at) >= 1.0
            ):
                self._add_fake_actor(room)

    def _add_fake_actor(self, room: Room):
        nr = (max(room.actors) + 1) if room.actors else 1
        props = {P.GpByte(AK_PLAYER_NAME): "DanyaStand"}
        room.actors[nr] = Actor(None, props)
        room.fake_actor_nr = nr
        ev = {
            PC_ACTOR_NR: nr,
            PC_PLAYER_PROPERTIES: P.GpHashtable(dict(props)),
            PC_ACTOR_LIST: P.GpIntArray(sorted(room.actors.keys())),
        }
        for actor in list(room.actors.values()):
            s = actor.session
            if s is not None and not s.closed:
                s.send_event(EV_JOIN, ev)
        log.info(
            "photon: filled room %r with actor %s to satisfy matchmaking",
            room.name,
            nr,
        )
        self._broadcast_game_list_update(room)

    def _remove_fake_actor(self, room: Room):
        nr = room.fake_actor_nr
        if nr is None:
            return
        room.fake_actor_nr = None
        actor = room.actors.pop(nr, None)
        if actor is None:
            return
        ev = {PC_ACTOR_NR: nr}
        if room.actors:
            ev[PC_MASTER_CLIENT_ID] = int(room.master_actor_nr())
        for a in list(room.actors.values()):
            s = a.session
            if s is not None and not s.closed:
                s.send_event(EV_LEAVE, ev)
        log.info("photon: removed filler actor %s from room %r", nr, room.name)

    def drop_session(self, sess):
        if sess.closed and sess.addr not in self.sessions:
            return
        sess.closed = True
        self.sessions.pop(sess.addr, None)
        if sess.room is not None:
            room = sess.room
            actor_nr = sess.actor_nr
            sess.room = None
            sess.actor_nr = 0
            self._remove_actor(room, actor_nr)
        log.info("photon: session closed %s user=%s", sess.addr, sess.user_id)

    # ---------------- incoming ----------------
    def datagram_received(self, data, addr):
        parsed = P.parse_datagram(data)
        if parsed is None:
            return
        header, cmds = parsed
        if not cmds:
            return
        sess = self.sessions.get(addr)
        if sess is None:
            sess = Session(self, addr)
            self.sessions[addr] = sess
            log.info(
                "photon: new session %s challenge=%08x",
                addr,
                header["challenge"] & 0xFFFFFFFF,
            )
        sess.last_recv = time.monotonic()
        sess.challenge = header["challenge"]
        for cmd in cmds:
            try:
                self._handle_command(sess, header, cmd)
            except Exception:
                log.exception(
                    "photon: command handling error from %s cmd=%s",
                    addr,
                    cmd.get("type"),
                )

    def _handle_command(self, sess, header, cmd):
        ctype = cmd["type"]
        flags = cmd["flags"]
        if flags & P.CMD_FLAG_RELIABLE and ctype not in (
            P.CT_ACK,
            P.CT_ACK_UNSEQUENCED,
        ):
            sess.send_ack(cmd, header["time"])

        if ctype == P.CT_ACK or ctype == P.CT_ACK_UNSEQUENCED:
            ch = sess.channel(cmd["channel"])
            ch.pending.pop(cmd.get("ack_seq"), None)
            return
        if ctype == P.CT_CONNECT:
            self._on_connect(sess, cmd)
            return
        if ctype == P.CT_PING:
            pong = P.build_command(
                P.CT_PING, cmd["channel"], P.CMD_FLAG_RELIABLE, 0, cmd["reliable_seq"]
            )
            sess._send_cmds([pong])
            return
        if ctype == P.CT_DISCONNECT:
            self.drop_session(sess)
            return
        if ctype in (P.CT_SENDFRAGMENT, P.CT_SEND_FRAGMENT_UNSEQUENCED):
            self._on_fragment(sess, cmd)
            return
        if ctype in (P.CT_SENDRELIABLE, P.CT_SEND_RELIABLE_UNSEQUENCED):
            ch = sess.channel(cmd["channel"])
            seq = cmd["reliable_seq"]
            if seq <= ch.in_seq:
                return
            ch.in_seq = seq
            self._on_payload_message(sess, cmd["payload"], cmd["channel"])
            return
        if ctype in (P.CT_SENDUNRELIABLE, P.CT_SENDUNSEQUENCED):
            self._on_payload_message(sess, cmd["payload"], cmd["channel"])
            return
        # ignore unknown/server control commands

    def _on_connect(self, sess, cmd):
        if sess.peer_id != 0:
            # duplicate Connect (client retransmission): re-send VerifyConnect
            verify = P.build_command(
                P.CT_VERIFYCONNECT,
                cmd["channel"],
                P.CMD_FLAG_RELIABLE,
                4,
                1,
                peer_id=sess.peer_id,
                connect_data=sess.connect_payload[2:32]
                if len(sess.connect_payload) >= 32
                else b"",
            )
            sess._send_cmds([verify])
            return
        sess.peer_id = random.randint(1, 32000)
        sess.connect_payload = cmd.get("payload", b"")
        ch = sess.channel(cmd["channel"])
        ch.out_seq = max(ch.out_seq, 1)
        verify = P.build_command(
            P.CT_VERIFYCONNECT,
            cmd["channel"],
            P.CMD_FLAG_RELIABLE,
            4,
            1,
            peer_id=sess.peer_id,
            connect_data=sess.connect_payload[2:32]
            if len(sess.connect_payload) >= 32
            else b"",
        )
        ch.pending[1] = [verify, time.monotonic(), 0]
        sess.state = "connected"
        sess._send_cmds([verify])
        log.info(
            "photon: Connect from %s -> peerId=%s mtu=%s",
            sess.addr,
            sess.peer_id,
            int.from_bytes(sess.connect_payload[2:4], "big")
            if len(sess.connect_payload) >= 4
            else "?",
        )

    def _on_fragment(self, sess, cmd):
        ch = sess.channel(cmd["channel"])
        start = cmd["start_seq"]
        entry = ch.fragments.get(start)
        if entry is None:
            entry = ch.fragments[start] = {
                "count": cmd["fragment_count"],
                "total": cmd["total_length"],
                "parts": {},
            }
        entry["parts"][cmd["fragment_number"]] = cmd["payload"]
        ch.in_seq = max(ch.in_seq, cmd["reliable_seq"])
        if len(entry["parts"]) < entry["count"]:
            return
        payload = b"".join(
            entry["parts"][i] for i in range(entry["count"]) if i in entry["parts"]
        )
        ch.fragments.pop(start, None)
        if len(payload) != entry["total"]:
            log.warning(
                "photon: reassembled fragment size mismatch %s != %s",
                len(payload),
                entry["total"],
            )
        self._on_payload_message(sess, payload, cmd["channel"])

    def _on_payload_message(self, sess, payload: bytes, channel: int):
        if len(payload) < 2:
            return
        magic = payload[0]
        if magic not in (0xF3, 0xFD):
            log.warning("photon: bad message magic %02x from %s", magic, sess.addr)
            return
        if payload[1] & 0x80:
            log.warning(
                "photon: encrypted message is not supported (from %s)", sess.addr
            )
            return
        mtype = payload[1] & 0x7F
        body = payload[2:]
        if mtype == P.EG_INIT:
            self._on_init(sess, body)
        elif mtype == P.EG_OPERATION:
            self._on_operation(sess, body)
        elif mtype == P.EG_INTERNAL_OPERATION_REQUEST:
            self._on_internal_operation(sess, body)
        else:
            log.warning(
                "photon: unhandled EG message type %s from %s", mtype, sess.addr
            )

    def _on_init(self, sess, body: bytes):
        if len(body) < 39:
            log.warning(
                "photon: short Init message (%s bytes) from %s", len(body), sess.addr
            )
            return
        proto_major, proto_minor, sdk_shifted, ver0, ver1, ver2, pad = (
            body[0],
            body[1],
            body[2],
            body[3],
            body[4],
            body[5],
            body[6],
        )
        app_id = body[7:39].split(b"\x00")[0].decode("utf-8", "replace")
        sess.app_id = app_id
        sess.app_version = f"{ver0 >> 4}.{ver0 & 0x0F}.{ver1}.{ver2}"
        sess.state = "initialized"
        log.info(
            "photon: Init from %s protocol=%s.%s sdk=%s ver=%s appId=%r",
            sess.addr,
            proto_major,
            proto_minor,
            sdk_shifted >> 1,
            sess.app_version,
            app_id,
        )
        sess.send_reliable(P.eg_message(P.EG_INIT_RESPONSE, b""))

    def _on_internal_operation(self, sess, body: bytes):
        try:
            op_code, params = P.decode_operation_request(body)
        except Exception as exc:
            log.warning("photon: bad internal op from %s: %s", sess.addr, exc)
            return
        log.info(
            "photon: internal op %s from %s params=%s",
            op_code,
            sess.addr,
            list(params.keys()),
        )
        # op 0 = InitEncryption: we do not support encryption; client falls back to plain auth
        sess.send_reliable(
            P.eg_internal_response(op_code, 1, "encryption not supported", {})
        )

    def _on_operation(self, sess, body: bytes):
        try:
            op_code, params = P.decode_operation_request(body)
        except Exception as exc:
            log.warning("photon: bad operation from %s: %s", sess.addr, exc)
            return
        if op_code in (OP_SET_PROPERTIES, OP_RAISE_EVENT):
            log.debug(
                "photon: op %s from %s (%s) params=%s",
                op_code,
                sess.addr,
                sess.user_id,
                {k: self._short(v) for k, v in params.items()},
            )
        else:
            log.info(
                "photon: op %s from %s (%s) params=%s",
                op_code,
                sess.addr,
                sess.user_id,
                {k: self._short(v) for k, v in params.items()},
            )
        if op_code in (OP_CREATE_GAME, OP_JOIN_GAME, OP_JOIN_RANDOM):
            for key in (
                PC_GAME_PROPERTIES,
                PC_PLAYER_PROPERTIES,
                PC_JOIN_MODE,
                PC_ROOM_NAME,
                245,
                213,
                212,
            ):
                if key in params:
                    try:
                        log.info("photon:   param %s = %r", key, params[key])
                    except Exception:
                        pass
        result = self._handle_operation(sess, op_code, params)
        if result is not None:
            rc, debug, resp = result
            sess.send_operation_response(op_code, rc, debug, resp)
        sess.flush_actions()

    @staticmethod
    def _short(v):
        if isinstance(v, bytes):
            return f"bytes[{len(v)}]"
        if isinstance(v, dict):
            return f"dict[{len(v)}]"
        if isinstance(v, list):
            return f"list[{len(v)}]"
        return v

    # ---------------- operations ----------------
    @staticmethod
    def _is_game_request(op_code, params):
        if op_code not in (OP_CREATE_GAME, OP_JOIN_GAME):
            return False
        return any(
            key in params
            for key in (
                PC_PLAYER_PROPERTIES,
                PC_BROADCAST,
                PC_GAME_PROPERTIES,
                PC_ROOM_OPTION_FLAGS,
                PC_CLEANUP_CACHE_ON_LEAVE,
                PC_PUBLISH_USER_ID,
            )
        )

    def _handle_operation(self, sess, op_code, params):
        if op_code == OP_AUTHENTICATE or op_code == OP_AUTHENTICATE_ONCE:
            return self._op_authenticate(sess, params)
        if sess.state != "authenticated":
            return (ERR_INVALID_AUTH, "not authenticated", {})
        if op_code in (OP_CREATE_GAME, OP_JOIN_GAME):
            sess.role = "game" if self._is_game_request(op_code, params) else "master"
        elif op_code in (OP_JOIN_RANDOM, OP_JOIN_LOBBY, OP_LEAVE_LOBBY):
            sess.role = "master"
        handler = {
            OP_JOIN_LOBBY: self._op_join_lobby,
            OP_LEAVE_LOBBY: self._op_leave_lobby,
            OP_CREATE_GAME: self._op_create_game,
            OP_JOIN_GAME: self._op_join_game,
            OP_JOIN_RANDOM: self._op_join_random,
            OP_LEAVE: self._op_leave,
            OP_RAISE_EVENT: self._op_raise_event,
            OP_SET_PROPERTIES: self._op_set_properties,
            OP_GET_PROPERTIES: self._op_get_properties,
            OP_FIND_FRIENDS: self._op_find_friends,
            OP_GET_GAME_LIST: self._op_get_game_list,
            OP_CHANGE_GROUPS: self._op_change_groups,
        }.get(op_code)
        if handler is None:
            log.warning("photon: unhandled op %s from %s", op_code, sess.addr)
            return (0, "", {})
        return handler(sess, params)

    def _op_authenticate(self, sess, params):
        uid = params.get(PC_USER_ID) or params.get(PC_SECRET)
        if not uid:
            uid = str(uuid.uuid4())
        sess.user_id = str(uid)
        sess.app_id = str(params.get(PC_APPLICATION_ID) or sess.app_id or "")
        sess.app_version = str(params.get(PC_APP_VERSION) or sess.app_version or "")
        sess.version_key = sess.app_version
        sess.state = "authenticated"
        sess.role = "master"
        log.info(
            "photon: auth ok %s user=%s app=%r ver=%r",
            sess.addr,
            sess.user_id,
            sess.app_id,
            sess.app_version,
        )
        return (0, "", {PC_USER_ID: sess.user_id})

    def _op_join_lobby(self, sess, params):
        sess.in_lobby = True
        sess.state = "authenticated"
        sess.defer(lambda: self._send_game_list(sess))
        return (0, "", {})

    def _op_leave_lobby(self, sess, params):
        sess.in_lobby = False
        return (0, "", {})

    def _detach_user_other_rooms(self, user_id, keep_room_key, version=None):
        if not user_id:
            return
        for key, room in list(self.rooms.items()):
            if key == keep_room_key:
                continue
            if version is not None and room.version != version:
                continue
            for nr, actor in list(room.actors.items()):
                s = actor.session
                if s is not None and s.user_id == user_id:
                    self._remove_actor(room, nr)

    @staticmethod
    def _bind_actor_session(room, nr, sess):
        actor = room.actors.get(nr)
        if actor is None:
            return
        old = actor.session
        if old is not None and old is not sess:
            old.room = None
            old.actor_nr = 0
        actor.session = sess

    def _force_solo_training(self, room: Room, version: str, name: str):
        """0.11.0: play matchmaking DeathMatch on the hidden TrainingOutside range."""
        if version != "0.11.0":
            return
        mode = str(room.extra_props.get("C0", "") or "")
        if mode.lower() != "deathmatch":
            return
        store = (self.version_config.get("versions") or {}).get("0.11.0")
        is_lobby_game = False
        if store is not None:
            for lob in (store.data.get("lobbies") or {}).values():
                pg = lob.get("photon_game") or {}
                if pg.get("roomId") == name:
                    is_lobby_game = True
                    break
        if is_lobby_game:
            return
        old = room.extra_props.get("C1")
        room.extra_props["C1"] = "TrainingOutside"
        log.info(
            "photon: solo deathmatch %r forced level %r -> TrainingOutside",
            name,
            old,
        )

    def _op_create_game(self, sess, params):
        name = params.get(PC_ROOM_NAME)
        if not name:
            name = f"room_{self.next_room_id}"
            self.next_room_id += 1
        name = str(name)
        version = getattr(sess, "version_key", "") or ""
        rkey = f"{version}\x00{name}"
        if sess.role == "master":
            if rkey in self.rooms:
                return (ERR_GAME_ID_EXISTS, f"Room {name} already exists", {})
            return (0, "", {PC_ROOM_NAME: name, PC_ADDRESS: self.advertise_addr})
        # game server
        room = self.rooms.get(rkey)
        if room is not None:
            nr = room.actor_nr_for_user(sess.user_id)
            if nr is None:
                return (ERR_GAME_ID_EXISTS, f"Room {name} already exists", {})
            self._bind_actor_session(room, nr, sess)
            sess.room = room
            sess.actor_nr = nr
            self._detach_user_other_rooms(sess.user_id, rkey, version)
            return self._join_response(room, nr)
        self._detach_user_other_rooms(sess.user_id, rkey, version)
        room = Room(name, sess.app_id, version)
        room.read_options(params)
        self._force_solo_training(room, version, name)
        room.fake_allowed = True
        self.rooms[rkey] = room
        log.info(
            "photon: room created %r max=%s extra=%s",
            name,
            room.max_players,
            {str(k): self._short(v) for k, v in room.extra_props.items()},
        )
        return self._add_actor_and_join(room, sess, params)

    def _op_join_game(self, sess, params):
        name = params.get(PC_ROOM_NAME)
        join_mode = int(params.get(PC_JOIN_MODE) or 0)
        name = str(name) if name else ""
        version = getattr(sess, "version_key", "") or ""
        rkey = f"{version}\x00{name}"
        if sess.role == "master":
            if not name:
                return (ERR_GAME_DOES_NOT_EXIST, "room name is empty", {})
            room = self.rooms.get(rkey)
            if room is None and join_mode != 1:
                return (ERR_GAME_DOES_NOT_EXIST, f"Room {name} does not exist", {})
            if room is not None:
                if not room.is_open:
                    return (ERR_GAME_CLOSED, "Room is closed", {})
                if room.real_actor_count() >= room.max_players:
                    return (ERR_GAME_FULL, "Room is full", {})
            return (0, "", {PC_ROOM_NAME: name, PC_ADDRESS: self.advertise_addr})
        # game server
        room = self.rooms.get(rkey)
        if room is None:
            if join_mode == 1:
                self._detach_user_other_rooms(sess.user_id, rkey, version)
                room = Room(name, sess.app_id, version)
                room.read_options(params)
                self._force_solo_training(room, version, name)
                room.fake_allowed = True
                self.rooms[rkey] = room
                return self._add_actor_and_join(room, sess, params)
            return (ERR_GAME_DOES_NOT_EXIST, f"Room {name} does not exist", {})
        if (
            room.fake_actor_nr is not None
            and room.actor_nr_for_user(sess.user_id) is None
        ):
            self._remove_fake_actor(room)
        if not room.is_open or room.real_actor_count() >= room.max_players:
            nr = room.actor_nr_for_user(sess.user_id)
            if nr is None:
                return (
                    ERR_GAME_FULL
                    if room.real_actor_count() >= room.max_players
                    else ERR_GAME_CLOSED,
                    "Room is full or closed",
                    {},
                )
        nr = room.actor_nr_for_user(sess.user_id)
        if nr is not None:
            # rejoin existing actor
            self._bind_actor_session(room, nr, sess)
            sess.room = room
            sess.actor_nr = nr
            self._detach_user_other_rooms(sess.user_id, room.key, version)
            return self._join_response(room, nr)
        self._detach_user_other_rooms(sess.user_id, room.key, version)
        return self._add_actor_and_join(room, sess, params)

    def _add_actor_and_join(self, room: Room, sess: Session, params: dict):
        if room.fake_actor_nr is not None:
            self._remove_fake_actor(room)
        nr = room.alloc_actor_nr()
        actor_props = params.get(PC_PLAYER_PROPERTIES)
        if not isinstance(actor_props, dict):
            actor_props = {}
        sess.room = room
        sess.actor_nr = nr
        room.actors[nr] = Actor(sess, actor_props)
        rc = self._join_response(room, nr)
        join_event_params = {
            PC_ACTOR_NR: nr,
            PC_PLAYER_PROPERTIES: P.GpHashtable(dict(actor_props)),
            PC_ACTOR_LIST: P.GpIntArray(sorted(room.actors.keys())),
        }
        cached = list(room.cached_events)

        def send_join_events():
            self._broadcast_event(room, EV_JOIN, join_event_params)
            for ev_code, ev_params in cached:
                sess.send_event(ev_code, ev_params)
            self._broadcast_game_list_update(room)

        # Send the operation response first, then the join event / cached events.
        sess.defer(send_join_events)
        return rc

    def _join_response(self, room: Room, actor_nr: int):
        actors_nested = P.GpHashtable(
            {nr: P.GpHashtable(dict(a.props)) for nr, a in room.actors.items()}
        )
        params = {
            PC_ACTOR_NR: int(actor_nr),
            PC_ACTOR_LIST: P.GpIntArray(sorted(room.actors.keys())),
            PC_PLAYER_PROPERTIES: actors_nested,
            PC_GAME_PROPERTIES: room.info_props(),
        }
        return (0, "", params)

    def _op_join_random(self, sess, params):
        if sess.room is not None:
            return (ERR_NO_RANDOM_MATCH, "already in room", {})
        expected = params.get(PC_GAME_PROPERTIES)
        sql_filter = params.get(245)
        lobby_name = str(params.get(213) or "")
        candidates = []
        for room in self.rooms.values():
            if not room.is_open or not room.is_visible:
                continue
            if room.real_actor_count() >= room.max_players:
                continue
            if sess.app_id and room.app_id and room.app_id != sess.app_id:
                continue
            if getattr(sess, "version_key", "") and room.version != getattr(sess, "version_key", ""):
                continue
            if lobby_name and room.lobby_name and room.lobby_name != lobby_name:
                continue
            if isinstance(expected, dict) and not self._room_matches(room, expected):
                continue
            if sql_filter and not self._room_matches_sql(room, str(sql_filter)):
                continue
            candidates.append(room)
        if not candidates:
            return (ERR_NO_RANDOM_MATCH, "No match found", {})
        room = candidates[0]
        return (0, "", {PC_ROOM_NAME: room.name, PC_ADDRESS: self.advertise_addr})

    @staticmethod
    def _room_matches_sql(room: Room, sql: str):
        props = room.extra_props
        for part in re.split(r"\s+AND\s+", sql.strip(), flags=re.IGNORECASE):
            part = part.strip().strip("()")
            if not part:
                continue
            m = re.match(r"^([A-Za-z0-9_]+)\s+IN\s*\((.*)\)$", part, re.IGNORECASE)
            if m:
                key = m.group(1)
                vals = set()
                for a, b, c in re.findall(
                    r"'([^']*)'|\"([^\"]*)\"|([^,]+)", m.group(2)
                ):
                    vals.add((a or b or c).strip().strip("'\""))
                rv = props.get(key)
                if rv is None or str(rv) not in vals:
                    return False
                continue
            m = re.match(r"^([A-Za-z0-9_]+)\s*(>=|<=|=|>|<)\s*(.+)$", part)
            if not m:
                continue
            key, op, rhs = m.groups()
            rhs = rhs.strip().strip("'\"")
            rv = props.get(key)
            if rv is None:
                return False
            if op == "=":
                if str(rv) == rhs:
                    continue
                try:
                    if float(rv) == float(rhs):
                        continue
                except (TypeError, ValueError):
                    pass
                return False
            try:
                a = float(rv)
                b = float(rhs)
            except (TypeError, ValueError):
                return False
            if op == ">=" and not a >= b:
                return False
            if op == "<=" and not a <= b:
                return False
            if op == ">" and not a > b:
                return False
            if op == "<" and not a < b:
                return False
        return True

    @staticmethod
    def _room_matches(room: Room, expected: dict):
        info = room.info_props()
        for k, v in expected.items():
            if k == P.GpByte(GK_MAX_PLAYERS):
                continue
            if k not in info or info[k] != v:
                return False
        return True

    def _op_leave(self, sess, params):
        room = sess.room
        if room is not None:
            actor_nr = sess.actor_nr
            sess.room = None
            sess.actor_nr = 0
            self._remove_actor(room, actor_nr)
        return (0, "", {})

    def _remove_actor(self, room: Room, actor_nr: int):
        actor = room.actors.pop(actor_nr, None)
        if actor is None:
            return
        remaining = [
            a
            for a in room.actors.values()
            if a.session is not None and not a.session.closed
        ]
        if remaining:
            ev = {PC_ACTOR_NR: int(actor_nr)}
            if room.actors:
                ev[PC_MASTER_CLIENT_ID] = int(room.master_actor_nr())
            for a in room.actors.values():
                if a.session is not None and not a.session.closed:
                    a.session.send_event(EV_LEAVE, ev)
        else:
            room.actors.clear()
            room.fake_actor_nr = None
            self.rooms.pop(room.key, None)
        self._broadcast_game_list_update(room)

    def _op_raise_event(self, sess, params):
        room = sess.room
        if room is None:
            return None
        if room.fake_actor_nr is not None and sess.actor_nr != room.fake_actor_nr:
            # Real player is active in the match: drop the filler actor and
            # stop tick() from adding it back.
            room.fake_allowed = False
            self._remove_fake_actor(room)
        code = int(params.get(PC_CODE, 0)) & 0xFF
        data = params.get(PC_DATA)
        cache = params.get(PC_CACHE)
        ev_params = {PC_ACTOR_NR: int(sess.actor_nr)}
        if data is not None:
            ev_params[PC_DATA] = data
        # event cache
        if cache is not None:
            c = int(cache)
            if c in (4, 5):
                room.cached_events.append((code, dict(ev_params)))
            elif c in (6, 7, 8, 9, 10):
                # remove cached events matching event code (and data if given)
                def keep(item):
                    ic, ip = item
                    if ic != code:
                        return True
                    if data is not None and ip.get(PC_DATA) != data:
                        return True
                    return False

                room.cached_events = [it for it in room.cached_events if keep(it)]
        # targets
        targets = []
        actor_list = params.get(PC_ACTOR_LIST)
        if isinstance(actor_list, (list, tuple)) and PC_ACTOR_LIST in params:
            want = {int(x) for x in actor_list}
            targets = [a for nr, a in room.actors.items() if nr in want]
        elif PC_RECEIVER_GROUP in params:
            rg = int(params.get(PC_RECEIVER_GROUP) or 0)
            if rg == 1:  # All
                targets = list(room.actors.values())
            elif rg == 2:  # MasterClient
                m = room.master_actor_nr()
                targets = [room.actors[m]] if m in room.actors else []
            else:  # Others
                targets = [a for nr, a in room.actors.items() if nr != sess.actor_nr]
        else:
            targets = [a for nr, a in room.actors.items() if nr != sess.actor_nr]
        for t in targets:
            s = t.session
            if s is None or s.closed:
                continue
            s.send_event(code, ev_params)
        return None

    def _op_set_properties(self, sess, params):
        room = sess.room
        if room is None:
            return (ERR_GAME_DOES_NOT_EXIST, "not in room", {})
        props = params.get(PC_PROPERTIES)
        if not isinstance(props, dict):
            props = {}
        target = params.get(PC_ACTOR_NR)
        if target is not None and int(target) != 0:
            target_nr = int(target)
            actor = room.actors.get(target_nr)
            if actor is None:
                return (ERR_GAME_DOES_NOT_EXIST, "actor not found", {})
            delta = P.GpHashtable()
            for k, v in props.items():
                if v is None:
                    actor.props.pop(k, None)
                else:
                    actor.props[k] = v
                delta[k] = v
            ev = {
                PC_ACTOR_NR: int(target_nr),
                PC_TARGET_ACTOR_NR: int(target_nr),
                PC_PROPERTIES: delta,
            }
            self._broadcast_event(room, EV_PROPERTIES_CHANGED, ev)
        else:
            delta = P.GpHashtable()
            for k, v in props.items():
                if isinstance(k, int) and not isinstance(k, bool):
                    if k == GK_MAX_PLAYERS:
                        room.max_players = int(v) & 0xFF
                    elif k == GK_IS_VISIBLE:
                        room.is_visible = bool(v)
                    elif k == GK_IS_OPEN:
                        room.is_open = bool(v)
                    elif k == GK_MASTER_CLIENT_ID:
                        # only server should update master; accept if target actor exists
                        if v is None or int(v) in room.actors or int(v) == 0:
                            pass
                    delta[k] = v
                elif isinstance(k, str):
                    if v is None:
                        room.extra_props.pop(k, None)
                    else:
                        room.extra_props[k] = v
                    delta[k] = v
            ev = {
                PC_ACTOR_NR: int(sess.actor_nr),
                PC_TARGET_ACTOR_NR: 0,
                PC_PROPERTIES: delta,
            }
            self._broadcast_event(room, EV_PROPERTIES_CHANGED, ev)
            self._broadcast_game_list_update(room)
        return (0, "", {})

    def _op_get_properties(self, sess, params):
        room = sess.room
        if room is None:
            return (ERR_GAME_DOES_NOT_EXIST, "not in room", {})
        actors_nested = P.GpHashtable(
            {nr: P.GpHashtable(dict(a.props)) for nr, a in room.actors.items()}
        )
        return (
            0,
            "",
            {
                PC_GAME_PROPERTIES: room.info_props(),
                PC_PLAYER_PROPERTIES: actors_nested,
            },
        )

    def _op_find_friends(self, sess, params):
        ids = params.get(PC_FIND_FRIENDS_REQ) or []
        ids = list(ids) if isinstance(ids, (list, tuple)) else []
        online = [False for _ in ids]
        rooms = ["" for _ in ids]
        return (0, "", {PC_FIND_FRIENDS_ONLINE: online, PC_FIND_FRIENDS_ROOMS: rooms})

    def _op_get_game_list(self, sess, params):
        return (0, "", {PC_GAME_LIST: self._game_list()})

    def _op_change_groups(self, sess, params):
        return (0, "", {})

    # ---------------- room/lobby helpers ----------------
    def _broadcast_event(
        self, room: Room, code: int, params: dict, include=None, exclude=None
    ):
        for actor in list(room.actors.values()):
            s = actor.session
            if s is None or s.closed:
                continue
            if exclude is not None and s is exclude:
                continue
            if include is not None and s is not include:
                continue
            s.send_event(code, params)

    def _game_list(self, version=None):
        out = P.GpHashtable()
        for room in self.rooms.values():
            if not room.is_visible:
                continue
            if version is not None and room.version != version:
                continue
            out[room.name] = room.info_props()
        return out

    def _send_game_list(self, sess):
        if sess.closed or sess.role != "master":
            return
        sess.send_event(
            EV_GAME_LIST,
            {PC_GAME_LIST: self._game_list(getattr(sess, "version_key", None))},
        )

    def _broadcast_game_list_update(self, room: Room):
        info = room.info_props()
        if room.key not in self.rooms:
            info = P.GpHashtable({P.GpByte(GK_REMOVED): True})
        payload = {PC_GAME_LIST: P.GpHashtable({room.name: info})}
        for s in list(self.sessions.values()):
            if s.closed or not s.in_lobby or s.role != "master":
                continue
            if room.version and getattr(s, "version_key", "") != room.version:
                continue
            s.send_event(EV_GAME_LIST_UPDATE, payload)


async def start_photon_server(
    host="0.0.0.0", port=5055, advertise_host=None, version_config=None
):
    loop = asyncio.get_running_loop()
    server = PhotonServer(host, port, advertise_host, version_config=version_config)
    await loop.create_datagram_endpoint(lambda: server, local_addr=(host, port))
    server.start_ticks()
    return server
