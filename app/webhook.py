"""Parser do evento e verificação da assinatura do webhook."""
import hashlib
import hmac
import json
from dataclasses import dataclass

from fastapi import HTTPException, Request

MAX_BODY = 256 * 1024  # webhooks da Meta são pequenos; recusa corpo maior antes de processar


@dataclass(frozen=True)
class Comment:
    comment_id: str
    media_id: str
    user_id: str
    username: str
    text: str
    is_reply: bool
    ig_id: str = ""  # entry[].id: conta do Instagram dona do evento (roteia o cliente)


@dataclass(frozen=True)
class Postback:
    user_id: str
    payload: str
    title: str
    ig_id: str = ""


def parse_postbacks(payload: dict) -> list[Postback]:
    """Toques em botões (campo messaging_postbacks): entry[].messaging[].postback."""
    out: list[Postback] = []
    for entry in payload.get("entry", []):
        ig_id = str(entry.get("id") or "")
        for m in entry.get("messaging", []):
            pb = m.get("postback")
            sender = (m.get("sender") or {}).get("id")
            if pb and sender and pb.get("payload"):
                out.append(Postback(str(sender), str(pb["payload"]), pb.get("title", ""), ig_id))
    return out


def valid_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def parse_comments(payload: dict) -> list[Comment]:
    """Tolerante a dois formatos que a documentação mostra (com e sem 'changes')."""
    out: list[Comment] = []
    for entry in payload.get("entry", []):
        ig_id = str(entry.get("id") or "")
        values = [c.get("value", {}) for c in entry.get("changes", []) if c.get("field") == "comments"]
        if not entry.get("changes") and entry.get("value"):
            values.append(entry["value"])
        for v in values:
            cid = v.get("comment_id") or v.get("id")
            sender = v.get("from") or {}
            media = v.get("media") or {}
            if not (cid and sender.get("id") and media.get("id")):
                continue
            out.append(Comment(
                comment_id=str(cid),
                media_id=str(media["id"]),
                user_id=str(sender["id"]),
                username=sender.get("username", ""),
                text=v.get("text", "") or "",
                is_reply=bool(v.get("parent_id")),
                ig_id=ig_id,
            ))
    return out


async def read_capped(request: Request, cap: int) -> bytes | None:
    """Corpo com teto, inclusive chunked (sem Content-Length): None se passar do limite ou se o cabeçalho for inválido."""
    try:
        if int(request.headers.get("content-length") or 0) > cap:
            return None
    except ValueError:
        return None
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > cap:
            return None
    return bytes(buf)


async def read_signed_json(request: Request, app_secret: str) -> dict:
    """Lê o corpo do webhook: limite de tamanho, assinatura e JSON objeto. Falha vira 4xx, nunca 500."""
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        raise HTTPException(status_code=400, detail="content-length inválido") from None
    if declared > MAX_BODY:
        raise HTTPException(status_code=413, detail="corpo grande demais")
    raw = await read_capped(request, MAX_BODY)
    if raw is None:
        raise HTTPException(status_code=413, detail="corpo grande demais")
    if not valid_signature(raw, request.headers.get("X-Hub-Signature-256"), app_secret):
        raise HTTPException(status_code=403, detail="assinatura inválida")
    try:
        body = json.loads(raw)
    except ValueError:  # inclui UnicodeDecodeError
        body = None
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON inválido")
    return body
