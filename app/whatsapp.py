"""Canal WhatsApp, etapa M1: webhook assinado, dedupe por wamid e resposta fixa de teste.
O agente (Managed Agents) entra na etapa M2; ver docs/whatsapp-agent-design.md."""
import logging
from dataclasses import dataclass

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse

from .config import Settings
from .meta import MetaError, app_secret_proof
from .webhook import MAX_BODY, valid_signature

log = logging.getLogger("bot")

TEST_REPLY = "Recebi sua mensagem ✅ (modo de teste)"


@dataclass(frozen=True)
class Inbound:
    wamid: str
    wa_id: str  # telefone de quem escreveu; dado pessoal, nunca vai para log nem para o banco
    text: str


def parse_inbound(body: dict) -> list[Inbound]:
    """Mensagens de texto recebidas. Eventos de status (enviado, entregue, lido) e outros tipos são ignorados."""
    out = []
    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            for m in (change.get("value") or {}).get("messages") or []:
                if m.get("type") == "text" and m.get("id") and m.get("from"):
                    out.append(Inbound(m["id"], m["from"], (m.get("text") or {}).get("body", "")))
    return out


class WhatsAppClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self._s = settings
        self._http = client or httpx.Client(timeout=15)

    def send_text(self, wa_id: str, text: str) -> dict:
        s = self._s
        resp = self._http.post(
            f"{s.graph_base}/{s.whatsapp_phone_id}/messages",
            json={"messaging_product": "whatsapp", "to": wa_id, "type": "text", "text": {"body": text}},
            params={"appsecret_proof": app_secret_proof(s.whatsapp_token, s.app_secret)},
            headers={"Authorization": f"Bearer {s.whatsapp_token}"},
        )
        if resp.status_code >= 400:
            raise MetaError(f"{resp.status_code}: {resp.text[:300]}")
        return resp.json()


def handle_inbound(m: Inbound, st) -> None:
    tag = st.db.tag(m.wa_id)
    if not st.db.claim_wamid(m.wamid):
        log.info("whatsapp: mensagem repetida de %s, ignorada", tag)
        return
    if not st.can_send():
        log.warning("whatsapp: envio bloqueado (teto por hora ou freio ativo) para %s", tag)
        return
    reply = TEST_REPLY  # M1: resposta fixa; o texto do cliente não é repetido
    if st.agent is not None:  # M2: agente do Managed Agents
        from .agent.service import FALLBACK, respond
        try:
            reply = respond(st, m.wa_id, m.text)
        except Exception as exc:  # noqa: BLE001 - nunca deixa o cliente sem resposta nem vaza texto no log
            log.error("whatsapp: agente falhou para %s (%s)", tag, type(exc).__name__)
            reply = FALLBACK
    try:
        st.wa.send_text(m.wa_id, reply)
    except MetaError as exc:
        st.record(False)
        log.error("whatsapp: falha ao responder %s: %s", tag, exc)
        return
    st.record(True)
    log.info("whatsapp: resposta enviada para %s", tag)


def add_whatsapp_routes(app: FastAPI, st) -> None:
    @app.get("/whatsapp/webhook")
    def wa_verify(
        mode: str = Query("", alias="hub.mode"),
        token: str = Query("", alias="hub.verify_token"),
        challenge: str = Query("", alias="hub.challenge"),
    ):
        if mode == "subscribe" and token == st.settings.whatsapp_verify_token:
            return PlainTextResponse(challenge)
        raise HTTPException(status_code=403, detail="verify token inválido")

    @app.post("/whatsapp/webhook")
    async def wa_receive(request: Request, background: BackgroundTasks):
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            raise HTTPException(status_code=413, detail="corpo grande demais")
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise HTTPException(status_code=413, detail="corpo grande demais")
        if not valid_signature(raw, request.headers.get("X-Hub-Signature-256"), st.settings.app_secret):
            raise HTTPException(status_code=403, detail="assinatura inválida")
        if not st.settings.bot_enabled:  # mesmo interruptor de emergência do Instagram
            log.warning("BOT_ENABLED=false: evento do WhatsApp descartado")
            return Response(status_code=200)
        for m in parse_inbound(await request.json()):
            background.add_task(handle_inbound, m, st)
        return Response(status_code=200)  # responder rápido; a Meta reenvia se demorar
