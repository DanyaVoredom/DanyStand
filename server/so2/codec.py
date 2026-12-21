"""Protobuf RPC framing and BinaryValue helpers for Standoff 2 0.11.0."""
import struct

from proto_gen import axlebolt_rpc_pb2 as rpc
from proto_gen import axlebolt_bolt_pb2 as bolt

MAX_FRAME = 16 * 1024 * 1024


def frame(payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + payload


def parse_request(payload: bytes) -> rpc.RpcRequest:
    req = rpc.RpcRequest()
    req.ParseFromString(payload)
    return req


def bv_null() -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=True)


def bv_msg(msg) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=msg.SerializeToString())


def bv_bytes(data: bytes) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=rpc.Byte(value=data).SerializeToString())


def bv_str(value: str) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=rpc.String(value=value).SerializeToString())


def bv_int(value: int) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=rpc.Integer(value=value).SerializeToString())


def bv_long(value: int) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=rpc.Long(value=value).SerializeToString())


def bv_bool(value: bool) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=rpc.Boolean(value=bool(value)).SerializeToString())


def bv_float(value: float) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=rpc.Float(value=value).SerializeToString())


def bv_double(value: float) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, one=rpc.Double(value=value).SerializeToString())


def bv_array(items) -> rpc.BinaryValue:
    """items: iterable of bytes (already serialized protobuf messages)."""
    return rpc.BinaryValue(isNull=False, array=list(items))


def bv_msg_array(msgs) -> rpc.BinaryValue:
    return rpc.BinaryValue(isNull=False, array=[m.SerializeToString() for m in msgs])


def bv_str_array(values) -> rpc.BinaryValue:
    return rpc.BinaryValue(
        isNull=False,
        array=[rpc.String(value=v).SerializeToString() for v in values],
    )


def bv_int_array(values) -> rpc.BinaryValue:
    return rpc.BinaryValue(
        isNull=False,
        array=[rpc.Integer(value=int(v)).SerializeToString() for v in values],
    )


def make_response(req_id: str, ret: rpc.BinaryValue) -> rpc.ResponseMessage:
    rr = rpc.RpcResponse(id=req_id)
    getattr(rr, "return").CopyFrom(ret)
    return rpc.ResponseMessage(rpcResponse=rr)


def make_error(req_id: str, code: int, params: dict | None = None, exc_id: int = 0) -> rpc.ResponseMessage:
    exc = rpc.Exception(id=exc_id, code=code, params={k: str(v) for k, v in (params or {}).items()})
    return rpc.ResponseMessage(rpcResponse=rpc.RpcResponse(id=req_id, exception=exc))


def make_event(listener: str, event: str, params: list[rpc.BinaryValue]) -> rpc.ResponseMessage:
    return rpc.ResponseMessage(
        eventResponse=rpc.EventResponse(listenerName=listener, eventName=event, params=params)
    )


# ---- decoding client params ----

def parse_msg(cls, bv: rpc.BinaryValue):
    if bv is None or bv.isNull:
        return None
    msg = cls()
    msg.ParseFromString(bv.one)
    return msg


def parse_str(bv: rpc.BinaryValue) -> str | None:
    if bv is None or bv.isNull:
        return None
    m = rpc.String()
    m.ParseFromString(bv.one)
    return m.value


def parse_int(bv: rpc.BinaryValue) -> int | None:
    if bv is None or bv.isNull:
        return None
    m = rpc.Integer()
    m.ParseFromString(bv.one)
    return m.value


def parse_long(bv: rpc.BinaryValue) -> int | None:
    if bv is None or bv.isNull:
        return None
    m = rpc.Long()
    m.ParseFromString(bv.one)
    return m.value


def parse_bool(bv: rpc.BinaryValue) -> bool | None:
    if bv is None or bv.isNull:
        return None
    m = rpc.Boolean()
    m.ParseFromString(bv.one)
    return m.value


def parse_bytes(bv: rpc.BinaryValue) -> bytes | None:
    if bv is None or bv.isNull:
        return None
    m = rpc.ByteArray()
    m.ParseFromString(bv.one)
    return m.value


def parse_enum(bv: rpc.BinaryValue) -> int | None:
    if bv is None or bv.isNull:
        return None
    try:
        m = rpc.Enum()
        m.ParseFromString(bv.one)
        return m.value
    except Exception:
        return parse_int(bv)


def parse_list(bv: rpc.BinaryValue):
    if bv is None or bv.isNull:
        return []
    return list(bv.array)
