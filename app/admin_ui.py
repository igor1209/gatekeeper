"""Visual do painel do operador: CSS, estrutura da página e peças reutilizáveis. Sem JavaScript, de propósito."""
import html

from fastapi.responses import HTMLResponse

from . import brand

CSS = """
@font-face{font-family:"Public Sans";font-weight:100 900;font-display:swap;src:url(/assets/PublicSans.woff2) format("woff2")}
:root{--ink:#000;--paper:#fff;--bg:#f4f4f4;--line:#dcdcdc;--mute:#5c5c5c;--soft:#eee;--on-ink:#c8c8c8;--r:12px;
 --s1:4px;--s2:8px;--s3:12px;--s4:16px;--s6:24px;--s8:32px}
*{box-sizing:border-box}
html{color-scheme:light}
body{margin:0;background:var(--bg);color:var(--ink);font:400 14px/1.45 "Public Sans",system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3,p{margin:0}
.box h1{font-size:1.4rem;font-weight:650;letter-spacing:-.01em}
a{color:inherit}
:focus-visible{outline:2px solid currentColor;outline-offset:2px;border-radius:6px}
.mark{width:1.5rem;height:1.5rem;flex:none;fill:currentColor}
.app{display:grid;grid-template-columns:12.5rem minmax(0,1fr);min-height:100vh}
.side{background:var(--ink);color:#fff;padding:var(--s4) var(--s3);display:flex;flex-direction:column;gap:var(--s6);position:sticky;top:0;height:100vh}
.brand{display:flex;align-items:center;gap:var(--s2);font-weight:800;letter-spacing:.04em;font-size:.82rem;text-decoration:none;padding-inline:var(--s2)}
.nav{display:grid;gap:2px}
.nav a{display:flex;justify-content:space-between;align-items:center;gap:var(--s2);padding:var(--s2) var(--s3);border-radius:8px;text-decoration:none;color:var(--on-ink);font-weight:560}
.nav a:hover,.nav a[aria-current]{background:#1c1c1c;color:#fff}
.nav b{font-weight:600;font-size:.72rem;background:#fff;color:#000;border-radius:99px;padding:0 var(--s2);line-height:1.5}
.side__foot{margin-top:auto;display:grid;gap:var(--s3)}
.state{display:grid;gap:var(--s1);font-size:.78rem;color:var(--on-ink);padding:var(--s3);border:1px solid #2a2a2a;border-radius:8px}
.state span{display:flex;align-items:center;gap:var(--s2)}
.dot{width:.5rem;height:.5rem;border-radius:50%;background:#fff;flex:none}
.dot.off{background:transparent;border:1.5px solid #8a8a8a}
.main{padding:var(--s6);display:grid;gap:var(--s4);align-content:start;min-width:0;max-width:72rem;width:100%;margin-inline:auto}
.head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:end;gap:var(--s3)}
.head h1{font-size:1.5rem;line-height:1.15;font-weight:650;letter-spacing:-.015em}
.head p{color:var(--mute);margin-top:var(--s1);max-width:60ch}
.crumb{font-size:.8rem;color:var(--mute);margin-bottom:var(--s1)}
.crumb a{text-underline-offset:3px}
.band{background:var(--ink);color:#fff;border-radius:var(--r);display:grid;grid-template-columns:repeat(4,minmax(0,1fr));overflow:hidden}
.band>div{padding:var(--s3) var(--s4);border-inline-end:1px solid #2a2a2a;min-width:0}
.band>div:last-child{border:0}
.band span{display:block;color:var(--on-ink);font-size:.78rem;overflow-wrap:anywhere}
.band b{display:block;font-size:1.75rem;font-weight:630;line-height:1.15;font-variant-numeric:tabular-nums}
.card{background:var(--paper);border:1px solid var(--line);border-radius:var(--r);padding:var(--s4);min-width:0}
.card h2{font-size:1rem;font-weight:650;margin-bottom:2px}
.card>p.lead{color:var(--mute);margin-bottom:var(--s3);font-size:.9rem}
.panel{background:var(--paper);border:1px solid var(--line);border-radius:var(--r);min-width:0;overflow:hidden}
.panel__bar{display:flex;flex-wrap:wrap;gap:var(--s2);align-items:center;padding:var(--s2) var(--s3);border-bottom:1px solid var(--line);background:#fafafa}
.panel__bar .grow{flex:1 1 12rem}
.panel__bar input,.panel__bar select{padding:var(--s1) var(--s3);min-height:2rem;font-size:.88rem;border-width:1px;border-color:#bdbdbd;border-radius:8px}
.panel__bar select{width:auto}
.panel__foot{padding:var(--s2) var(--s3);color:var(--mute);font-size:.8rem;border-top:1px solid var(--line)}
.chips{display:flex;flex-wrap:wrap;gap:var(--s1)}
.chip{display:inline-flex;align-items:center;gap:var(--s1);border:1px solid var(--ink);border-radius:99px;padding:0 var(--s2);font-size:.74rem;font-weight:600;line-height:1.6;white-space:nowrap}
.chip.on{background:var(--ink);color:#fff}
.chip.soft{border-color:var(--line);color:var(--mute);font-weight:500}
.chip.bad{border-style:dashed}
.funnel{display:grid;gap:var(--s3)}
.fr{display:grid;grid-template-columns:minmax(0,11rem) minmax(0,1fr) auto;gap:var(--s1) var(--s3);align-items:center}
.fr b{font-weight:650;overflow-wrap:anywhere}.fr small{display:block;color:var(--mute);font-weight:400;overflow-wrap:anywhere;font-size:.76rem}
.bars{display:grid;gap:3px}
.bars i{display:block;height:.4rem;border-radius:99px;background:var(--ink)}
.bars i.b2{background:#6b6b6b}.bars i.b3{background:#b8b8b8}
.fr em{font-style:normal;color:var(--mute);font-size:.8rem;font-variant-numeric:tabular-nums;white-space:nowrap}
.legend{display:flex;flex-wrap:wrap;gap:var(--s3);color:var(--mute);font-size:.78rem;margin-bottom:var(--s3)}
.legend span::before{content:"";display:inline-block;width:.55rem;height:.55rem;border-radius:50%;background:var(--ink);margin-inline-end:var(--s1)}
.legend span:nth-child(2)::before{background:#6b6b6b}.legend span:nth-child(3)::before{background:#b8b8b8}
.btn,button{font:inherit;font-weight:620;font-size:.84rem;cursor:pointer;border-radius:8px;padding:var(--s1) var(--s3);min-height:2rem;border:1px solid var(--ink);background:var(--paper);color:var(--ink);text-decoration:none;display:inline-flex;align-items:center;gap:var(--s1);transition:background .12s,color .12s}
.btn:hover,button:hover{background:var(--ink);color:#fff}
.btn.solid,button.solid{background:var(--ink);color:#fff}
.btn.solid:hover,button.solid:hover{background:#2b2b2b}
.btn.sm,button.sm{min-height:1.6rem;padding:0 var(--s2);font-size:.76rem;border-color:#bdbdbd;font-weight:560}
.btn.sm:hover,button.sm:hover{border-color:var(--ink)}
button.danger{border-style:dashed}
.actions{display:flex;flex-wrap:wrap;gap:var(--s2);align-items:center}
.actions form{margin:0}
details.del summary{cursor:pointer;color:var(--mute);font-size:.82rem;width:max-content}
details.del form{display:grid;gap:var(--s2);margin-top:var(--s2);max-width:28rem}
label{display:grid;gap:var(--s1);font-weight:600;font-size:.84rem}
label small{font-weight:400;color:var(--mute);font-size:.78rem}
input,select,textarea{font:inherit;font-weight:400;font-size:.9rem;padding:var(--s2) var(--s3);border:1px solid #9a9a9a;border-radius:8px;background:var(--paper);color:var(--ink);width:100%}
input:focus,select:focus,textarea:focus{border-color:var(--ink);outline:2px solid #00000022;outline-offset:0}
textarea{min-height:5.5rem;resize:vertical}
label.check{display:flex;align-items:center;gap:var(--s2);font-weight:560;background:var(--soft);padding:var(--s2) var(--s3);border-radius:8px}
label.check input{width:1rem;height:1rem;accent-color:#000}
.newc{display:flex;flex-wrap:wrap;gap:var(--s2);align-items:end}.newc label{flex:1 1 14rem}
.empty{padding:var(--s6);color:var(--mute);text-align:center}
.tablewrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;min-width:48rem;font-size:.88rem}
th{text-align:left;font-size:.72rem;color:var(--mute);font-weight:600;padding:var(--s2) var(--s3);border-bottom:1px solid var(--line);background:#fafafa;white-space:nowrap}
td{padding:var(--s2) var(--s3);border-bottom:1px solid #ececec;vertical-align:middle}
td:first-child{min-width:9rem}
td small{white-space:nowrap}
tbody tr:last-child td,table tr:last-child td{border-bottom:0}
tbody tr:hover td,table tr:hover td{background:#fafafa}
td a.name{font-weight:620;text-decoration:none;border-bottom:1px solid transparent}
td a.name:hover{border-bottom-color:var(--ink)}
td small{color:var(--mute);font-size:.76rem}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
td.act{text-align:right;white-space:nowrap}
td.act form,td.act a{display:inline-block;margin-left:var(--s1)}
tr.paused td{color:var(--mute)}
.form{display:grid;gap:var(--s3)}
.cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--s3)}
.split{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:var(--s4);align-items:start}
.how{background:var(--ink);color:#fff;border-radius:var(--r);padding:var(--s4);display:grid;gap:var(--s3);position:sticky;top:var(--s4)}
.how h2{font-size:.95rem}
.how ol{margin:0;padding-inline-start:1.1rem;display:grid;gap:var(--s2);color:var(--on-ink);font-size:.86rem}
.how b{color:#fff}
.err{border:1px solid var(--ink);border-radius:8px;padding:var(--s2) var(--s3);font-weight:600;background:var(--paper)}
.err::before{content:"Atenção: "}
.note{color:var(--mute);font-size:.84rem}
code{display:block;background:var(--soft);border-radius:8px;padding:var(--s3);overflow-wrap:anywhere;font-size:.82rem}
.center{min-height:100vh;display:grid;place-items:center;padding:var(--s4)}
.box{width:min(30rem,100%);display:grid;gap:var(--s3)}
.login{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1fr);min-height:100vh}
.login__art{background:var(--ink);color:#fff;display:grid;place-items:center;padding:var(--s8);position:relative;overflow:hidden}
.login__art svg{width:min(30rem,120%);fill:#fff;margin-inline-start:-14%}
.login__art p{position:absolute;inset-inline:var(--s8);bottom:var(--s6);color:var(--on-ink);font-size:.9rem}
.login__form{display:grid;place-items:center;padding:var(--s8)}
.login__form form{display:grid;gap:var(--s3);width:min(22rem,100%)}
.login__form h1{font-size:1.75rem;font-weight:650;letter-spacing:-.02em;line-height:1.1}
.login__form .brand{padding:0}
.tiles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--s3)}
a.tile{background:var(--paper);border:1px solid var(--line);border-radius:var(--r);padding:var(--s4);text-decoration:none;display:grid;gap:var(--s1)}
a.tile:hover{border-color:var(--ink)}
a.tile b{font-size:1.5rem;font-weight:630;font-variant-numeric:tabular-nums}
a.tile span{color:var(--mute);font-size:.84rem}
details.adv{border:1px solid var(--line);border-radius:8px;padding:var(--s2) var(--s3)}
details.adv summary{cursor:pointer;font-weight:620;font-size:.88rem}
details.adv[open] summary{margin-bottom:var(--s3)}
.preview{display:grid;gap:var(--s2);position:sticky;top:var(--s4)}
.preview h2{font-size:.95rem}
.chat{display:grid;gap:var(--s2);background:var(--soft);border-radius:var(--r);padding:var(--s3)}
.b{max-width:92%;padding:var(--s2) var(--s3);border-radius:12px;background:var(--paper);border:1px solid var(--line);font-size:.84rem;white-space:pre-wrap;overflow-wrap:anywhere}
.b.me{justify-self:end;background:var(--ink);color:#fff;border-color:var(--ink)}
.b small{display:block;color:var(--mute);font-size:.7rem;margin-bottom:2px}
.b.me small{color:var(--on-ink)}
.bt{display:block;margin-top:var(--s2);text-align:center;border:1px solid var(--ink);border-radius:8px;padding:var(--s1) var(--s2);font-weight:620;font-size:.8rem}
fieldset.picker{border:0;padding:0;margin:0;min-width:0}
.picker legend{font-weight:600;font-size:.84rem;padding:0;margin-bottom:var(--s2)}
.picker legend small{display:block;font-weight:400;color:var(--mute);font-size:.78rem}
.pgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(7.25rem,1fr));gap:var(--s2);max-height:23rem;overflow:auto;padding:3px}
.pcard{position:relative;display:block;cursor:pointer;font-weight:400}
.pcard input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:pointer}
.pbox{display:grid;gap:2px;align-content:start;height:100%;border:1px solid var(--line);border-radius:10px;padding:var(--s1);background:var(--paper)}
.pbox b{font-size:.74rem;font-weight:620;padding-inline:2px}
.pbox small{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;padding-inline:2px;font-size:.74rem;color:var(--mute)}
.pimg{aspect-ratio:1;border-radius:7px;background:var(--soft);display:grid;place-items:center;overflow:hidden}
.pimg img{width:100%;height:100%;object-fit:cover;display:block}
.nothumb{font-size:.72rem;color:var(--mute)}
.chip-used{font-style:normal;font-size:.68rem;font-weight:600;border:1px solid var(--line);border-radius:99px;padding:0 var(--s2);width:max-content;color:var(--mute);margin:2px}
.pcard:hover .pbox{border-color:#8a8a8a}
.pcard input:checked+.pbox{border:2px solid var(--ink);padding:calc(var(--s1) - 1px)}
.pcard input:focus-visible+.pbox{outline:2px solid currentColor;outline-offset:2px}
.pcard.used{cursor:not-allowed}.pcard.used .pbox{opacity:.55}.pcard.used input{cursor:not-allowed}
details.more{display:inline-block;vertical-align:middle;margin-inline-start:var(--s1);text-align:left}
details.more summary{list-style:none;cursor:pointer}
details.more summary::-webkit-details-marker{display:none}
details.more[open] summary{background:var(--ink);color:#fff}
.menu{display:grid;gap:var(--s1);margin-top:var(--s1);justify-items:stretch}
.menu form,.menu a{margin:0;display:flex;justify-content:center}
td.nm small{display:block}
@media(max-width:640px){
 .tablewrap{overflow:visible}
 table,tbody{display:block;min-width:0}
 table tr.hd{display:none}
 table tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--s2) var(--s3);padding:var(--s3);border-bottom:1px solid var(--line)}
 table tr:last-child{border-bottom:0}
 table td{display:block;padding:0;border:0;min-width:0}
 table td:first-child{min-width:0}
 table td[data-l]::before{content:attr(data-l);display:block;color:var(--mute);font-size:.7rem;font-weight:600;margin-bottom:1px}
 td.nm,td.st,td.wide,td.act{grid-column:1/-1}
 td.num,td.act{text-align:left}
 td.act form,td.act a,td.act details{margin-inline:0 var(--s1)}
 tbody tr:hover td,table tr:hover td{background:none}
 .pgrid{grid-template-columns:repeat(auto-fill,minmax(6.25rem,1fr));max-height:20rem}
}
@media(max-width:980px){
 .tiles{grid-template-columns:minmax(0,1fr)}.preview{position:static}
 .app{grid-template-columns:minmax(0,1fr)}
 .side{position:static;height:auto;display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:var(--s2) var(--s3);padding:var(--s2) var(--s3)}
 .nav{grid-column:1/-1;grid-row:2;display:flex;flex-wrap:nowrap;overflow-x:auto;gap:var(--s1);scrollbar-width:none}
 .nav::-webkit-scrollbar{display:none}
 .nav a{flex:none;white-space:nowrap;padding:var(--s1) var(--s3)}
 .side__foot{grid-column:2;grid-row:1;margin:0;display:flex;align-items:center}
 .state{display:none}
 .main{padding:var(--s4)}
 .band{grid-template-columns:repeat(2,minmax(0,1fr))}
 .band>div:nth-child(2){border:0}.band>div:nth-child(-n+2){border-bottom:1px solid #2a2a2a}
 .split,.cols{grid-template-columns:minmax(0,1fr)}.how{position:static}
 .fr{grid-template-columns:minmax(0,1fr)}
 .login{grid-template-columns:minmax(0,1fr)}.login__art{min-height:12rem}.login__art svg{width:10rem;margin:0}.login__art p{display:none}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
"""

CSP = ("default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
CSP_THUMBS = CSP.replace("img-src 'self' data:", "img-src 'self' data: https://*.cdninstagram.com https://*.fbcdn.net")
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
    headers = {**HEADERS, "Content-Security-Policy": CSP_THUMBS} if "class=pgrid" in inner else HEADERS
    return HTMLResponse(page, status, headers=headers)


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
    nav = [("home", "/admin", "Visão geral", ""), ("clients", "/admin/clientes", "Clientes", n_clients),
           ("own", "/admin/conta", "Conta própria", "")]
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
