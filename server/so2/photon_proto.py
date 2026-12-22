"""EG UDP transport + Photon Protocol16 for PUN 1.96 compatible server.

Wire format was recovered from Photon3Unity3D 1.96 (PUN 1.96):
  UDP datagram: header 12 bytes (>hBBii: peerId, flags, commandCount, time, challenge)
  + commands (NCommand, see CommandType constants)
  Payload message: magic 0xF3 + type (Init=0, InitResponse=1, Operation=2,
  OperationResponse=3, Event=4, InternalOperationRequest=6, InternalOperationResponse=7)
"""

import struct

# --- EG message types ---
EG_INIT = 0
EG_INIT_RESPONSE = 1
EG_OPERATION = 2
EG_OPERATION_RESPONSE = 3
EG_EVENT = 4
EG_INTERNAL_OPERATION_REQUEST = 6
EG_INTERNAL_OPERATION_RESPONSE = 7
EG_MAGIC = 0xF3

# --- NCommand types ---
CT_NONE = 0
CT_ACK = 1
CT_CONNECT = 2
CT_VERIFYCONNECT = 3
CT_DISCONNECT = 4
CT_PING = 5
CT_SENDRELIABLE = 6
CT_SENDUNRELIABLE = 7
CT_SENDFRAGMENT = 8
CT_SENDUNSEQUENCED = 11
CT_SERVER_TIME = 12
CT_SEND_UNRELIABLE_PROCESSED = 13
CT_SEND_RELIABLE_UNSEQUENCED = 14
CT_SEND_FRAGMENT_UNSEQUENCED = 15
CT_ACK_UNSEQUENCED = 16

CMD_FLAG_UNRELIABLE = 0
CMD_FLAG_RELIABLE = 1
CMD_FLAG_UNRELIABLE_UNSEQUENCED = 2
CMD_FLAG_RELIABLE_UNSEQUENCED = 3

# --- Protocol16 GpType codes ---
GP_UNKNOWN = 0
GP_NULL = 42
GP_DICT = 68
GP_STRARR = 97
GP_BYTE = 98
GP_CUSTOM = 99
GP_DOUBLE = 100
GP_EVENT = 101
GP_FLOAT = 102
GP_HASHTABLE = 104
GP_INT = 105
GP_SHORT = 107
GP_LONG = 108
GP_INTARR = 110
GP_BOOL = 111
GP_OPRESP = 112
GP_OPREQ = 113
GP_STR = 115
GP_BYTEARR = 120
GP_ARRAY = 121
GP_OBJARR = 122


# --- typed wrappers to preserve exact wire types ---
class GpByte(int):
    pass


class GpShort(int):
    pass


class GpLong(int):
    pass


class GpFloat(float):
    pass


class GpDouble(float):
    pass


class GpByteArray(bytes):
    pass


class GpStringArray(list):
    pass


class GpIntArray(list):
    pass


class GpObjectArray(list):
    pass


class GpHashtable(dict):
    pass


class GpDictionary(dict):
    pass


# ---------------- Protocol16 ----------------


def _enc_str(s: str) -> bytes:
    b = s.encode("utf-8")
    if len(b) > 32767:
        raise ValueError("string too long for protocol16")
    return struct.pack(">h", len(b)) + b


