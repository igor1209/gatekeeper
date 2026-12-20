"""Conexão do Instagram do cliente: /connect/start e /connect/callback.

O cliente recebe um link do operador, entra com a conta na tela da Meta e volta; o servidor guarda o
token cifrado. Nunca aparece token, code ou state na tela, em log ou em mensagem de erro.
"""
import hashlib
import hmac
import html
import logging
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import meta
from .meta import MetaError

log = logging.getLogger("bot")

PROFESSIONAL = {"BUSINESS", "MEDIA_CREATOR"}  # NÃO VERIFICADO: grafia exata (a doc mostra "Business" e "Media_Creator")
_CSS = ("body{margin:0;background:#0a0a0a;color:#fff;font:16px/1.5 system-ui,sans-serif;display:grid;place-items:center;min-height:100vh}"
        "main{width:min(560px,92vw);padding:24px 0}h1{font-size:26px;margin:0 0 12px}"
        "a.b{display:inline-block;background:#fff;color:#000;font-weight:700;padding:12px 22px;border-radius:10px;text-decoration:none}"
        ".dim{color:#9a9a9a}")

COOKIE = "gk_connect"  # prende o fluxo ao navegador que abriu o link (contra login CSRF)


def _tag(bind: str) -> str:
    return hashlib.sha256(bind.encode()).hexdigest()[:16]


NEW_LINK = "Peça um novo link para quem enviou este."
PERSONAL = ("Esta conta do Instagram é pessoal. Para conectar, ela precisa ser profissional (comercial ou criador de conteúdo). "
            "No app do Instagram: Perfil > Menu > Configurações e atividade > Tipo de conta e ferramentas > "
            "Mudar para conta profissional. Depois, abra o link de novo.")


def _page(title: str, msg: str, status: int = 200) -> HTMLResponse:
    doc = (f"<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<meta name=robots content=noindex><title>Gatekeeper</title><style>{_CSS}</style>"
           f"<main><h1>{html.escape(title)}</h1><p>{html.escape(msg)}</p></main></html>")
    return HTMLResponse(doc, status, headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"})


def _fail(msg: str = "") -> HTMLResponse:
    return _page("Não deu certo", f"{msg} {NEW_LINK}".strip(), 400)


def add_connect_routes(app: FastAPI, st) -> None:
    s = st.settings
    if not s.connect_enabled:
        return
    from app import links, vault  # criados pelo agente de segurança

    link_key = links.derive_key(s.app_secret, "connect-link")
    state_key = links.derive_key(s.app_secret, "oauth-state")
    enc_key = vault.load_key(s.token_enc_key)

    def active(tenant_id: str) -> bool:
        t = st.db.get_tenant(tenant_id)
        return t is not None and t.status == "active"

    @app.get("/connect/start")
    def start(t: str = ""):
        read = links.read_connect_token(link_key, t)
        if read is None or not active(read[0]):
            return _fail("Este link não vale mais.")
        tenant_id, nonce = read
        bind = secrets.token_urlsafe(16)
        state = links.make_oauth_state(state_key, tenant_id, f"{nonce}-{_tag(bind)}")
        resp = RedirectResponse(meta.authorize_url(s, state), 302, headers={"Cache-Control": "no-store"})
        resp.set_cookie(COOKIE, bind, max_age=600, httponly=True, samesite="lax",
                        secure=s.public_base_url.startswith("https://"), path="/connect")
        return resp

    @app.get("/connect/callback")
    def callback(request: Request, code: str = "", state: str = "", error: str = ""):
        if error:  # o cliente tocou em cancelar na tela da Meta
            return _page("Conexão cancelada", "Nada foi conectado. Se foi sem querer, abra o link de novo.")
        read = links.read_oauth_state(state_key, state)
        if read is None or not code or not active(read[0]):
            return _fail("Este link não vale mais.")
        tenant_id, bound_nonce = read
        nonce, _, tag = bound_nonce.rpartition("-")
        bind = request.cookies.get(COOKIE, "")
        if not nonce or not bind or not hmac.compare_digest(_tag(bind), tag):  # outro navegador: não é quem abriu o link
            return _fail("Abra o link no mesmo navegador em que você começou.")
        try:
            short = meta.exchange_code(s, code)
            long = meta.long_lived(s, short.access_token)
            prof = meta.profile(s, long.access_token)
        except MetaError as exc:
            log.warning("conexão: falha ao falar com a Meta (%s)", type(exc).__name__)
            return _fail()
        if prof.account_type.upper() not in PROFESSIONAL:
            return _page("Conta pessoal", PERSONAL, 400)
        owner = st.db.get_account_by_ig(prof.user_id)
        if owner is not None and owner.tenant_id != tenant_id:  # sem dizer de quem é
            log.warning("conexão recusada: conta já usada por outro cliente")
            return _fail("Esta conta do Instagram já está conectada em outro lugar.")
        if not st.db.consume_connect_nonce(nonce, tenant_id):  # uso único; só queima o link quando tudo deu certo até aqui
            return _fail("Este link já foi usado.")
        try:
            meta.subscribe_webhooks(s, prof.user_id, long.access_token)
        except MetaError as exc:
            log.warning("conexão: assinatura do webhook falhou (%s)", type(exc).__name__)
            return _fail()
        try:
            blob = vault.encrypt(enc_key, long.access_token, vault.aad_for(tenant_id, prof.user_id))
        except vault.VaultError:
            log.error("conexão: falha ao cifrar o token")
            return _fail()
        exp = (datetime.now(UTC) + timedelta(seconds=long.expires_in)).replace(microsecond=0).isoformat()
        try:
            st.db.upsert_account(tenant_id, prof.user_id, prof.username, blob, exp, "ok")
        except sqlite3.IntegrityError:  # corrida: outro cliente conectou o mesmo ig_id agora
            log.warning("conexão recusada: conta já usada por outro cliente")
            return _fail("Esta conta do Instagram já está conectada em outro lugar.")
        registry = getattr(st, "registry", None)
        if registry is not None:
            registry.invalidate(tenant_id)
        log.info("conta conectada para o cliente %s", tenant_id)
        resp = _page("Conectado", f"A conta @{prof.username} foi conectada. Pode fechar esta página.")
        resp.delete_cookie(COOKIE, path="/connect")
        return resp
