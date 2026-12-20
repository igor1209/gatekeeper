"""Cofre dos tokens dos clientes: AES-256-GCM, nonce aleatório por cifragem.

Formato: "v1.<nonce b64url>.<cifrado b64url>" (sem padding). O aad prende o blob ao
cliente e à conta: copiar o blob para outro cliente falha na decifragem.
"""
import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = "v1"
KEY_LEN, NONCE_LEN = 32, 12


class VaultError(Exception):
    """Erro do cofre. A mensagem nunca traz chave, token nem blob."""


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    if not s.isascii() or not s.replace("-", "").replace("_", "").isalnum():
        raise ValueError("base64url inválido")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def load_key(b64: str) -> bytes:
    try:
        raw = base64.b64decode((b64 or "").strip(), validate=True)
    except (binascii.Error, ValueError):
        raise VaultError("chave inválida") from None
    if len(raw) != KEY_LEN:
        raise VaultError("chave inválida")
    return raw


def _aead(key: bytes) -> AESGCM:
    if not isinstance(key, bytes) or len(key) != KEY_LEN:
        raise VaultError("chave inválida")
    return AESGCM(key)


def aad_for(tenant_id: str, ig_id: str) -> str:
    return f"tenant:{tenant_id}:ig:{ig_id}"


def encrypt(key: bytes, plaintext: str, aad: str) -> str:
    nonce = os.urandom(NONCE_LEN)
    ct = _aead(key).encrypt(nonce, plaintext.encode(), aad.encode())
    return f"{VERSION}.{_b64e(nonce)}.{_b64e(ct)}"


def decrypt(key: bytes, blob: str, aad: str) -> str:
    aead = _aead(key)
    try:
        ver, n, c = blob.split(".")
        nonce, ct = _b64d(n), _b64d(c)
        if ver != VERSION or len(nonce) != NONCE_LEN:
            raise ValueError
        return aead.decrypt(nonce, ct, aad.encode()).decode()
    except (ValueError, AttributeError, InvalidTag):
        raise VaultError("não foi possível decifrar") from None
