"""Login do operador e painel mínimo (/admin).

Sem ADMIN_USER + ADMIN_PASSWORD_HASH (e fora do modo dev) as rotas nem existem: /admin dá 404.
Com APP_ENV=dev e sem essas variáveis vale admin/admin, mas só para conexão local (loopback).
shortcut: um único operador, sessão em cookie assinado e limite de tentativas em memória;
vira tabela de usuários quando entrar o painel por cliente (docs/multitenant-panel-design.md).
"""
import base64
import hashlib
import hmac
import html
import logging
import re
import secrets
import time
from collections import defaultdict, deque
from urllib.parse import parse_qs, quote, urlparse

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import admin_ui as ui
from . import campaign_form as cf
from .db import DEFAULT_TENANT
from .webhook import read_capped

log = logging.getLogger("bot")

N, R, P = 2**14, 8, 1
WEAK = ("admin", "password", "senha", "123456", "12345678", "qwerty")
COOKIE, TTL = "gk_admin", 8 * 3600
LOOPBACK = {"127.0.0.1", "::1"}
MAX_FORM = 4096
TID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MEDIA = cf.MEDIA


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(dk)}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        want = base64.b64decode(dk)
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=len(want))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, want)


def _credentials(s) -> tuple[str, str, bool] | None:
    if s.admin_user and s.admin_password_hash:
        return s.admin_user, s.admin_password_hash, False
    if s.app_env == "dev":
        return "admin", hash_password("admin"), True
    return None


def _sign(key: bytes, user: str, exp: int) -> str:
    msg = f"{user}|{exp}"
    return f"{msg}|{hmac.new(key, msg.encode(), 'sha256').hexdigest()}"


def _session_user(key: bytes, token: str | None) -> str | None:
    try:
        user, exp, sig = (token or "").rsplit("|", 2)
        good = hmac.new(key, f"{user}|{exp}".encode(), "sha256").hexdigest()
        if hmac.compare_digest(sig, good) and int(exp) >= time.time():
            return user
    except ValueError:
        pass
    return None


def _same_origin(request: Request) -> bool:
    if request.headers.get("sec-fetch-site") == "same-origin":  # cabeçalho que o navegador define e o site não altera
        return True
    origin = request.headers.get("origin")
    return bool(origin) and urlparse(origin).netloc == request.headers.get("host")


CONN = {"ok": ("ok", "Conectado"), "reconnect": ("bad", "Precisa reconectar")}
MAX_NAME = cf.MAX_NAME


def _page(body: str, status: int = 200) -> HTMLResponse:
    return ui.simple(body, status)


def _login_page(msg: str = "", status: int = 200) -> HTMLResponse:
    return ui.login(msg, status)