def _encode_value(v, out: bytearray):
    if v is None:
        out.append(GP_NULL)
        return
    if isinstance(v, GpDictionary):
        out.append(GP_DICT)
        out.append(0)
        out.append(0)
        out += struct.pack(">h", len(v))
        for k, val in v.items():
            _encode_value(k, out)
            _encode_value(val, out)
        return
    if isinstance(v, dict):
        out.append(GP_HASHTABLE)
        out += struct.pack(">h", len(v))
        for k, val in v.items():
            _encode_value(k, out)
            _encode_value(val, out)
        return
    if isinstance(v, bool):
        out.append(GP_BOOL)
        out.append(1 if v else 0)
        return
    if isinstance(v, GpByte):
        out.append(GP_BYTE)
        out.append(int(v) & 0xFF)
        return
    if isinstance(v, GpShort):
        out.append(GP_SHORT)
        out += struct.pack(">h", int(v))
        return
    if isinstance(v, GpLong):
        out.append(GP_LONG)
        out += struct.pack(">q", int(v))
        return
    if isinstance(v, int):
        out.append(GP_INT)
        out += struct.pack(">i", v)
        return
    if isinstance(v, GpFloat):
        out.append(GP_FLOAT)
        out += struct.pack(">f", float(v))
        return
    if isinstance(v, GpDouble):
        out.append(GP_DOUBLE)
        out += struct.pack(">d", float(v))
        return
    if isinstance(v, float):
        out.append(GP_FLOAT)
        out += struct.pack(">f", v)
        return
    if isinstance(v, str):
        out.append(GP_STR)
        out += _enc_str(v)
        return
    if isinstance(v, (bytes, bytearray)):
        out.append(GP_BYTEARR)
        out += struct.pack(">i", len(v))
        out += bytes(v)
        return
    if isinstance(v, GpStringArray):
        out.append(GP_STRARR)
        out += struct.pack(">h", len(v))
        for s in v:
            out += _enc_str(str(s))
        return
    if isinstance(v, GpIntArray):
        out.append(GP_ARRAY)
        out += struct.pack(">h", len(v))
        out.append(GP_INT)
        for x in v:
            out += struct.pack(">i", int(x))
        return
    if isinstance(v, GpObjectArray):
        out.append(GP_OBJARR)
        out += struct.pack(">h", len(v))
        for x in v:
            _encode_value(x, out)
        return
    if isinstance(v, (list, tuple)):
        if all(isinstance(x, str) for x in v):
            _encode_value(GpStringArray(v), out)
            return
        if all(isinstance(x, bool) for x in v):
            out.append(GP_ARRAY)
            out += struct.pack(">h", len(v))
            out.append(GP_BOOL)
            for x in v:
                out.append(1 if x else 0)
            return
        if all(isinstance(x, int) and not isinstance(x, bool) for x in v):
            _encode_value(GpIntArray(v), out)
            return
        if all(isinstance(x, float) for x in v):
            out.append(GP_ARRAY)
            out += struct.pack(">h", len(v))
            out.append(GP_FLOAT)
            for x in v:
                out += struct.pack(">f", x)
            return
        out.append(GP_OBJARR)
        out += struct.pack(">h", len(v))
        for x in v:
            _encode_value(x, out)
        return
    raise TypeError(f"cannot serialize {type(v)!r}: {v!r}")


def serialize_value(v) -> bytes:
    out = bytearray()
    _encode_value(v, out)
    return bytes(out)


def _dec_str(buf: bytes, pos: int):
    (n,) = struct.unpack_from(">h", buf, pos)
    pos += 2
    s = buf[pos : pos + n].decode("utf-8", "replace")
    return s, pos + n


def _dec_array(buf: bytes, pos: int):
    (count,) = struct.unpack_from(">h", buf, pos)
    pos += 2
    etype = buf[pos]
    pos += 1
    arr = []
    if etype == GP_ARRAY:
        for _ in range(count):
            sub, pos = _dec_array(buf, pos)
            arr.append(sub)
        return arr, pos
    if etype == GP_BYTEARR:
        for _ in range(count):
            sub, pos = _dec_byte_array_sized(buf, pos)
            arr.append(sub)
        return arr, pos
    for _ in range(count):
        val, pos = _dec_value(buf, pos, etype)
        arr.append(val)
    return arr, pos


def _dec_byte_array_sized(buf: bytes, pos: int):
    (n,) = struct.unpack_from(">i", buf, pos)
    pos += 4
    return bytes(buf[pos : pos + n]), pos + n


