"""Links de conexão e `state` do OAuth: tokens assinados (HMAC-SHA256) com validade.

Formato: "<payload b64url>.<assinatura b64url>"; payload = "tenant|nonce|exp".
O uso único é aplicado fora daqui, em db.consume_connect_nonce.
"""
import base64
import hashlib
import hmac
import re
import secrets
import time

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def derive_key(secret: str, purpose: str) -> bytes:
    return hmac.new(secret.encode(), purpose.encode(), hashlib.sha256).digest()


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    if not s.isascii() or not s.replace("-", "").replace("_", "").isalnum():
        raise ValueError
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _make(key: bytes, tenant_id: str, nonce: str, ttl_s: int) -> str:
    if not _ID.fullmatch(tenant_id) or not _ID.fullmatch(nonce):
        raise ValueError("tenant ou nonce inválido")
    payload = _b64e(f"{tenant_id}|{nonce}|{int(time.time()) + ttl_s}".encode())
    return f"{payload}.{_b64e(hmac.new(key, payload.encode(), hashlib.sha256).digest())}"


def _read(key: bytes, token: str) -> tuple[str, str] | None:
    try:
        payload, sig = token.split(".")
        good = _b64e(hmac.new(key, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig.encode(), good.encode()):
            return None
        tenant_id, nonce, exp = _b64d(payload).decode().split("|")
        if int(exp) < time.time() or not _ID.fullmatch(tenant_id) or not _ID.fullmatch(nonce):
            return None
        return tenant_id, nonce
    except (ValueError, AttributeError, TypeError):
        return None


def make_connect_token(key: bytes, tenant_id: str, ttl_s: int = 86400) -> str:
    return _make(key, tenant_id, secrets.token_urlsafe(16), ttl_s)


def read_connect_token(key: bytes, token: str) -> tuple[str, str] | None:
    return _read(key, token)


def make_oauth_state(key: bytes, tenant_id: str, nonce: str, ttl_s: int = 600) -> str:
    return _make(key, tenant_id, nonce, ttl_s)


def read_oauth_state(key: bytes, state: str) -> tuple[str, str] | None:
    return _read(key, state)
