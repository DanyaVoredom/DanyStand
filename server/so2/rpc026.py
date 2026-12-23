"""RpcSupport encryption helpers for Standoff 2 0.26.0 clients."""

import os

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding as asym_padding
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# Compile-time AES-128-CBC key/IV baked into FDCDEEDDHBCFHDC..cctor.
INITIAL_KEY = b"key_abcdefghijkl"
INITIAL_IV = b"iv_abcdefghijklm"

MAX_TRIES = 8

# Methods marked [AHHCEDCHHDBBBFD(name, True)]: params and return BinaryValue
# fields are AES-encrypted by the generic RPC proxy.
ENCRYPTED_METHODS = {
    ("AppleIdAuthRemoteService", "encryptedAuth2"),
    ("AppleIdAuthRemoteService", "linkAuth"),
    ("AppleIdAuthRemoteService", "encryptedAuth"),
    ("BoltIdAuthRemoteService", "encryptedAuth"),
    ("BoltIdAuthRemoteService", "linkAuth"),
    ("BoltIdAuthRemoteService", "encryptedAuth2"),
    ("FacebookAuthRemoteService", "encryptedAuth"),
    ("FacebookAuthRemoteService", "encryptedAuth2"),
    ("FacebookAuthRemoteService", "linkAuth"),
    ("GameCenterAuthRemoteService", "encryptedAuth2"),
    ("GameCenterAuthRemoteService", "linkAuth"),
    ("GameCenterAuthRemoteService", "encryptedAuth"),
    ("GameSettingsRemoteService", "getGameSettingsEncrypted2"),
    ("GdprRemoteService", "getRequestsEncrypted"),
    ("GdprRemoteService", "createRequestEncrypted"),
    ("GoogleAuthRemoteService", "encryptedAuth2"),
    ("GoogleAuthRemoteService", "linkAuth"),
    ("GoogleAuthRemoteService", "encryptedAuth"),
    ("HandshakeRemoteService", "encryptedHandshake"),
    ("HuaweiAuthRemoteService", "linkAuth"),
    ("HuaweiAuthRemoteService", "encryptedAuth"),
    ("HuaweiAuthRemoteService", "encryptedAuth2"),
    ("InventoryRemoteService", "getPlayerInventoryEncrypted"),
    ("InventoryRemoteService", "setInventoryItemsPropertiesEncrypted"),
    ("InventoryRemoteService", "getInventoryItemDefinitionsEncrypted"),
    ("InventoryRemoteService", "getInventoryItemPropertyDefinitionsEncrypted"),
    ("InventoryRemoteService", "getOtherPlayerItemsEncrypted"),
    ("InventoryRemoteService", "sellInventoryItemEncrypted"),
    ("InventoryRemoteService", "tradeInventoryItemsEncrypted"),
    ("InventoryRemoteService", "removeInventoryItemPropertyEncrypted"),
    ("InventoryRemoteService", "consumeInventoryItemEncrypted"),
    ("InventoryRemoteService", "unmountInventoryItemEncrypted"),
    ("InventoryRemoteService", "getRecipeState"),
    ("InventoryRemoteService", "activateCouponEncrypted"),
    ("InventoryRemoteService", "getRecipeStatusEncrypted"),
    ("InventoryRemoteService", "transferInventoryItemsEncrypted"),
    ("InventoryRemoteService", "setInventoryItemFlagsEncrypted"),
    ("InventoryRemoteService", "executeRecipeEncrypted2"),
    ("InventoryRemoteService", "buyInventoryItemEncrypted"),
    ("InventoryRemoteService", "mountInventoryItemEncrypted"),
    ("TestAuthRemoteService", "encryptedAuth"),
    ("TestAuthRemoteService", "encryptedAuth2"),
    ("VkAuthRemoteService", "encryptedAuth2"),
    ("VkAuthRemoteService", "encryptedAuth"),
    ("VkAuthRemoteService", "linkAuth"),
    ("HelloRemoteService", "hello"),
}


def aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    p = sym_padding.PKCS7(128).padder()
    padded = p.update(data) + p.finalize()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return enc.update(padded) + enc.finalize()


def aes_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data or len(data) % 16:
        raise ValueError("bad AES ciphertext length")
    dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    plain = dec.update(data) + dec.finalize()
    u = sym_padding.PKCS7(128).unpadder()
    return u.update(plain) + u.finalize()


def rsa_encrypt_pkcs1(modulus: bytes, exponent: bytes, data: bytes) -> bytes:
    n = int.from_bytes(modulus, "big")
    e = int.from_bytes(exponent, "big")
    pub = rsa.RSAPublicNumbers(e, n).public_key()
    return pub.encrypt(data, asym_padding.PKCS1v15())


def make_session_cipher():
    return os.urandom(16), None