def _dec_value(buf: bytes, pos: int, code: int | None = None):
    if code is None:
        code = buf[pos]
        pos += 1
    if code in (GP_UNKNOWN, GP_NULL):
        return None, pos
    if code == GP_BYTE:
        return GpByte(buf[pos]), pos + 1
    if code == GP_BOOL:
        return bool(buf[pos]), pos + 1
    if code == GP_SHORT:
        return GpShort(struct.unpack_from(">h", buf, pos)[0]), pos + 2
    if code == GP_INT:
        return struct.unpack_from(">i", buf, pos)[0], pos + 4
    if code == GP_LONG:
        return GpLong(struct.unpack_from(">q", buf, pos)[0]), pos + 8
    if code == GP_FLOAT:
        return struct.unpack_from(">f", buf, pos)[0], pos + 4
    if code == GP_DOUBLE:
        return struct.unpack_from(">d", buf, pos)[0], pos + 8
    if code == GP_STR:
        return _dec_str(buf, pos)
    if code == GP_BYTEARR:
        return _dec_byte_array_sized(buf, pos)
    if code == GP_HASHTABLE:
        (n,) = struct.unpack_from(">h", buf, pos)
        pos += 2
        d = {}
        for _ in range(n):
            k, pos = _dec_value(buf, pos)
            v, pos = _dec_value(buf, pos)
            d[k] = v
        return d, pos
    if code == GP_DICT:
        kt, vt = buf[pos], buf[pos + 1]
        pos += 2
        (n,) = struct.unpack_from(">h", buf, pos)
        pos += 2
        d = {}
        for _ in range(n):
            if kt in (0, GP_NULL):
                k, pos = _dec_value(buf, pos)
            else:
                k, pos = _dec_value(buf, pos, kt)
            if vt in (0, GP_NULL):
                v, pos = _dec_value(buf, pos)
            else:
                v, pos = _dec_value(buf, pos, vt)
            d[k] = v
        return d, pos
    if code == GP_STRARR:
        (n,) = struct.unpack_from(">h", buf, pos)
        pos += 2
        arr = []
        for _ in range(n):
            s, pos = _dec_str(buf, pos)
            arr.append(s)
        return arr, pos
    if code == GP_INTARR:
        (n,) = struct.unpack_from(">i", buf, pos)
        pos += 4
        arr = []
        for _ in range(n):
            arr.append(struct.unpack_from(">i", buf, pos)[0])
            pos += 4
        return arr, pos
    if code == GP_ARRAY:
        return _dec_array(buf, pos)
    if code == GP_OBJARR:
        (n,) = struct.unpack_from(">h", buf, pos)
        pos += 2
        arr = []
        for _ in range(n):
            val, pos = _dec_value(buf, pos)
            arr.append(val)
        return arr, pos
    if code == GP_CUSTOM:
        pos += 1  # custom type code
        (n,) = struct.unpack_from(">h", buf, pos)
        pos += 2
        return bytes(buf[pos : pos + n]), pos + n
    if code == GP_EVENT:
        ecode = buf[pos]
        pos += 1
        params, pos = decode_params(buf, pos)
        return {"code": ecode, "params": params}, pos
    raise ValueError(f"unsupported GpType {code} at {pos}")


def decode_params(buf: bytes, pos: int = 0):
    (n,) = struct.unpack_from(">h", buf, pos)
    pos += 2
    params = {}
    for _ in range(n):
        key = buf[pos]
        pos += 1
        val, pos = _dec_value(buf, pos)
        params[key] = val
    return params, pos


def encode_params(params: dict) -> bytes:
    out = bytearray(struct.pack(">h", len(params)))
    for k, v in params.items():
        out.append(int(k) & 0xFF)
        _encode_value(v, out)
    return bytes(out)


def encode_operation_request(op_code: int, params: dict) -> bytes:
    return bytes([op_code & 0xFF]) + encode_params(params)


def decode_operation_request(body: bytes):
    op_code = body[0]
    params, _ = decode_params(body, 1)
    return op_code, params


def encode_operation_response(
    op_code: int, return_code: int = 0, debug: str = "", params: dict | None = None
) -> bytes:
    out = bytearray([op_code & 0xFF])
    out += struct.pack(">h", return_code)
    if debug:
        _encode_value(str(debug), out)
    else:
        out.append(GP_NULL)
    out += encode_params(params or {})
    return bytes(out)


def decode_operation_response(body: bytes):
    op_code = body[0]
    (rc,) = struct.unpack_from(">h", body, 1)
    pos = 3
    debug, pos = _dec_value(body, pos)
    params, _ = decode_params(body, pos)
    return op_code, rc, debug, params


def encode_event_data(code: int, params: dict) -> bytes:
    return bytes([code & 0xFF]) + encode_params(params)


def decode_event_data(body: bytes):
    code = body[0]
    params, _ = decode_params(body, 1)
    return code, params


def eg_message(msg_type: int, body: bytes = b"") -> bytes:
    return bytes([EG_MAGIC, msg_type & 0x7F]) + body


def eg_operation_request(op_code: int, params: dict) -> bytes:
    return eg_message(EG_OPERATION, encode_operation_request(op_code, params))


def eg_operation_response(
    op_code: int, return_code: int = 0, debug: str = "", params: dict | None = None
) -> bytes:
    return eg_message(
        EG_OPERATION_RESPONSE,
        encode_operation_response(op_code, return_code, debug, params),
    )


def eg_event(code: int, params: dict) -> bytes:
    return eg_message(EG_EVENT, encode_event_data(code, params))


