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

from .db import DEFAULT_TENANT
from .webhook import read_capped

log = logging.getLogger("bot")

N, R, P = 2**14, 8, 1
WEAK = ("admin", "password", "senha", "123456", "12345678", "qwerty")
COOKIE, TTL = "gk_admin", 8 * 3600
LOOPBACK = {"127.0.0.1", "::1"}
MAX_FORM = 4096
MAX_CAMPAIGN_FORM = 16384
MAX_CAMPAIGNS = 50
TID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MEDIA = re.compile(r"\d{5,25}")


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


_CSS = ("body{margin:0;background:#0a0a0a;color:#fff;font:16px/1.5 system-ui,sans-serif;display:grid;place-items:center;min-height:100vh}"
        "main{width:min(720px,92vw);padding:24px 0}h1{font-size:28px;margin:0 0 16px}"
        "input,button,textarea,select{font:inherit;padding:12px;border-radius:10px;border:1px solid #333;background:#161616;color:#fff;width:100%;box-sizing:border-box;margin:6px 0 14px}"
        "button{background:#fff;color:#000;font-weight:700;cursor:pointer;width:auto;padding:12px 22px}"
        "table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:10px;border-bottom:1px solid #222}"
        ".cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:16px 0}"
        ".card{background:#161616;border:1px solid #222;border-radius:12px;padding:14px}.card b{display:block;font-size:28px}"
        ".err{color:#ff8a8a}.dim{color:#9a9a9a}.ok{color:#7ddc9a}"
        ".tenant{background:#161616;border:1px solid #222;border-radius:12px;padding:14px;margin:12px 0}"
        ".tenant form{display:inline-block;margin:6px 8px 0 0}.tenant button,.tenant input{margin:0}.tenant input{width:auto}"
        "a{color:#9ecbff}a.b{display:inline-block;background:#fff;color:#000;font-weight:700;padding:10px 18px;border-radius:10px;text-decoration:none;margin:6px 8px 0 0}"
        "label{display:block}input[type=checkbox]{width:auto;margin:0 8px 0 0}textarea{min-height:110px}"
        "code{word-break:break-all;display:block;background:#161616;border:1px solid #333;border-radius:10px;padding:12px;margin:12px 0}")

CONN = {"ok": ("ok", "Conectado"), "reconnect": ("err", "Precisa reconectar")}
MAX_NAME = 60


def _page(body: str, status: int = 200) -> HTMLResponse:
    doc = (f"<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<meta name=robots content=noindex><title>Gatekeeper · Operador</title><style>{_CSS}</style><main>{body}</main></html>")
    return HTMLResponse(doc, status, headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})


