"""Visual do painel do operador: CSS, estrutura da página e peças reutilizáveis. Sem JavaScript, de propósito."""
import html

from fastapi.responses import HTMLResponse

from . import brand

CSS = """
@font-face{font-family:"Public Sans";font-weight:100 900;font-display:swap;src:url(/assets/PublicSans.woff2) format("woff2")}
:root{--ink:#000;--paper:#fff;--bg:#f1f1f1;--line:#d6d6d6;--mute:#555;--soft:#ededed;--on-ink:#cfcfcf;--r:16px}
*{box-sizing:border-box}
html{color-scheme:light}
body{margin:0;background:var(--bg);color:var(--ink);font:400 16px/1.5 "Public Sans",system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3,p{margin:0}
.box h1{font-size:1.8rem;font-weight:650;letter-spacing:-.02em}
a{color:inherit}
:focus-visible{outline:3px solid currentColor;outline-offset:3px;border-radius:6px}
.mark{width:2.1rem;height:2.1rem;flex:none;fill:currentColor}
.app{display:grid;grid-template-columns:15.5rem minmax(0,1fr);min-height:100vh}
.side{background:var(--ink);color:#fff;padding:1.5rem 1.1rem;display:flex;flex-direction:column;gap:1.75rem;position:sticky;top:0;height:100vh}
.brand{display:flex;align-items:center;gap:.7rem;font-weight:800;letter-spacing:.03em;text-decoration:none;padding-inline:.4rem}
.nav{display:grid;gap:.25rem}
.nav a{display:flex;justify-content:space-between;align-items:center;gap:.5rem;padding:.65rem .8rem;border-radius:12px;text-decoration:none;color:var(--on-ink);font-weight:560}
.nav a:hover,.nav a[aria-current]{background:#1b1b1b;color:#fff}
.nav b{font-weight:600;font-size:.8rem;background:#fff;color:#000;border-radius:999px;padding:.05rem .55rem}
.side__foot{margin-top:auto;display:grid;gap:.9rem}
.state{display:grid;gap:.4rem;font-size:.86rem;color:var(--on-ink);padding:.9rem;border:1px solid #2a2a2a;border-radius:12px}
.state span{display:flex;align-items:center;gap:.5rem}
.dot{width:.55rem;height:.55rem;border-radius:50%;background:#fff;flex:none}
.dot.off{background:transparent;border:1.5px solid #8a8a8a}
.main{padding:clamp(1.25rem,3vw,2.75rem);display:grid;gap:clamp(1.25rem,2.5vw,2rem);align-content:start;min-width:0}
.head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:end;gap:1rem}
.head h1{font-size:clamp(1.9rem,3.4vw,3rem);line-height:1.02;font-weight:650;letter-spacing:-.02em}
.head p{color:var(--mute);margin-top:.5rem;max-width:56ch}
.crumb{font-size:.9rem;color:var(--mute);margin-bottom:.6rem}
.crumb a{text-underline-offset:3px}
.band{background:var(--ink);color:#fff;border-radius:var(--r);display:grid;grid-template-columns:repeat(4,minmax(0,1fr));overflow:hidden}
.band>div{padding:1.3rem 1.4rem;border-inline-end:1px solid #2a2a2a;min-width:0}
.band>div:last-child{border:0}
.band span{display:block;color:var(--on-ink);font-size:.9rem;overflow-wrap:anywhere}
.band b{display:block;font-size:clamp(2.1rem,4vw,3.5rem);font-weight:630;line-height:1.1;font-variant-numeric:tabular-nums}
.card{background:var(--paper);border:1px solid var(--line);border-radius:var(--r);padding:clamp(1.1rem,2vw,1.6rem);min-width:0}
.card h2{font-size:1.25rem;font-weight:650;margin-bottom:.35rem}
.card>p.lead{color:var(--mute);margin-bottom:1.1rem}
.chips{display:flex;flex-wrap:wrap;gap:.5rem}
.chip{display:inline-flex;align-items:center;gap:.45rem;border:1.5px solid var(--ink);border-radius:999px;padding:.2rem .8rem;font-size:.85rem;font-weight:600}
.chip.on{background:var(--ink);color:#fff}
.chip.soft{border-color:var(--line);color:var(--mute);font-weight:500}
.chip.bad{border-style:dashed}
.funnel{display:grid;gap:.9rem}
.fr{display:grid;grid-template-columns:minmax(0,12rem) minmax(0,1fr) auto;gap:.4rem 1rem;align-items:center}
.fr b{font-weight:650;overflow-wrap:anywhere}.fr small{display:block;color:var(--mute);font-weight:400;overflow-wrap:anywhere}
.bars{display:grid;gap:.3rem}
.bars i{display:block;height:.55rem;border-radius:99px;background:var(--ink)}
.bars i.b2{background:#6b6b6b}.bars i.b3{background:#b8b8b8}
.fr em{font-style:normal;color:var(--mute);font-size:.86rem;font-variant-numeric:tabular-nums;white-space:nowrap}
.legend{display:flex;flex-wrap:wrap;gap:1rem;color:var(--mute);font-size:.85rem;margin-bottom:1rem}
.legend span::before{content:"";display:inline-block;width:.7rem;height:.7rem;border-radius:50%;background:var(--ink);margin-inline-end:.4rem;vertical-align:-1px}
.legend span:nth-child(2)::before{background:#6b6b6b}.legend span:nth-child(3)::before{background:#b8b8b8}
.clients{display:grid;gap:.9rem}
.cl{border:1px solid var(--line);border-radius:14px;padding:1.1rem 1.2rem;display:grid;gap:.9rem;background:var(--paper)}
.cl.paused{background:var(--soft)}
.cl__top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:.6rem 1rem;align-items:start}
.cl__top h3{font-size:1.15rem;font-weight:650}
.cl__top small{color:var(--mute);font-family:ui-monospace,Menlo,monospace;font-size:.78rem}
.nums{display:flex;flex-wrap:wrap;gap:.4rem 1.6rem;color:var(--mute);font-size:.92rem}
.actions{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center}
.actions form{margin:0}
.btn,button{font:inherit;font-weight:620;font-size:.92rem;cursor:pointer;border-radius:999px;padding:.55rem 1.15rem;border:1.5px solid var(--ink);background:var(--paper);color:var(--ink);text-decoration:none;display:inline-block;transition:background .15s,color .15s}
.btn:hover,button:hover{background:var(--ink);color:#fff}
.btn.solid,button.solid{background:var(--ink);color:#fff}
.btn.solid:hover,button.solid:hover{background:#2b2b2b}
button.danger{border-style:dashed}
details.del{flex-basis:100%}
details.del summary{cursor:pointer;color:var(--mute);font-size:.9rem;width:max-content}
details.del form{display:grid;gap:.6rem;margin-top:.7rem;max-width:30rem}
label{display:grid;gap:.35rem;font-weight:600;font-size:.92rem}
label small{font-weight:400;color:var(--mute)}
input,select,textarea{font:inherit;font-weight:400;padding:.7rem .9rem;border:1.5px solid var(--ink);border-radius:12px;background:var(--paper);color:var(--ink);width:100%}
textarea{min-height:7.5rem;resize:vertical}
label.check{display:flex;align-items:center;gap:.6rem;font-weight:560;background:var(--soft);padding:.8rem 1rem;border-radius:12px}
label.check input{width:1.15rem;height:1.15rem;accent-color:#000}
.newc{display:flex;flex-wrap:wrap;gap:.8rem;align-items:end}.newc label{flex:1 1 16rem}
.empty{border:1.5px dashed var(--line);border-radius:14px;padding:1.6rem;color:var(--mute);text-align:center}
.tablewrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;min-width:34rem}
th{text-align:left;font-size:.82rem;color:var(--mute);font-weight:600;padding:.5rem .7rem;border-bottom:1.5px solid var(--ink)}
td{padding:.8rem .7rem;border-bottom:1px solid var(--line);vertical-align:middle;overflow-wrap:anywhere}
td small{color:var(--mute)}
.split{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:1.25rem;align-items:start}
.form{display:grid;gap:1.05rem}
.how{background:var(--ink);color:#fff;border-radius:var(--r);padding:1.4rem;display:grid;gap:1rem;position:sticky;top:1.5rem}
.how h2{font-size:1.15rem}
.how ol{margin:0;padding-inline-start:1.2rem;display:grid;gap:.7rem;color:var(--on-ink)}
.how b{color:#fff}
.err{border:1.5px solid var(--ink);border-radius:12px;padding:.8rem 1rem;font-weight:600;background:var(--paper)}
.err::before{content:"Atenção: "}
.note{color:var(--mute);font-size:.92rem}
code{display:block;background:var(--soft);border-radius:12px;padding:1rem;overflow-wrap:anywhere;font-size:.88rem}
.center{min-height:100vh;display:grid;place-items:center;padding:1.25rem}
.box{width:min(34rem,100%);display:grid;gap:1.1rem}
.login{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1fr);min-height:100vh}
.login__art{background:var(--ink);color:#fff;display:grid;place-items:center;padding:2rem;position:relative;overflow:hidden}
.login__art svg{width:min(34rem,120%);fill:#fff;margin-inline-start:-14%}
.login__art p{position:absolute;inset-inline:2rem;bottom:1.8rem;color:var(--on-ink);font-size:.95rem}
.login__form{display:grid;place-items:center;padding:2rem}
.login__form form{display:grid;gap:1.1rem;width:min(25rem,100%)}
.login__form h1{font-size:clamp(2rem,3.6vw,3rem);font-weight:650;letter-spacing:-.02em;line-height:1.02}
.login__form .brand{padding:0}
@media(max-width:980px){
 .app{grid-template-columns:minmax(0,1fr)}
 .side{position:static;height:auto;flex-direction:row;flex-wrap:wrap;align-items:center;gap:.8rem 1.2rem;padding:1rem}
 .nav{display:flex;flex-wrap:wrap}
 .side__foot{margin:0;margin-inline-start:auto;display:flex;align-items:center}
 .state{display:none}
 .band{grid-template-columns:repeat(2,minmax(0,1fr))}
 .band>div:nth-child(2){border:0}.band>div:nth-child(-n+2){border-bottom:1px solid #2a2a2a}
 .split{grid-template-columns:minmax(0,1fr)}.how{position:static}
 .fr{grid-template-columns:minmax(0,1fr)}
 .login{grid-template-columns:minmax(0,1fr)}.login__art{min-height:14rem}.login__art svg{width:12rem;margin:0}.login__art p{display:none}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
"""