def eg_internal_response(
    op_code: int, return_code: int = 0, debug: str = "", params: dict | None = None
) -> bytes:
    return eg_message(
        EG_INTERNAL_OPERATION_RESPONSE,
        encode_operation_response(op_code, return_code, debug, params),
    )


# ---------------- EG UDP packets / commands ----------------


def parse_datagram(data: bytes):
    if len(data) < 12:
        return None, []
    peer_id, flags, count, srv_time, challenge = struct.unpack_from(">hBBii", data, 0)
    header = {
        "peer_id": peer_id,
        "flags": flags,
        "count": count,
        "time": srv_time,
        "challenge": challenge,
    }
    pos = 12
    cmds = []
    for _ in range(count):
        cmd, pos = parse_command(data, pos)
        if cmd is None:
            break
        cmds.append(cmd)
    return header, cmds


def parse_command(data: bytes, pos: int):
    if pos + 12 > len(data):
        return None, pos
    start = pos
    ctype, channel, flags, reserved, size, rel_seq = struct.unpack_from(
        ">BBBBii", data, pos
    )
    pos += 12
    cmd = {
        "type": ctype,
        "channel": channel,
        "flags": flags,
        "reserved": reserved,
        "size": size,
        "reliable_seq": rel_seq,
        "payload": b"",
    }
    if ctype in (CT_ACK, CT_ACK_UNSEQUENCED):
        cmd["ack_seq"], cmd["ack_time"] = struct.unpack_from(">ii", data, pos)
        pos += 8
    elif ctype == CT_VERIFYCONNECT:
        cmd["peer_id"] = struct.unpack_from(">h", data, pos)[0]
        pos += 32
    elif ctype == CT_SENDUNRELIABLE:
        cmd["unreliable_seq"] = struct.unpack_from(">i", data, pos)[0]
        pos += 4
        n = max(0, size - 16)
        cmd["payload"] = bytes(data[pos : pos + n])
        pos += n
    elif ctype == CT_SENDUNSEQUENCED:
        cmd["unsequenced_group"] = struct.unpack_from(">i", data, pos)[0]
        pos += 4
        n = max(0, size - 16)
        cmd["payload"] = bytes(data[pos : pos + n])
        pos += n
    elif ctype in (CT_SENDFRAGMENT, CT_SEND_FRAGMENT_UNSEQUENCED):
        (
            cmd["start_seq"],
            cmd["fragment_count"],
            cmd["fragment_number"],
            cmd["total_length"],
            cmd["fragment_offset"],
        ) = struct.unpack_from(">iiiii", data, pos)
        pos += 20
        n = max(0, size - 32)
        cmd["payload"] = bytes(data[pos : pos + n])
        pos += n
    else:
        n = max(0, size - 12)
        cmd["payload"] = bytes(data[pos : pos + n])
        pos += n
    # trust command size for stepping to next command
    end = start + max(size, 12)
    return cmd, end


def build_header(
    peer_id: int, challenge: int, count: int, srv_time: int, flags: int = 0
) -> bytes:
    return struct.pack(">hBBii", peer_id, flags, count, srv_time, challenge)


def build_command(
    ctype: int,
    channel: int,
    flags: int,
    reserved: int,
    reliable_seq: int,
    payload: bytes = b"",
    **kw,
) -> bytes:
    extra = bytearray()
    if ctype in (CT_ACK, CT_ACK_UNSEQUENCED):
        extra += struct.pack(">ii", kw.get("ack_seq", 0), kw.get("ack_time", 0))
    elif ctype == CT_VERIFYCONNECT:
        extra += struct.pack(">h", kw.get("peer_id", 0))
        extra += kw.get("connect_data", b"\x00" * 30)[:30].ljust(30, b"\x00")
    elif ctype == CT_SENDUNRELIABLE:
        extra += struct.pack(">i", kw.get("unreliable_seq", 0))
    elif ctype == CT_SENDUNSEQUENCED:
        extra += struct.pack(">i", kw.get("unsequenced_group", 0))
    elif ctype in (CT_SENDFRAGMENT, CT_SEND_FRAGMENT_UNSEQUENCED):
        extra += struct.pack(
            ">iiiii",
            kw.get("start_seq", 0),
            kw.get("fragment_count", 1),
            kw.get("fragment_number", 0),
            kw.get("total_length", len(payload)),
            kw.get("fragment_offset", 0),
        )
    size = 12 + len(extra) + len(payload)
    return (
        struct.pack(">BBBBii", ctype, channel, flags, reserved, size, reliable_seq)
        + bytes(extra)
        + payload
    )
