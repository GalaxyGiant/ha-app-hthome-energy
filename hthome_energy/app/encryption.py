"""OpenSSL-compatible AES-256-CBC encryption helper for HT Home Energy."""

from __future__ import annotations

import base64
from hashlib import md5

from Crypto import Random
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad


def derive_key_and_iv(
    password_bytes: bytes, salt: bytes, key_length: int, iv_length: int
) -> tuple[bytes, bytes]:
    d = d_i = b""
    while len(d) < key_length + iv_length:
        d_i = md5(d_i + password_bytes + salt).digest()
        d += d_i
    return d[:key_length], d[key_length : key_length + iv_length]


def encrypt_hthome(payload: str, passphrase: str = "hTsEcret") -> str:
    salt = Random.get_random_bytes(8)
    key, iv = derive_key_and_iv(passphrase.encode("utf-8"), salt, 32, 16)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    encrypted_bytes = cipher.encrypt(pad(payload.encode("utf-8"), AES.block_size))
    openssl_format = b"Salted__" + salt + encrypted_bytes
    return base64.b64encode(openssl_format).decode("utf-8")
