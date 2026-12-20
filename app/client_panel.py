"""Painel do cliente (/painel): cada cliente vê e altera só o que é dele.

Entrada: link de acesso de uso único gerado pelo operador (vale 24 h). Ao abrir, a pessoa toca em "Entrar" (POST),
para que prévia de link do WhatsApp ou do e-mail não gaste o link. Depois vem uma sessão em cookie assinado.
O cliente da sessão vem SEMPRE do cookie, nunca de campo de formulário ou da URL.
shortcut: sem e-mail transacional ainda, então quem envia o link é o operador; o pedido por e-mail entra depois.
"""
import hmac
import html
import logging
import time
from urllib.parse import parse_qs, quote

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response

from . import admin_ui as ui
from . import campaign_form as cf
from . import links
from .admin import _same_origin, _session_user, _sign
from .db import DEFAULT_TENANT
from .webhook import read_capped

log = logging.getLogger("bot")

COOKIE, TTL, LINK_TTL = "gk_client", 14 * 86400, 86400
MAX_FORM = 4096
NO_ACCESS = ("<h1>Acesso restrito</h1><p>Esta área é só para clientes. Peça um link de acesso a quem te enviou o Gatekeeper.</p>")


def make_access_link(secret: str, tenant_id: str) -> str:
    return links.make_connect_token(links.derive_key(secret, "client-login"), tenant_id, LINK_TTL)


