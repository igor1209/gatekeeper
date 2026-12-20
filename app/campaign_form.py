"""Formulário de campanha, igual no painel do operador e no do cliente (validação e HTML num lugar só)."""
import logging
import re

from . import admin_ui as ui
from .ui_text import clean

log = logging.getLogger("bot")

MEDIA = re.compile(r"\d{5,25}")
MAX_NAME = 60
MAX_CAMPAIGNS = 50
MAX_CAMPAIGN_FORM = 16384


def campaign_config(form: dict, account) -> dict:
    """Formulário simples -> configuração de campanha. ValueError com texto para quem preenche."""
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


def save_from_form(st, tenant_id: str, form: dict) -> None:
    """Valida e grava. ValueError com texto para quem preenche."""
    media_id = form.get("media_id", "").strip()
    if not MEDIA.fullmatch(media_id):
        raise ValueError("Número de post inválido.")
    have = st.db.campaigns(tenant_id)
    if media_id not in have and len(have) >= MAX_CAMPAIGNS:
        raise ValueError(f"No máximo {MAX_CAMPAIGNS} campanhas por cliente.")
    st.db.save_campaign(tenant_id, media_id, campaign_config(form, st.db.get_account(tenant_id)))


def form_values(cfg) -> dict:
    """PostConfig -> campos do formulário (para editar ou duplicar)."""
    plain = cfg.links_plain_text()
    if cfg.gate:
        msg = cfg.final_message
        if plain and msg.endswith(plain):
            msg = msg[: -len(plain)]
    else:
        msg = cfg.dm_text.replace("{links}", "")
    default_reply = "Te mandei na DM ✅"
    return {"media_id": cfg.media_id, "name": cfg.name if cfg.name != cfg.keyword else "", "keyword": cfg.keyword,
            "public_reply": "" if cfg.public_reply == default_reply else cfg.public_reply, "message": msg.strip(),
            "links": "\n".join(cfg.links), "gate": cfg.gate}


def _counts(st, tenant_id: str) -> dict:
    return {m: (c or 0, d or 0, g or 0) for m, c, d, g, _x in st.db.stats(tenant_id)}


def export_csv(st, tenant_id: str) -> str:
    """Contagens por campanha em CSV. Células que começariam com = + - @ ganham um apóstrofo (injeção em planilha)."""
    def cell(v) -> str:
        v = str(v).replace('"', '""')
        return f'"\'{v}"' if v[:1] in "=+-@\t\r" else f'"{v}"'
    counts = _counts(st, tenant_id)
    lines = ["campanha,post,palavra,estado,comentarios,dms,entregues"]
    for m, c in st.db.campaigns(tenant_id).items():
        n = counts.get(m, (0, 0, 0))
        lines.append(",".join([cell(c.name), cell(m), cell(c.keyword), cell("pausada" if c.paused else "ativa"), *map(str, n)]))
    return "\n".join(lines) + "\n"


def list_page(st, t, *, urls: dict, q: str = "", estado: str = "", hidden: str = "", msg: str = "") -> str:
    """Padrão List / Index: busca e filtro no topo, tabela em moldura, ações na linha."""
    e = ui.e
    camps, counts = st.db.campaigns(t.id), _counts(st, t.id)
    ql = q.strip().casefold()
    shown = [(m, c) for m, c in camps.items()
             if (not ql or ql in c.name.casefold() or ql in c.keyword.casefold() or ql in m)
             and (estado != "ativas" or not c.paused) and (estado != "pausadas" or c.paused)]
    rows = ""
    for m, c in shown:
        n = counts.get(m, (0, 0, 0))
        flip, lab = ("0", "Retomar") if c.paused else ("1", "Pausar")
        sep = "&" if "?" in urls["new"] else "?"
        rows += (
            f"<tr class='{'paused' if c.paused else ''}'><td><a class=name href='{urls['new']}{sep}editar={e(m)}'>{e(c.name)}</a></td>"
            f"<td><small>{e(m)}</small></td><td>{e(c.keyword)}</td>"
            f"<td><span class='chip {'soft' if c.paused else 'on'}'>{'pausada' if c.paused else 'ativa'}</span> "
            f"<span class='chip soft'>{'com trava' if c.gate else 'sem trava'}</span></td>"
            f"<td class=num>{n[0]}</td><td class=num>{n[1]}</td><td class=num>{n[2]}</td>"
            f"<td class=act><a class='btn sm' href='{urls['new']}{sep}duplicar={e(m)}'>Duplicar</a>"
            f"<form method=post action={urls['pause']}>{hidden}<input type=hidden name=media_id value={e(m)}>"
            f"<input type=hidden name=paused value={flip}><button class=sm>{lab}</button></form>"
            f"<form method=post action={urls['delete']}>{hidden}<input type=hidden name=media_id value={e(m)}>"
            f"<button class='sm danger'>Apagar</button></form></td></tr>")
    sel = lambda v: " selected" if estado == v else ""
    export = f"<a class='btn sm' href={urls['export']}>Exportar CSV</a>" if urls.get("export") else ""
    bar = (f"<form class=panel__bar method=get action={urls['list']}><input class=grow type=search name=q value='{e(q)}' "
           "placeholder='Buscar por nome, palavra ou post' aria-label=Buscar>"
           f"<select name=estado aria-label=Estado><option value=''>Todas</option><option value=ativas{sel('ativas')}>Ativas</option>"
           f"<option value=pausadas{sel('pausadas')}>Pausadas</option></select><button class=sm>Filtrar</button>{export}"
           f"<a class='btn sm solid' href={urls['new']}>Nova campanha</a></form>")
    if rows:
        body = (f"<div class=tablewrap><table><tr><th>Nome</th><th>Post</th><th>Palavra</th><th>Estado</th><th class=num>Coment.</th>"
                f"<th class=num>DMs</th><th class=num>Entreg.</th><th></th></tr>{rows}</table></div>")
    else:
        body = ("<p class=empty>Nenhuma campanha com esses filtros.</p>" if camps else
                "<p class=empty>Nenhuma campanha ainda. Toque em <b>Nova campanha</b> para criar a primeira.</p>")
    err = f"<p class=err>{e(msg)}</p>" if msg else ""
    return f"{err}<section class=panel>{bar}{body}<div class=panel__foot>{len(shown)} de {len(camps)} campanha(s)</div></section>"