def _login_form(msg: str = "") -> str:
    err = f"<p class=err>{html.escape(msg)}</p>" if msg else ""
    return ("<h1>Entrar</h1>" + err + "<form method=post action=/admin/login>"
            "<label>Usuário<input name=username autocomplete=username required autofocus></label>"
            "<label>Senha<input name=password type=password autocomplete=current-password required></label>"
            "<button>Entrar</button></form>")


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
        return RedirectResponse("/admin", 303) if logged(request) else _page(_login_form())

    @app.post("/admin/login")
    async def login(request: Request):
        if not _same_origin(request):
            return _page("<h1>Origem inválida</h1>", 403)
        host = request.client.host if request.client else ""
        if is_default and host not in LOOPBACK:
            return _page(_login_form("O login de desenvolvimento só vale em conexão local."), 403)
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
            return _page(_login_form("Muitas tentativas. Espere 10 minutos."), 429)
        form = parse_qs(raw.decode("utf-8", "replace"))
        u, p = form.get("username", [""])[0], form.get("password", [""])[0]
        ok_user = hmac.compare_digest(u.encode(), user.encode())
        if not (verify_password(p, pw_hash if ok_user else dummy) and ok_user):
            q.append(now)
            log.warning("login de operador recusado (%s)", st.db.tag(ip))
            return _page(_login_form("Usuário ou senha incorretos."), 401)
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
        cls, label = CONN.get(acc.status, ("dim", acc.status)) if acc else ("dim", "Sem conta conectada")
        who = f" · @{html.escape(acc.username)}" if acc and acc.username else ""
        rows = st.db.stats(t.id)
        n = [sum(r[i] or 0 for r in rows) for i in (1, 2, 3, 4)]
        paused = t.status == "paused"
        tid = html.escape(t.id)
        flip = "resume" if paused else "pause"
        return (
            f"<div class=tenant><b>{html.escape(t.name)}</b> <span class=dim>{tid}</span>"
            f"{' <span class=err>pausado</span>' if paused else ''}<br><span class={cls}>{label}</span>{who}"
            f"<br><span class=dim>{n[0]} comentários · {n[1]} DMs · {n[2]} entregues · {n[3]} erros</span><br>"
            f"<a class=b href=/admin/clientes/{tid}>Campanhas ({len(st.db.campaigns(t.id))})</a>"
            f"<form method=post action=/admin/tenants/link><input type=hidden name=tenant_id value={tid}><button>Gerar link de conexão</button></form>"
            f"<form method=post action=/admin/tenants/{flip}><input type=hidden name=tenant_id value={tid}>"
            f"<button>{'Reativar' if paused else 'Pausar'}</button></form>"
            f"<details><summary class=dim>Apagar dados</summary><form method=post action=/admin/tenants/delete>"
            f"<input type=hidden name=tenant_id value={tid}>"
            f"<label class=dim>Para confirmar, digite o nome do cliente: <b>{html.escape(t.name)}</b>"
            f"<input name=confirm autocomplete=off required></label><button>Apagar tudo deste cliente</button></form></details></div>")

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


    def clean(v: str, cap: int) -> str:
        return " ".join((v or "").split())[:cap]

    def campaign_config(form: dict, account) -> dict:
        """Formulário simples do operador -> configuração de campanha. ValueError com texto para o operador."""
        keyword = clean(form.get("keyword", ""), 40)
        if not keyword:
            raise ValueError("Informe a palavra-chave.")
        msg = (form.get("message") or "").strip()
        lines = [ln.strip() for ln in (form.get("links") or "").splitlines() if ln.strip()]
        if len(lines) > 10:
            raise ValueError("No máximo 10 links.")
        if "{" in msg or "}" in msg:
            raise ValueError("Não use { nem } na mensagem.")
        if not msg and not lines:
            raise ValueError("Escreva a mensagem ou informe ao menos um link.")
        cfg = {"name": clean(form.get("name", ""), MAX_NAME) or keyword, "keyword": keyword, "links": lines,
               "public_reply": clean(form.get("public_reply", ""), 300) or "Te mandei na DM ✅", "gate": form.get("gate") == "on"}
        if cfg["gate"]:
            if account is None or not account.username:
                raise ValueError("Para usar a trava de seguidores, conecte o Instagram do cliente primeiro.")
            cfg["account"] = account.username
            plain = "\n\n".join(f"➡️ {t.strip()}\n{u.strip()}" for t, _, u in (ln.partition(": ") for ln in lines))
            if msg:
                cfg["final_message"] = msg + (f"\n\n{plain}" if plain else "")
        else:
            cfg["dm_text"] = msg + ("\n\n{links}" if lines and msg else "{links}" if lines else "")
        return cfg

    def campaign_page(t, msg: str = "", status: int = 200):
        acc = st.db.get_account(t.id)
        rows = "".join(
            f"<tr><td>{html.escape(c.name)}</td><td class=dim>{html.escape(m)}</td><td>{html.escape(c.keyword)}</td>"
            f"<td>{'sim' if c.gate else 'não'}</td><td><form method=post action=/admin/campaigns/delete>"
            f"<input type=hidden name=tenant_id value={html.escape(t.id)}><input type=hidden name=media_id value={html.escape(m)}>"
            f"<button>Apagar</button></form></td></tr>" for m, c in st.db.campaigns(t.id).items())
        posts, note = [], ""
        reg = getattr(st, "registry", None)
        if acc is not None and acc.status == "ok" and reg is not None and getattr(s, "connect_enabled", False):
            client = reg.meta_for(acc)
            try:
                posts = client.list_media() if client is not None else []
            except Exception as exc:  # noqa: BLE001 - qualquer falha da Meta vira aviso, nunca erro 500
                log.warning("lista de posts do cliente %s falhou: %s", t.id, type(exc).__name__)
            if not posts:
                note = "<p class=dim>Não consegui listar os posts agora. Cole o número do post no campo abaixo.</p>"
        if posts:
            options = "".join(f"<option value={html.escape(p['id'])}>{html.escape(p['timestamp'])} · {html.escape(p['caption'] or p['type'])}</option>"
                              for p in posts)
            pick = f"<label>Post<select name=media_id required>{options}</select></label>"
        else:
            pick = "<label>Número do post<input name=media_id inputmode=numeric pattern=[0-9]{5,25} required></label>"
        err = f"<p class=err>{html.escape(msg)}</p>" if msg else ""
        body = (f"<h1>Campanhas de {html.escape(t.name)}</h1><p><a href=/admin>Voltar</a></p>{err}"
                f"<div style=overflow-x:auto><table><tr><th>Nome</th><th>Post</th><th>Palavra</th><th>Trava</th><th></th></tr>{rows}</table></div>"
                f"{note}<h2>Nova campanha</h2><form method=post action=/admin/campaigns/save>"
                f"<input type=hidden name=tenant_id value={html.escape(t.id)}>{pick}"
                "<label>Nome<input name=name maxlength=60></label>"
                "<label>Palavra-chave<input name=keyword maxlength=40 required></label>"
                "<label>Resposta pública no comentário<input name=public_reply maxlength=300 placeholder='Te mandei na DM ✅'></label>"
                "<label>Mensagem entregue<textarea name=message maxlength=3000></textarea></label>"
                "<label>Links, um por linha (Título: https://…)<textarea name=links maxlength=2000></textarea></label>"
                "<label><input type=checkbox name=gate checked>Só entrega para quem segue a conta</label>"
                "<button>Salvar campanha</button></form>")
        return _page(body, status)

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
        form = await form_of(request, MAX_CAMPAIGN_FORM)
        t = tenant_of(form or {})
        if form is None or t is None:
            return _page("<h1>Pedido inválido</h1><p><a href=/admin>Voltar</a></p>", 400)
        media_id = form.get("media_id", "").strip()
        try:
            if not MEDIA.fullmatch(media_id):
                raise ValueError("Número de post inválido.")
            if media_id not in st.db.campaigns(t.id) and len(st.db.campaigns(t.id)) >= MAX_CAMPAIGNS:
                raise ValueError(f"No máximo {MAX_CAMPAIGNS} campanhas por cliente.")
            st.db.save_campaign(t.id, media_id, campaign_config(form, st.db.get_account(t.id)))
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
        cards = "".join(f"<div class=card><span class=dim>{n}</span><b>{v}</b></div>"
                        for n, v in zip(("Comentários", "DMs enviadas", "Entregues", "Erros"), tot, strict=True))
        lines = "".join(
            f"<tr><td>{html.escape(st.posts[m].name if m in st.posts else '—')}</td><td class=dim>{html.escape(m)}</td>"
            f"<td>{c}</td><td>{d or 0}</td><td>{e or 0}</td><td>{x or 0}</td></tr>" for m, c, d, e, x in rows)
        tenants = [t for t in st.db.list_tenants() if t.id != DEFAULT_TENANT] if hasattr(st.db, "list_tenants") else []
        clients = ("".join(tenant_card(t) for t in tenants) if tenants else "<p class=dim>Nenhum cliente ainda.</p>")
        clients = (f"<h2>Clientes</h2>{clients}<form method=post action=/admin/tenants><label>Novo cliente"
                   f"<input name=name maxlength={MAX_NAME} required></label><button>Criar cliente</button></form>")
        state = "ligado" if s.bot_enabled else "<span class=err>pausado (BOT_ENABLED=false)</span>"
        return _page(
            f"<h1>Gatekeeper · Operador</h1><p class=dim>Bot {state} · WhatsApp {'ligado' if s.whatsapp_enabled else 'desligado'}"
            f" · {len(st.posts)} campanha(s)</p><div class=cards>{cards}</div>{clients}<h2>Conta própria</h2>"
            "<div style=overflow-x:auto><table><tr><th>Campanha</th><th>Post</th><th>Coment.</th><th>DMs</th><th>Entregues</th><th>Erros</th></tr>"
            f"{lines}</table></div><p class=dim>Painel do operador: só contagens, sem dados pessoais.</p>"
            "<form method=post action=/admin/logout><button>Sair</button></form>")