def add_client_routes(app: FastAPI, st) -> None:
    s = st.settings
    skey = links.derive_key(s.app_secret, "client-session")
    lkey = links.derive_key(s.app_secret, "client-login")
    secure = s.app_env != "dev"

    def current(request: Request):
        tid = _session_user(skey, request.cookies.get(COOKIE))
        return st.db.get_tenant(tid) if tid and tid != DEFAULT_TENANT else None

    def gate(request: Request):
        t = current(request)
        if t is None:
            return None, ui.simple(NO_ACCESS, 401)
        if request.method == "POST" and not _same_origin(request):
            return None, ui.simple("<h1>Origem inválida</h1>", 403)
        return t, None

    async def form_of(request: Request, cap: int = MAX_FORM) -> dict | None:
        raw = await read_capped(request, cap)
        if raw is None:
            return None
        return {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()}

    def view(t, body: str, active: str, status: int = 200):
        acc = st.db.get_account(t.id)
        paused = "<p class=err>Sua conta está pausada. Fale com o suporte para reativar.</p>" if t.status == "paused" else ""
        nav = [("home", "/painel", "Resumo", ""), ("camp", "/painel/campanhas", "Campanhas", len(st.db.campaigns(t.id))),
               ("acc", "/painel/conta", "Conta", "")]
        states = [("Instagram conectado" if acc and acc.status == "ok" else "Instagram desconectado", bool(acc and acc.status == "ok"))]
        return ui.page(paused + body, nav=nav, active=active, states=states, home="/painel", logout="/painel/sair", status=status, title="Gatekeeper")

    def registry_refresh(tid: str) -> None:
        reg = getattr(st, "registry", None)
        if reg is not None:
            reg.invalidate(tid)

    # ---- entrada
    @app.get("/painel/entrar")
    def enter_page(t: str = ""):
        info = links.read_connect_token(lkey, t) if t else None
        if info is None:
            return ui.simple("<h1>Link inválido ou vencido</h1><p>Peça um novo link a quem te enviou o Gatekeeper.</p>", 400)
        return ui.simple(f"<h1>Seu painel Gatekeeper</h1><p class=note>Toque para entrar. O link só funciona uma vez.</p>"
                         f"<form method=post action=/painel/entrar><input type=hidden name=t value='{html.escape(t)}'>"
                         "<button class=solid>Entrar no painel</button></form>")

    @app.post("/painel/entrar")
    async def enter(request: Request):
        if not _same_origin(request):
            return ui.simple("<h1>Origem inválida</h1>", 403)
        form = await form_of(request)
        info = links.read_connect_token(lkey, (form or {}).get("t", ""))
        if info is None:
            return ui.simple("<h1>Link inválido ou vencido</h1><p>Peça um novo link a quem te enviou o Gatekeeper.</p>", 400)
        tid, nonce = info
        tenant = st.db.get_tenant(tid) if tid != DEFAULT_TENANT else None
        if tenant is None or not st.db.consume_connect_nonce(nonce, tid):
            return ui.simple("<h1>Este link já foi usado</h1><p>Peça um novo link a quem te enviou o Gatekeeper.</p>", 400)
        log.info("cliente %s entrou no painel", tid)
        resp = RedirectResponse("/painel", 303)
        resp.set_cookie(COOKIE, _sign(skey, tid, int(time.time()) + TTL), max_age=TTL, httponly=True,
                        samesite="strict", secure=secure, path="/painel")
        return resp

    @app.post("/painel/sair")
    def leave(request: Request):
        if not _same_origin(request):
            return ui.simple("<h1>Origem inválida</h1>", 403)
        resp = RedirectResponse("/painel", 303)
        resp.delete_cookie(COOKIE, path="/painel")
        return resp

    # ---- resumo
    @app.get("/painel")
    def home(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        rows = st.db.stats(t.id)
        tot = [sum(r[i] or 0 for r in rows) for i in (1, 2, 3, 4)]
        band = "".join(f"<div><span>{n}</span><b>{v}</b></div>"
                       for n, v in zip(("Comentários", "DMs enviadas", "Entregues", "Erros"), tot, strict=True))
        acc, camps = st.db.get_account(t.id), st.db.campaigns(t.id)
        if acc and acc.status == "ok":
            conn = (f"<section class=card><h2>Instagram</h2><p class=lead>Conectado como <b>@{html.escape(acc.username or '')}</b>.</p>"
                    "<a class='btn solid' href=/painel/campanhas/nova>Nova campanha</a></section>")
        else:
            can = getattr(s, "connect_enabled", False)
            btn = ("<form method=post action=/painel/conectar><button class=solid>Conectar Instagram</button></form>" if can
                   else "<p class=note>A conexão ainda não está liberada. Fale com o suporte.</p>")
            why = "Precisa reconectar." if acc else "Conecte a conta para o bot responder comentários e mandar DMs."
            conn = f"<section class=card><h2>Instagram</h2><p class=lead>{why}</p>{btn}</section>"
        mx = max([r[1] or 0 for r in rows] + [1])
        funnel = "".join(ui.funnel_row(camps[m].name if m in camps else "Post removido", m, c or 0, d or 0, g or 0, mx)
                         for m, c, d, g, _x in rows)
        activity = ("<section class=card><h2>Atividade por campanha</h2><p class=lead>Só contagens, sem dados de quem comentou.</p>"
                    "<div class=legend><span>Comentários</span><span>DMs enviadas</span><span>Entregues</span></div>"
                    f"<div class=funnel>{funnel or '<p class=empty>Ainda sem atividade.</p>'}</div></section>")
        head = f"<div class=head><div><h1>Olá, {html.escape(t.name)}</h1><p>Resumo da sua automação de DM.</p></div></div>"
        return view(t, f"{head}<div class=band>{band}</div>{conn}{activity}", "home")

    @app.post("/painel/conectar")
    def connect(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        if not (getattr(s, "connect_enabled", False) and s.public_base_url):
            return view(t, "<section class=card><h2>Conexão indisponível</h2><p>A conexão ainda não está liberada. Fale com o suporte.</p></section>", "home", 409)
        token = links.make_connect_token(links.derive_key(s.app_secret, "connect-link"), t.id)
        return RedirectResponse(f"/connect/start?t={quote(token, safe='')}", 303)

    # ---- campanhas
    URLS = {"list": "/painel/campanhas", "new": "/painel/campanhas/nova", "save": "/painel/campanhas/salvar",
            "delete": "/painel/campanhas/apagar", "pause": "/painel/campanhas/pausar", "export": "/painel/exportar.csv"}

    def list_view(t, q: str = "", estado: str = "", msg: str = "", status: int = 200):
        head = ("<div class=head><div><h1>Campanhas</h1><p>Cada campanha liga uma palavra-chave a um post.</p></div></div>")
        return view(t, head + cf.list_page(st, t, urls=URLS, q=q[:80], estado=estado, msg=msg), "camp", status)

    def form_view(t, msg: str = "", values: dict | None = None, edit: bool = False, status: int = 200):
        title = "Editar campanha" if edit else "Nova campanha"
        head = (f"<div><p class=crumb><a href=/painel/campanhas>Campanhas</a> / {title}</p>"
                f"<div class=head><div><h1>{title}</h1></div></div></div>")
        return view(t, head + cf.form_page(st, t, urls=URLS, msg=msg, values=values, edit=edit), "camp", status)

    @app.get("/painel/campanhas")
    def camps(request: Request, q: str = "", estado: str = ""):
        t, deny = gate(request)
        return deny if deny is not None else list_view(t, q, estado)

    @app.get("/painel/campanhas/nova")
    def camp_new(request: Request, editar: str = "", duplicar: str = ""):
        t, deny = gate(request)
        if deny is not None:
            return deny
        src = editar or duplicar
        cfg = st.db.campaigns(t.id).get(src) if cf.MEDIA.fullmatch(src) else None  # só campanhas deste cliente
        if not src or cfg is None:
            return form_view(t)
        values = cf.form_values(cfg)
        if duplicar:
            values["media_id"], values["name"] = "", (values["name"] + " (cópia)").strip()
        return form_view(t, values=values, edit=bool(editar))

    @app.post("/painel/campanhas/salvar")
    async def camp_save(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        form = await form_of(request, cf.MAX_CAMPAIGN_FORM)
        if form is None:
            return ui.simple("<h1>Pedido grande demais</h1>", 413)
        try:
            cf.save_from_form(st, t.id, form)  # t.id vem da sessão; tenant_id do formulário é ignorado
        except ValueError as exc:
            keep = dict(form, gate=form.get("gate") == "on")
            return form_view(t, str(exc), keep, edit=bool(form.get("edit")), status=400)
        registry_refresh(t.id)
        log.info("cliente %s salvou campanha", t.id)
        return RedirectResponse("/painel/campanhas", 303)

    @app.post("/painel/campanhas/pausar")
    async def camp_pause(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        form = await form_of(request) or {}
        if not cf.MEDIA.fullmatch(form.get("media_id", "")) or not st.db.set_campaign_paused(t.id, form["media_id"], form.get("paused") == "1"):
            return list_view(t, msg="Campanha não encontrada.", status=404)
        registry_refresh(t.id)
        return RedirectResponse("/painel/campanhas", 303)

    @app.post("/painel/campanhas/apagar")
    async def camp_delete(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        form = await form_of(request) or {}
        if not cf.MEDIA.fullmatch(form.get("media_id", "")):
            return list_view(t, msg="Pedido inválido.", status=400)
        st.db.delete_campaign(t.id, form["media_id"])
        registry_refresh(t.id)
        log.info("cliente %s apagou campanha", t.id)
        return RedirectResponse("/painel/campanhas", 303)

    @app.get("/painel/exportar.csv")
    def export(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        return Response(cf.export_csv(st, t.id), media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": "attachment; filename=campanhas.csv", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    # ---- conta
    @app.get("/painel/conta")
    def account(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        acc = st.db.get_account(t.id)
        who = f"@{html.escape(acc.username)}" if acc and acc.username else "nenhuma conta"
        stt = {"ok": "Conectado", "reconnect": "Precisa reconectar"}.get(acc.status, acc.status) if acc else "Não conectado"
        chip = "on" if acc and acc.status == "ok" else "bad"
        reconnect = ("<form method=post action=/painel/conectar><button>Reconectar Instagram</button></form>"
                     if getattr(s, "connect_enabled", False) else "")
        body = (f"<div class=head><div><h1>Conta</h1><p>Estado da conexão e dos seus dados.</p></div></div>"
                f"<section class=card><h2>Instagram</h2><div class=chips><span class='chip {chip}'>{stt}</span>"
                f"<span class='chip soft'>{who}</span></div><div class=actions style=margin-top:1rem>{reconnect}</div></section>"
                "<section class=card><h2>Apagar meus dados</h2><p class=lead>Apaga sua conta, campanhas e contagens do Gatekeeper. "
                "Não dá para desfazer.</p><form class=form method=post action=/painel/conta/apagar style=max-width:30rem>"
                f"<label>Para confirmar, digite o nome da conta: <b>{html.escape(t.name)}</b><input name=confirm autocomplete=off required></label>"
                "<div><button class=danger>Apagar tudo</button></div></form></section>")
        return view(t, body, "acc")

    @app.post("/painel/conta/apagar")
    async def account_delete(request: Request):
        t, deny = gate(request)
        if deny is not None:
            return deny
        form = await form_of(request) or {}
        if not hmac.compare_digest(form.get("confirm", "").encode(), t.name.encode()):
            return view(t, "<section class=card><h2>Nada foi apagado</h2><p class=err>O nome digitado não confere.</p>"
                           "<a class=btn href=/painel/conta>Voltar</a></section>", "acc", 400)
        st.db.delete_tenant_data(t.id)
        registry_refresh(t.id)
        log.info("cliente %s apagou os próprios dados", t.id)
        resp = ui.simple("<h1>Dados apagados</h1><p>Sua conta e seus dados foram removidos do Gatekeeper.</p>")
        resp.delete_cookie(COOKIE, path="/painel")
        return resp