def add_admin_routes(app: FastAPI, st) -> None:
    s = st.settings
    creds = _credentials(s)
    if creds is None:
        return
    user, pw_hash, is_default = creds
    if s.app_env != "dev" and any(verify_password(w, pw_hash) for w in WEAK):
        raise RuntimeError("ADMIN_PASSWORD_HASH é de uma senha fraca; gere outro com: python -m scripts.hash_password")
    key = hmac.new(s.app_secret.encode(), b"admin-session", "sha256").digest()
    dummy = hash_password(secrets.token_urlsafe(8))  # mesmo custo quando o usuário não existe
    fails: dict[str, deque] = defaultdict(deque)

    def logged(request: Request) -> bool:
        return _session_user(key, request.cookies.get(COOKIE)) == user

    @app.get("/admin/login")
    def login_page(request: Request):
        return RedirectResponse("/admin", 303) if logged(request) else _login_page()

    @app.post("/admin/login")
    async def login(request: Request):
        if not _same_origin(request):
            return _page("<h1>Origem inválida</h1>", 403)
        host = request.client.host if request.client else ""
        if is_default and host not in LOOPBACK:
            return _login_page("O login de desenvolvimento só vale em conexão local.", 403)
        raw = await read_capped(request, MAX_FORM)
        if raw is None:
            return _page("<h1>Pedido grande demais</h1>", 413)
        ip = request.headers.get("fly-client-ip") or host  # o proxy do Fly define este cabeçalho
        if len(fails) > 1000:
            fails.clear()
        q, now = fails[ip], time.monotonic()
        while q and now - q[0] > 600:
            q.popleft()
        if len(q) >= 5:
            return _login_page("Muitas tentativas. Espere 10 minutos.", 429)
        form = parse_qs(raw.decode("utf-8", "replace"))
        u, p = form.get("username", [""])[0], form.get("password", [""])[0]
        ok_user = hmac.compare_digest(u.encode(), user.encode())
        if not (verify_password(p, pw_hash if ok_user else dummy) and ok_user):
            q.append(now)
            log.warning("login de operador recusado (%s)", st.db.tag(ip))
            return _login_page("Usuário ou senha incorretos.", 401)
        q.clear()
        resp = RedirectResponse("/admin", 303)
        resp.set_cookie(COOKIE, _sign(key, user, int(time.time()) + TTL), max_age=TTL, httponly=True,
                        samesite="strict", secure=s.app_env != "dev", path="/admin")
        return resp

    @app.post("/admin/logout")
    def logout(request: Request):
        if not _same_origin(request):
            return _page("<h1>Origem inválida</h1>", 403)
        resp = RedirectResponse("/admin/login", 303)
        resp.delete_cookie(COOKIE, path="/admin")
        return resp

    def gate(request: Request):
        """Sessão e origem exigidas em toda ação. Devolve a resposta de recusa, ou None se pode seguir."""
        if not logged(request):
            return RedirectResponse("/admin/login", 303)
        if not _same_origin(request):
            return _page("<h1>Origem inválida</h1>", 403)
        return None

    async def form_of(request: Request, cap: int = MAX_FORM) -> dict | None:
        raw = await read_capped(request, cap)
        if raw is None:
            return None
        return {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()}

    def tenant_of(form: dict):
        """Cliente vindo do formulário, conferido no banco; nunca o "own"."""
        tid = form.get("tenant_id", "")
        t = st.db.get_tenant(tid) if tid and tid != DEFAULT_TENANT else None
        return t

    def refresh_cache(tid: str) -> None:
        reg = getattr(st, "registry", None)  # o registro guarda o cliente em memória: pausa e exclusão precisam valer já
        if reg is not None:
            reg.invalidate(tid)

    def tenant_card(t) -> str:
        acc = st.db.get_account(t.id)
        cls, label = CONN.get(acc.status, ("soft", acc.status)) if acc else ("soft", "Sem conta conectada")
        who = f"<span class='chip soft'>@{html.escape(acc.username)}</span>" if acc and acc.username else ""
        rows = st.db.stats(t.id)
        n = [sum(r[i] or 0 for r in rows) for i in (1, 2, 3, 4)]
        paused = t.status == "paused"
        tid = html.escape(t.id)
        flip = "resume" if paused else "pause"
        state = " <span class='chip bad'>pausado</span>" if paused else ""
        conn = {"ok": "chip on", "bad": "chip bad", "soft": "chip soft"}[cls]
        return (
            f"<div class='cl{' paused' if paused else ''}'><div class=cl__top><div><h3>{html.escape(t.name)}</h3><small>{tid}</small></div>"
            f"<div class=chips><span class='{conn}'>{label}</span>{who}{state}</div></div>"
            f"<div class=nums><span>{n[0]} comentários</span><span>{n[1]} DMs</span><span>{n[2]} entregues</span><span>{n[3]} erros</span></div>"
            f"<div class=actions><a class='btn solid' href=/admin/clientes/{tid}>Campanhas ({len(st.db.campaigns(t.id))})</a>"
            f"<form method=post action=/admin/tenants/link><input type=hidden name=tenant_id value={tid}><button>Gerar link de conexão</button></form>"
            f"<form method=post action=/admin/tenants/access><input type=hidden name=tenant_id value={tid}><button>Link de acesso ao painel</button></form>"
            f"<form method=post action=/admin/tenants/{flip}><input type=hidden name=tenant_id value={tid}>"
            f"<button>{'Reativar' if paused else 'Pausar'}</button></form>"
            f"<details class=del><summary>Apagar dados</summary><form method=post action=/admin/tenants/delete>"
            f"<input type=hidden name=tenant_id value={tid}>"
            f"<label>Para confirmar, digite o nome do cliente: <b>{html.escape(t.name)}</b>"
            f"<input name=confirm autocomplete=off required></label><button class=danger>Apagar tudo deste cliente</button></form></details></div></div>")

    def view(body: str, active: str = "home", status: int = 200):
        n = len([t for t in st.db.list_tenants() if t.id != DEFAULT_TENANT]) if hasattr(st.db, "list_tenants") else 0
        return ui.shell(body, active=active, n_clients=n, bot_on=s.bot_enabled, wa_on=s.whatsapp_enabled, status=status)

    @app.post("/admin/tenants")
    async def tenant_create(request: Request):
        if (r := gate(request)) is not None:
            return r
        form = await form_of(request)
        name = " ".join((form or {}).get("name", "").split())
        if form is None or not name or len(name) > MAX_NAME or not name.isprintable():
            return _page(f"<h1>Nome inválido</h1><p class=err>Use de 1 a {MAX_NAME} caracteres.</p><p><a href=/admin>Voltar</a></p>", 400)
        tid = st.db.create_tenant(name)
        log.info("operador criou cliente %s", tid)
        return RedirectResponse("/admin", 303)

    @app.post("/admin/tenants/link")
    async def tenant_link(request: Request):
        if (r := gate(request)) is not None:
            return r
        t = tenant_of(await form_of(request) or {})
        if t is None:
            return _page("<h1>Cliente não encontrado</h1><p><a href=/admin>Voltar</a></p>", 404)
        base = (s.public_base_url or "").rstrip("/")
        if not (getattr(s, "connect_enabled", False) and base):
            return _page("<h1>Conexão ainda desligada</h1><p>Para gerar links, configure no servidor as variáveis "
                         "<b>PUBLIC_BASE_URL</b>, <b>IG_APP_ID</b> e <b>TOKEN_ENC_KEY</b> e reinicie.</p><p><a href=/admin>Voltar</a></p>", 409)
        from . import links  # só aqui: o link nunca vai para log
        token = links.make_connect_token(links.derive_key(s.app_secret, "connect-link"), t.id)
        url = f"{base}/connect/start?t={quote(token, safe='')}"
        return _page(f"<h1>Link de {html.escape(t.name)}</h1><p>Envie ao cliente. Vale por 24 horas e só funciona uma vez.</p>"
                     f"<code>{html.escape(url)}</code><p><a href=/admin>Voltar</a></p>")

    @app.post("/admin/tenants/access")
    async def tenant_access(request: Request):
        if (r := gate(request)) is not None:
            return r
        t = tenant_of(await form_of(request) or {})
        if t is None:
            return _page("<h1>Cliente não encontrado</h1><p><a href=/admin>Voltar</a></p>", 404)
        base = (s.public_base_url or "").rstrip("/")
        if not base and s.app_env == "dev":
            base = str(request.base_url).rstrip("/")  # só no teste local; em produção exige PUBLIC_BASE_URL
        if not base:
            return _page("<h1>Endereço público não configurado</h1><p>Defina <b>PUBLIC_BASE_URL</b> no servidor e reinicie.</p>"
                         "<p><a href=/admin>Voltar</a></p>", 409)
        from .client_panel import make_access_link  # só aqui: o link nunca vai para log
        url = f"{base}/painel/entrar?t={quote(make_access_link(s.app_secret, t.id), safe='')}"
        return _page(f"<h1>Acesso de {html.escape(t.name)}</h1><p>Envie ao cliente. Vale por 24 horas e só funciona uma vez. "
                     f"Depois de entrar, a sessão dura 14 dias.</p><code>{html.escape(url)}</code><p><a href=/admin>Voltar</a></p>")

    @app.post("/admin/tenants/pause")
    async def tenant_pause(request: Request):
        return await set_status(request, "paused")

    @app.post("/admin/tenants/resume")
    async def tenant_resume(request: Request):
        return await set_status(request, "active")

    async def set_status(request: Request, status: str):
        if (r := gate(request)) is not None:
            return r
        t = tenant_of(await form_of(request) or {})
        if t is None:
            return _page("<h1>Cliente não encontrado</h1><p><a href=/admin>Voltar</a></p>", 404)
        st.db.set_tenant_status(t.id, status)
        refresh_cache(t.id)
        log.info("operador mudou cliente %s para %s", t.id, status)
        return RedirectResponse("/admin", 303)

    @app.post("/admin/tenants/delete")
    async def tenant_delete(request: Request):
        if (r := gate(request)) is not None:
            return r
        form = await form_of(request) or {}
        t = tenant_of(form)
        if t is None:
            return _page("<h1>Cliente não encontrado</h1><p><a href=/admin>Voltar</a></p>", 404)
        if not hmac.compare_digest(form.get("confirm", "").encode(), t.name.encode()):
            return _page("<h1>Nada foi apagado</h1><p class=err>O nome digitado não confere com o do cliente.</p><p><a href=/admin>Voltar</a></p>", 400)
        st.db.delete_tenant_data(t.id)
        refresh_cache(t.id)
        log.info("operador apagou os dados do cliente %s", t.id)
        return RedirectResponse("/admin", 303)


    def campaign_page(t, msg: str = "", status: int = 200):
        acc = st.db.get_account(t.id)
        conn = (f"<span class='chip on'>@{html.escape(acc.username)}</span>" if acc and acc.status == "ok" and acc.username
                else "<span class='chip bad'>Instagram não conectado</span>")
        hidden = f"<input type=hidden name=tenant_id value={html.escape(t.id)}>"
        head = (f"<div><p class=crumb><a href=/admin#clientes>Clientes</a> / {html.escape(t.name)}</p><div class=head><div>"
                f"<h1>Campanhas de {html.escape(t.name)}</h1><p>Cada campanha liga uma palavra-chave a um post e define o que a pessoa recebe.</p></div>"
                f"<div class=chips>{conn}</div></div></div>")
        return view(head + cf.block(st, t, msg=msg, save_url="/admin/campaigns/save", delete_url="/admin/campaigns/delete",
                                    back_url="/admin#clientes", hidden=hidden), "clients", status)

    def tenant_by_path(tid: str):
        return st.db.get_tenant(tid) if TID.fullmatch(tid) and tid != DEFAULT_TENANT else None

    @app.get("/admin/clientes/{tid}")
    def campaigns_page(tid: str, request: Request):
        if not logged(request):
            return RedirectResponse("/admin/login", 303)
        t = tenant_by_path(tid)
        if t is None:
            return _page("<h1>Cliente não encontrado</h1><p><a href=/admin>Voltar</a></p>", 404)
        return campaign_page(t)

    @app.post("/admin/campaigns/save")
    async def campaign_save(request: Request):
        if (r := gate(request)) is not None:
            return r
        form = await form_of(request, cf.MAX_CAMPAIGN_FORM)
        t = tenant_of(form or {})
        if form is None or t is None:
            return _page("<h1>Pedido inválido</h1><p><a href=/admin>Voltar</a></p>", 400)
        try:
            cf.save_from_form(st, t.id, form)
        except ValueError as exc:
            return campaign_page(t, str(exc), 400)
        refresh_cache(t.id)
        log.info("operador salvou campanha do cliente %s", t.id)
        return RedirectResponse(f"/admin/clientes/{t.id}", 303)

    @app.post("/admin/campaigns/delete")
    async def campaign_delete(request: Request):
        if (r := gate(request)) is not None:
            return r
        form = await form_of(request) or {}
        t = tenant_of(form)
        if t is None or not MEDIA.fullmatch(form.get("media_id", "")):
            return _page("<h1>Pedido inválido</h1><p><a href=/admin>Voltar</a></p>", 400)
        st.db.delete_campaign(t.id, form["media_id"])
        refresh_cache(t.id)
        log.info("operador apagou campanha do cliente %s", t.id)
        return RedirectResponse(f"/admin/clientes/{t.id}", 303)

    @app.get("/admin")
    def panel(request: Request):
        if not logged(request):
            return RedirectResponse("/admin/login", 303)
        rows = st.db.stats()
        tot = [sum(r[i] or 0 for r in rows) for i in (1, 2, 3, 4)]
        band = "".join(f"<div><span>{n}</span><b>{v}</b></div>"
                       for n, v in zip(("Comentários", "DMs enviadas", "Entregues", "Erros"), tot, strict=True))
        mx = max([r[1] or 0 for r in rows] + [1])
        funnel = "".join(
            ui.funnel_row(st.posts[m].name if m in st.posts else "—", m, c or 0, d or 0, e or 0, mx) for m, c, d, e, x in rows)
        own = (f"<section class=card id=conta><h2>Conta própria</h2><p class=lead>Cada barra mostra a queda do funil por campanha. "
               "Só contagens, sem dados pessoais.</p>"
               "<div class=legend><span>Comentários</span><span>DMs enviadas</span><span>Entregues</span></div>"
               f"<div class=funnel>{funnel or '<p class=empty>Ainda sem atividade.</p>'}</div></section>")
        tenants = [t for t in st.db.list_tenants() if t.id != DEFAULT_TENANT] if hasattr(st.db, "list_tenants") else []
        clients = ("".join(tenant_card(t) for t in tenants) if tenants
                   else "<p class=empty>Nenhum cliente ainda. Crie o primeiro abaixo.</p>")
        new = ("<form class=newc method=post action=/admin/tenants>"
               f"<label>Novo cliente<input name=name maxlength={MAX_NAME} required placeholder='Nome da loja ou da pessoa'></label>"
               "<button class=solid>Criar cliente</button></form>")
        cl = (f"<section class=card id=clientes><h2>Clientes</h2><p class=lead>Cada cliente tem a própria conta do Instagram, campanhas e contagens.</p>"
              f"<div class=clients>{clients}</div><div style=margin-top:1.2rem>{new}</div></section>")
        head = ("<div class=head><div><h1>Visão geral</h1><p>Acompanhe a conta própria e gerencie os clientes. "
                f"{len(st.posts)} campanha(s) ativa(s) na conta própria.</p></div></div>")
        return view(f"{head}<div class=band>{band}</div>{cl}{own}", "home")