def form_page(st, t, *, urls: dict, msg: str = "", values: dict | None = None, edit: bool = False, hidden: str = "") -> str:
    """Padrão Form: um formulário só, em duas colunas, com o quadro "o que a pessoa vive" ao lado."""
    e = ui.e
    v = values or {}
    acc = st.db.get_account(t.id)
    posts, note = [], ""
    reg = getattr(st, "registry", None)
    if not edit and acc is not None and acc.status == "ok" and reg is not None and getattr(st.settings, "connect_enabled", False):
        client = reg.meta_for(acc)
        try:
            posts = client.list_media() if client is not None else []
        except Exception as exc:  # noqa: BLE001 - qualquer falha da Meta vira aviso, nunca erro 500
            log.warning("lista de posts do cliente %s falhou: %s", t.id, type(exc).__name__)
        if not posts:
            note = "<p class=note>Não consegui listar os posts agora. Cole o número do post no campo abaixo.</p>"
    if edit:
        pick = (f"<input type=hidden name=media_id value={e(v.get('media_id', ''))}><input type=hidden name=edit value=1>"
                f"<p class=note>Post <b>{e(v.get('media_id', ''))}</b>. Para mudar de post, use Duplicar.</p>")
    elif posts:
        options = "".join(f"<option value={e(p['id'])}>{e(p['timestamp'])} · {e(p['caption'] or p['type'])}</option>" for p in posts)
        pick = f"<label>Post<select name=media_id required>{options}</select></label>"
    else:
        pick = "<label>Número do post<input name=media_id inputmode=numeric pattern=[0-9]{5,25} required></label>"
    gate = " checked" if v.get("gate", True) else ""
    err = f"<p class=err>{e(msg)}</p>" if msg else ""
    return (f"{err}<div class=split><section class=card><form class=form method=post action={urls['save']}>{hidden}{note}{pick}"
            f"<div class=cols><label>Nome<small>Só para você se achar.</small><input name=name maxlength=60 value='{e(v.get('name', ''))}'></label>"
            f"<label>Palavra-chave<small>Maiúsculas e acentos não importam.</small><input name=keyword maxlength=40 required value='{e(v.get('keyword', ''))}'></label></div>"
            f"<label>Resposta pública no comentário<input name=public_reply maxlength=300 placeholder='Te mandei na DM ✅' value='{e(v.get('public_reply', ''))}'></label>"
            f"<label>Mensagem entregue<textarea name=message maxlength=3000>{e(v.get('message', ''))}</textarea></label>"
            f"<label>Links, um por linha<small>Formato: Título: https://…</small><textarea name=links maxlength=2000>{e(v.get('links', ''))}</textarea></label>"
            f"<label class=check><input type=checkbox name=gate{gate}>Só entrega para quem segue a conta</label>"
            f"<div class=actions><button class=solid>Salvar campanha</button><a class=btn href={urls['list']}>Voltar</a></div></form></section>"
            "<aside class=how><h2>O que a pessoa vive</h2><ol>"
            "<li><b>Comenta a palavra</b> no post escolhido.</li>"
            "<li>O bot responde o comentário e manda uma <b>DM com um botão</b>.</li>"
            "<li>Ao tocar, o bot confere se ela <b>segue a conta</b>.</li>"
            "<li>Quem segue recebe a mensagem e os links. Quem não segue recebe o pedido de follow.</li>"
            "<li>Ninguém recebe duas vezes no mesmo post.</li></ol></aside></div>")
