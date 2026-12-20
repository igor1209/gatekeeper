"""Parser do evento e verificação da assinatura do webhook."""
import hashlib
import hmac
from dataclasses import dataclass

MAX_BODY = 256 * 1024  # webhooks da Meta são pequenos; recusa corpo maior antes de processar


@dataclass(frozen=True)
class Comment:
    comment_id: str
    media_id: str
    user_id: str
    username: str
    text: str
    is_reply: bool


@dataclass(frozen=True)
class Postback:
    user_id: str
    payload: str
    title: str


def parse_postbacks(payload: dict) -> list[Postback]:
    """Toques em botões (campo messaging_postbacks): entry[].messaging[].postback."""
    out: list[Postback] = []
    for entry in payload.get("entry", []):
        for m in entry.get("messaging", []):
            pb = m.get("postback")
            sender = (m.get("sender") or {}).get("id")
            if pb and sender and pb.get("payload"):
                out.append(Postback(str(sender), str(pb["payload"]), pb.get("title", "")))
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
            ))
    return out