CSP = ("default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
HEADERS = {"Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
           "X-Content-Type-Options": "nosniff", "Content-Security-Policy": CSP}

SPRITE = f'<svg width=0 height=0 style=position:absolute aria-hidden=true><symbol id=gk viewBox="{brand.VIEWBOX}"><path d="{brand.PATH}"/></symbol></svg>'
MARK = '<svg class=mark aria-hidden=true><use href=#gk /></svg>'


def e(v) -> str:
    return html.escape(str(v))


def doc(inner: str, status: int = 200, title: str = "Gatekeeper · Operador") -> HTMLResponse:
    page = ("<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<meta name=robots content=noindex><meta name=theme-color content=#000000><title>{e(title)}</title>"
            f"<style>{CSS}</style>{SPRITE}{inner}</html>")
    return HTMLResponse(page, status, headers=HEADERS)


def simple(body: str, status: int = 200) -> HTMLResponse:
    """Avisos e telas curtas: um cartão no meio da página."""
    return doc(f"<div class=center><div class='card box'>{body}</div></div>", status)


def _nav(items: list, active: str) -> str:
    out = ""
    for key, href, label, badge in items:
        cur = " aria-current=page" if key == active else ""
        out += f"<a href={href}{cur}>{label}{f'<b>{badge}</b>' if badge != '' else ''}</a>"
    return out


def page(body: str, *, nav: list, active: str, states: list, home: str, logout: str, status: int = 200,
         title: str = "Gatekeeper · Operador") -> HTMLResponse:
    dot = lambda on: f"<i class='dot{'' if on else ' off'}'></i>"
    st = "".join(f"<span>{dot(on)}{e(label)}</span>" for label, on in states)
    inner = (f"<div class=app><aside class=side><a class=brand href={home}>{MARK}<span>GATEKEEPER</span></a>"
             f"<nav class=nav>{_nav(nav, active)}</nav><div class=side__foot>{f'<div class=state>{st}</div>' if st else ''}"
             f"<form method=post action={logout}><button>Sair</button></form></div></aside><main class=main>{body}</main></div>")
    return doc(inner, status, title)


def shell(body: str, *, active: str, n_clients: int, bot_on: bool, wa_on: bool, status: int = 200) -> HTMLResponse:
    nav = [("home", "/admin", "Visão geral", ""), ("clients", "/admin#clientes", "Clientes", n_clients),
           ("own", "/admin#conta", "Conta própria", "")]
    states = [(f"Bot {'ligado' if bot_on else 'pausado'}", bot_on), (f"WhatsApp {'ligado' if wa_on else 'desligado'}", wa_on)]
    return page(body, nav=nav, active=active, states=states, home="/admin", logout="/admin/logout", status=status)


def add_assets(app) -> None:
    """Fonte do painel, servida pelo próprio app (nada externo). Fica fora de /admin para valer para o painel do cliente também."""
    from pathlib import Path

    from fastapi.responses import Response
    font = Path(__file__).parent / "static" / "PublicSans.woff2"

    @app.get("/assets/PublicSans.woff2")
    def _font():
        if not font.is_file():
            return Response(status_code=404)
        return Response(font.read_bytes(), media_type="font/woff2", headers={
            "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})


def login(msg: str = "", status: int = 200) -> HTMLResponse:
    err = f"<p class=err>{e(msg)}</p>" if msg else ""
    inner = (f"<div class=login><div class=login__art><svg viewBox='{brand.VIEWBOX}' aria-hidden=true><use href=#gk /></svg>"
             "<p>Comentou, só recebe quem segue.</p></div><div class=login__form><form method=post action=/admin/login>"
             f"<a class=brand href=/admin>{MARK}<span>GATEKEEPER</span></a><h1>Painel do operador</h1>{err}"
             "<label>Usuário<input name=username autocomplete=username required autofocus></label>"
             "<label>Senha<input name=password type=password autocomplete=current-password required></label>"
             "<button class=solid>Entrar</button></form></div></div>")
    return doc(inner, status)


def funnel_row(name: str, sub: str, c: int, d: int, g: int, mx: int) -> str:
    pct = lambda v: max(2, round(v / mx * 100)) if v else 0
    return (f"<div class=fr><div><b>{e(name)}</b><small>{e(sub)}</small></div><div class=bars>"
            f"<i style=width:{pct(c)}%></i><i class=b2 style=width:{pct(d)}%></i><i class=b3 style=width:{pct(g)}%></i></div>"
            f"<em>{c} · {d} · {g}</em></div>")
