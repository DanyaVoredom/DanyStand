"""Protocol framing and BinaryValue helpers for one RPC schema version."""

import struct

from proto_gen import axlebolt_rpc_pb2 as _default_rpc

MAX_FRAME = 16 * 1024 * 1024


class Codec:
    def __init__(self, rpc_mod):
        self.rpc = rpc_mod

    def frame(self, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + payload

    def parse_request(self, payload: bytes):
        req = self.rpc.RpcRequest()
        req.ParseFromString(payload)
        return req

    def bv_null(self):
        return self.rpc.BinaryValue(isNull=True)

    def bv_msg(self, msg):
        return self.rpc.BinaryValue(isNull=False, one=msg.SerializeToString())

    def bv_bytes(self, data: bytes):
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.Byte(value=data).SerializeToString()
        )

    def bv_str(self, value: str):
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.String(value=value).SerializeToString()
        )

    def bv_int(self, value: int):
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.Integer(value=value).SerializeToString()
        )

    def bv_long(self, value: int):
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.Long(value=value).SerializeToString()
        )

    def bv_bool(self, value: bool):
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.Boolean(value=bool(value)).SerializeToString()
        )

    def bv_float(self, value: float):
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.Float(value=value).SerializeToString()
        )

    def bv_double(self, value: float):
        return self.rpc.BinaryValue(
            isNull=False, one=self.rpc.Double(value=value).SerializeToString()
        )

    def bv_array(self, items):
        """items: iterable of bytes (already serialized protobuf messages)."""
        return self.rpc.BinaryValue(isNull=False, array=list(items))

    def bv_msg_array(self, msgs):
        return self.rpc.BinaryValue(
            isNull=False, array=[m.SerializeToString() for m in msgs]
        )

    def bv_str_array(self, values):
        return self.rpc.BinaryValue(
            isNull=False,
            array=[self.rpc.String(value=v).SerializeToString() for v in values],
        )

    def bv_int_array(self, values):
        return self.rpc.BinaryValue(
            isNull=False,
            array=[self.rpc.Integer(value=int(v)).SerializeToString() for v in values],
        )

    def make_response(self, req_id: str, ret):
        rr = self.rpc.RpcResponse(id=req_id)
        getattr(rr, "return").CopyFrom(ret)
        return self.rpc.ResponseMessage(rpcResponse=rr)

    def make_error(
        self, req_id: str, code: int, params: dict | None = None, exc_id: int = 0
    ):
        exc = self.rpc.Exception(
            id=exc_id, code=code, params={k: str(v) for k, v in (params or {}).items()}
        )
        return self.rpc.ResponseMessage(
            rpcResponse=self.rpc.RpcResponse(id=req_id, exception=exc)
        )

    def make_event(self, listener: str, event: str, params: list):
        return self.rpc.ResponseMessage(
            eventResponse=self.rpc.EventResponse(
                listenerName=listener, eventName=event, params=params
            )
        )

    @staticmethod
    def parse_msg(cls, bv):
        if bv is None or bv.isNull:
            return None
        msg = cls()
        msg.ParseFromString(bv.one)
        return msg

    def parse_str(self, bv):
        if bv is None or bv.isNull:
            return None
        m = self.rpc.String()
        m.ParseFromString(bv.one)
        return m.value

    def parse_int(self, bv):
        if bv is None or bv.isNull:
            return None
        m = self.rpc.Integer()
        m.ParseFromString(bv.one)
        return m.value

    def parse_long(self, bv):
        if bv is None or bv.isNull:
            return None
        m = self.rpc.Long()
        m.ParseFromString(bv.one)
        return m.value

    def parse_bool(self, bv):
        if bv is None or bv.isNull:
            return None
        m = self.rpc.Boolean()
        m.ParseFromString(bv.one)
        return m.value

    def parse_bytes(self, bv):
        if bv is None or bv.isNull:
            return None
        m = self.rpc.ByteArray()
        m.ParseFromString(bv.one)
        return m.value

    def parse_enum(self, bv):
        if bv is None or bv.isNull:
            return None
        try:
            m = self.rpc.Enum()
            m.ParseFromString(bv.one)
            return m.value
        except Exception:
            return self.parse_int(bv)

    @staticmethod
    def parse_list(bv):
        if bv is None or bv.isNull:
            return []
        return list(bv.array)


_default = Codec(_default_rpc)

# Backwards-compatible module-level API (0.11.0 / base RPC schema).
frame = _default.frame
parse_request = _default.parse_request
bv_null = _default.bv_null
bv_msg = _default.bv_msg
bv_bytes = _default.bv_bytes
bv_str = _default.bv_str
bv_int = _default.bv_int
bv_long = _default.bv_long
bv_bool = _default.bv_bool
bv_float = _default.bv_float
bv_double = _default.bv_double
bv_array = _default.bv_array
bv_msg_array = _default.bv_msg_array
bv_str_array = _default.bv_str_array
bv_int_array = _default.bv_int_array
make_response = _default.make_response
make_error = _default.make_error
make_event = _default.make_event
parse_msg = _default.parse_msg
parse_str = _default.parse_str
parse_int = _default.parse_int
parse_long = _default.parse_long
parse_bool = _default.parse_bool
parse_bytes = _default.parse_bytes
parse_enum = _default.parse_enum
parse_list = _default.parse_list
