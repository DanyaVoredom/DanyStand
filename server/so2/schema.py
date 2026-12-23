"""Per-version protobuf schema loading and small cross-version aliases."""

import importlib

from .codec import Codec

VERSION_MODULES = {
    "0.10.11": (
        "proto_gen.v0_10_11.v0_10_11_rpc_pb2",
        "proto_gen.v0_10_11.v0_10_11_bolt_pb2",
    ),
    "0.11.0": ("proto_gen.axlebolt_rpc_pb2", "proto_gen.axlebolt_bolt_pb2"),
    "0.12.0": (
        "proto_gen.v0_12_0.v0_12_0_rpc_pb2",
        "proto_gen.v0_12_0.v0_12_0_bolt_pb2",
    ),
    "0.15.6": (
        "proto_gen.v0_15_6.v0_15_6_rpc_pb2",
        "proto_gen.v0_15_6.v0_15_6_bolt_pb2",
    ),
    # 0.26 wire payloads are handled through the rpc_compat reader and the
    # 0.26 RpcSupport transport (so2/handlers026.py); its Bolt request/response
    # wrappers are parsed with proto_gen.v0_26_0.bolt_0_26_0_pb2.
    "0.26.0": (
        "proto_gen.v0_26_0.rpc_compat_0_26_0_pb2",
        "proto_gen.v0_15_6.v0_15_6_bolt_pb2",
    ),
}

ORDER = ["0.10.11", "0.11.0", "0.12.0", "0.15.6", "0.26.0"]


class Schema:
    def __init__(self, version, rpc_mod, bolt_mod):
        self.version = version
        self.rpc = rpc_mod
        self.bolt = bolt_mod
        self.codec = Codec(rpc_mod)
        self._apply_aliases()

    def _apply_aliases(self):
        b = self.bolt
        # 0.15.6 renamed InventoryItem to PlayerInventoryItem.
        if not hasattr(b, "InventoryItem") and hasattr(b, "PlayerInventoryItem"):
            setattr(b, "InventoryItem", b.PlayerInventoryItem)
        # 0.15.6 HandshakeMessage has the same single ticket field as Handshake.
        if not hasattr(b, "HandshakeMessage") and hasattr(b, "Handshake"):
            setattr(b, "HandshakeMessage", b.Handshake)
        if not hasattr(b, "Handshake") and hasattr(b, "HandshakeMessage"):
            setattr(b, "Handshake", b.HandshakeMessage)
        # 0.15.6 renamed TestAuthResponse field to ticket but class exists.
        if not hasattr(b, "AuthTest") and hasattr(b, "AuthGoogle"):
            pass


_cache: dict[str, Schema] = {}


def load_schema(version: str) -> Schema:
    if version in _cache:
        return _cache[version]
    mods = VERSION_MODULES.get(version)
    if mods is None:
        raise KeyError(f"unsupported protocol version: {version}")
    rpc_mod = importlib.import_module(mods[0])
    bolt_mod = importlib.import_module(mods[1])
    schema = Schema(version, rpc_mod, bolt_mod)
    _cache[version] = schema
    return schema
