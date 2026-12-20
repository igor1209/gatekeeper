"""Formulário de campanha, igual no painel do operador e no do cliente (validação e HTML num lugar só)."""
import logging
import re
from types import SimpleNamespace

from . import admin_ui as ui
from .db import DEFAULT_TENANT
from .ui_text import clean

log = logging.getLogger("bot")

MEDIA = re.compile(r"\d{5,25}")
HANDLE = re.compile(r"[A-Za-z0-9._]{1,30}")
BUTTON_MAX = 20
# campo do formulário -> (rótulo, limite em bytes, dica)
TEXT_FIELDS = {
    "gate_text": ("Primeira mensagem (com o botão)", 600, ""),
    "gate_button": ("Texto do botão", 0, "Até 20 caracteres."),
    "follow_text": ("Pedido para seguir", 600, "Use {account} para o @ da conta."),
    "not_following_text": ("Quando ainda não seguiu", 600, "Use {account} para o @ da conta."),
    "follow_check_button": ("Botão «já segui»", 0, "Até 20 caracteres."),
    "follow_button": ("Botão «seguir»", 0, "Use {account}. Se passar de 20 caracteres, vira «Seguir a conta»."),
}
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
    until = (form.get("active_until") or "").strip()
    if until and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
        raise ValueError("Data de encerramento inválida.")
    cfg = {"name": clean(form.get("name", ""), MAX_NAME) or keyword, "keyword": keyword, "links": lines,
           "public_reply": clean(form.get("public_reply", ""), 300) or "Te mandei na DM ✅", "gate": form.get("gate") == "on"}
    if until:
        cfg["active_until"] = f"{until}T23:59:59-03:00"  # fim do dia, horário de Brasília
    if cfg["gate"]:
        for key, (label, cap, _hint) in TEXT_FIELDS.items():
            raw = (form.get(key) or "").replace("\r", "").strip()
            if not raw:
                continue  # vazio = usa o texto padrão
            if "{" in raw.replace("{account}", "") or "}" in raw.replace("{account}", ""):
                raise ValueError(f"«{label}»: só pode usar {{account}} entre chaves.")
            if cap and len(raw.encode()) > cap:
                raise ValueError(f"«{label}» passa de {cap} caracteres.")
            if not cap and len(raw) > BUTTON_MAX:
                raise ValueError(f"«{label}» passa de {BUTTON_MAX} caracteres.")
            cfg[key] = raw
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
    account = st.db.get_account(tenant_id)
    if account is None and tenant_id == DEFAULT_TENANT:  # conta própria: o @ vem do formulário (não há token de cliente)
        handle = (form.get("account") or "").strip().lstrip("@")
        account = SimpleNamespace(username=handle) if HANDLE.fullmatch(handle) else None
    st.db.save_campaign(tenant_id, media_id, campaign_config(form, account))


def _defaults() -> dict:
    from .posts import PostConfig
    return {k: PostConfig.__dataclass_fields__[k].default for k in (*TEXT_FIELDS, "gate_text")}


_DEFAULTS = _defaults()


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
            "links": "\n".join(cfg.links), "gate": cfg.gate, "account": cfg.account,
            "active_until": cfg.active_until[:10],
            **{k: getattr(cfg, k) for k in TEXT_FIELDS if getattr(cfg, k) != _DEFAULTS[k]}}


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
            f"<tr class='{'paused' if c.paused else ''}'><td class=nm><a class=name href='{urls['new']}{sep}editar={e(m)}'>{e(c.name)}</a>"
            f"<small>Post {e(m)}</small></td><td data-l=Palavra>{e(c.keyword)}</td>"
            f"<td class=st data-l=Estado><span class='chip {'soft' if c.paused else 'on'}'>{'pausada' if c.paused else 'ativa'}</span> "
            f"<span class='chip soft'>{'com trava' if c.gate else 'sem trava'}</span></td>"
            f"<td class=num data-l=Comentários>{n[0]}</td><td class=num data-l=DMs>{n[1]}</td><td class=num data-l=Entregues>{n[2]}</td>"
            f"<td class=act><form method=post action={urls['pause']}>{hidden}<input type=hidden name=media_id value={e(m)}>"
            f"<input type=hidden name=paused value={flip}><button class=sm>{lab}</button></form>"
            f"<details class=more><summary class='btn sm'>Mais</summary><div class=menu>"
            f"<a class='btn sm' href='{urls['new']}{sep}duplicar={e(m)}'>Duplicar</a>"
            f"<form method=post action={urls['delete']}>{hidden}<input type=hidden name=media_id value={e(m)}>"
            f"<button class='sm danger'>Apagar</button></form></div></details></td></tr>")
    sel = lambda v: " selected" if estado == v else ""
    export = f"<a class='btn sm' href={urls['export']}>Exportar CSV</a>" if urls.get("export") else ""
    bar = (f"<form class=panel__bar method=get action={urls['list']}><input class=grow type=search name=q value='{e(q)}' "
           "placeholder='Buscar por nome, palavra ou post' aria-label=Buscar>"
           f"<select name=estado aria-label=Estado><option value=''>Todas</option><option value=ativas{sel('ativas')}>Ativas</option>"
           f"<option value=pausadas{sel('pausadas')}>Pausadas</option></select><button class=sm>Filtrar</button>{export}"
           f"<a class='btn sm solid' href={urls['new']}>Nova campanha</a></form>")
    if rows:
        body = (f"<div class=tablewrap><table><tr class=hd><th>Campanha</th><th>Palavra</th><th>Estado</th><th class=num>Coment.</th>"
                f"<th class=num>DMs</th><th class=num>Entreg.</th><th></th></tr>{rows}</table></div>")
    else:
        body = ("<p class=empty>Nenhuma campanha com esses filtros.</p>" if camps else
                "<p class=empty>Nenhuma campanha ainda. Toque em <b>Nova campanha</b> para criar a primeira.</p>")
    err = f"<p class=err>{e(msg)}</p>" if msg else ""
    return f"{err}<section class=panel>{bar}{body}<div class=panel__foot>{len(shown)} de {len(camps)} campanha(s)</div></section>"


_TYPES = {"CAROUSEL_ALBUM": "Carrossel", "VIDEO": "Vídeo", "IMAGE": "Imagem"}


def _recent_posts(st, t, acc) -> list[dict]:
    """Últimos posts da conta do cliente (ou da conta própria). Qualquer falha da Meta vira lista vazia, nunca erro 500."""
    reg = getattr(st, "registry", None)
    try:
        if acc is not None:
            if acc.status != "ok" or reg is None or not getattr(st.settings, "connect_enabled", False):
                return []
            client = reg.meta_for(acc)
        elif t.id == DEFAULT_TENANT:
            client = getattr(st, "meta", None)
        else:
            return []
        return client.list_media() if client is not None else []
    except Exception as exc:  # noqa: BLE001
        log.warning("lista de posts do cliente %s falhou: %s", t.id, type(exc).__name__)
        return []


def post_picker(posts: list[dict], used: set) -> str:
    """Grade de posts para escolher com um clique. Radio de verdade, então funciona sem JavaScript e pelo teclado."""
    e = ui.e
    cards = ""
    for p in posts:
        busy = p["id"] in used
        kind = _TYPES.get(p.get("type", ""), "Post")
        img = (f"<img src='{e(p['thumb'])}' alt='' loading=lazy decoding=async referrerpolicy=no-referrer>" if p.get("thumb")
               else f"<span class=nothumb>{e(kind)}</span>")
        tag = "<i class=chip-used>já tem campanha</i>" if busy else ""
        cards += (f"<label class='pcard{' used' if busy else ''}'><input type=radio name=media_id value={e(p['id'])} required"
                  f"{' disabled' if busy else ''}><span class=pbox><span class=pimg>{img}</span>"
                  f"<b>{e(p['timestamp'])} · {e(kind)}</b><small>{e(p['caption'] or 'Sem legenda')}</small>{tag}</span></label>")
    return ("<fieldset class=picker><legend>Escolha o post<small>Clique no post que vai receber a automação.</small></legend>"
            f"<div class=pgrid>{cards}</div></fieldset>")


def form_page(st, t, *, urls: dict, msg: str = "", values: dict | None = None, edit: bool = False, hidden: str = "") -> str:
    """Padrão Form: um formulário só, em duas colunas, com o quadro "o que a pessoa vive" ao lado."""
    e = ui.e
    v = values or {}
    acc = st.db.get_account(t.id)
    posts, note = [], ""
    if not edit:
        posts = _recent_posts(st, t, acc)
        if not posts:
            note = "<p class=note>Não consegui listar os posts agora. Cole o número do post no campo abaixo.</p>"
    if edit:
        pick = (f"<input type=hidden name=media_id value={e(v.get('media_id', ''))}><input type=hidden name=edit value=1>"
                f"<p class=note>Post <b>{e(v.get('media_id', ''))}</b>. Para mudar de post, use Duplicar.</p>")
    elif posts:
        used = set(st.all_posts()) if t.id == DEFAULT_TENANT and hasattr(st, "all_posts") else set(st.db.campaigns(t.id))
        pick = post_picker(posts, used)
    else:
        pick = "<label>Número do post<input name=media_id inputmode=numeric pattern=[0-9]{5,25} required></label>"
    gate_on = bool(v.get("gate", True))
    gate = " checked" if gate_on else ""
    err = f"<p class=err>{e(msg)}</p>" if msg else ""
    own_handle = ""
    if t.id == DEFAULT_TENANT and acc is None:  # conta própria: o @ que a pessoa precisa seguir
        own_handle = (f"<label>@ da sua conta<small>Para a trava de seguidores.</small>"
                      f"<input name=account maxlength=31 value='{e(v.get('account', ''))}' placeholder=sua_conta></label>")
    adv_open = " open" if any(v.get(k) for k in TEXT_FIELDS) or v.get("active_until") else ""
    adv = ""
    for key, (label, cap, hint) in TEXT_FIELDS.items():
        shown = e(v.get(key) or "")
        ph = e(_DEFAULTS[key])
        tip = f"<small>{e(hint)}</small>" if hint else ""
        if cap:
            adv += f"<label>{label}{tip}<textarea name={key} maxlength={cap} placeholder='{ph}'>{shown}</textarea></label>"
        else:
            adv += f"<label>{label}{tip}<input name={key} maxlength={BUTTON_MAX} value='{shown}' placeholder='{ph}'></label>"
    adv += (f"<label>Encerrar a campanha em<small>Depois desse dia, novos comentários são ignorados. Vazio = sem fim.</small>"
            f"<input type=date name=active_until value='{e(v.get('active_until', ''))}'></label>")
    return (f"{err}<div class=split><section class=card><form class=form method=post action={urls['save']}>{hidden}{note}{pick}"
            f"<div class=cols><label>Nome<small>Só para você se achar.</small><input name=name maxlength=60 value='{e(v.get('name', ''))}'></label>"
            f"<label>Palavra-chave<small>Maiúsculas e acentos não importam.</small><input name=keyword maxlength=40 required value='{e(v.get('keyword', ''))}'></label></div>"
            f"<label>Resposta pública no comentário<input name=public_reply maxlength=300 placeholder='Te mandei na DM ✅' value='{e(v.get('public_reply', ''))}'></label>"
            f"<label>Mensagem entregue<textarea name=message maxlength=3000>{e(v.get('message', ''))}</textarea></label>"
            f"<label>Links, um por linha<small>Formato: Título: https://…</small><textarea name=links maxlength=2000>{e(v.get('links', ''))}</textarea></label>"
            f"<label class=check><input type=checkbox name=gate{gate}>Só entrega para quem segue a conta</label>{own_handle}"
            f"<details class=adv{adv_open}><summary>Textos da conversa e encerramento (opcional)</summary><div class=form>{adv}</div></details>"
            f"<div class=actions><button class=solid>Salvar campanha</button><a class=btn href={urls['list']}>Voltar</a></div></form></section>"
            f"<aside class='card preview'><h2>Prévia da conversa</h2><p class=note>Atualiza ao salvar.</p>{preview(v, acc, gate_on)}</aside></div>")


def preview(v: dict, acc, gate_on: bool) -> str:
    """Conversa como a pessoa vai ver, montada com os textos salvos ou os padrões."""
    e = ui.e
    handle = (acc.username if acc is not None and getattr(acc, "username", "") else v.get("account") or "sua_conta")

    def pick(key: str) -> str:
        return (v.get(key) or _DEFAULTS[key]).replace("{account}", handle)

    def bubble(who: str, text: str, *, me: bool = False, button: str = "") -> str:
        btn = "".join(f"<span class=bt>{e(b)}</span>" for b in button.split("\n") if b)
        return f"<div class='b{' me' if me else ''}'><small>{who}</small>{e(text)}{btn}</div>"

    links = [ln.partition(": ")[0] for ln in (v.get("links") or "").splitlines() if ln.strip()]
    kw = v.get("keyword") or "palavra"
    msg = (v.get("message") or "").strip() or "Sua mensagem aparece aqui."
    out = bubble("Pessoa, no post", kw, me=True) + bubble("Você, no comentário", v.get("public_reply") or "Te mandei na DM ✅")
    if gate_on:
        out += bubble("Bot, na DM", pick("gate_text"), button=pick("gate_button"))
        out += bubble("Quem ainda não segue", pick("follow_text"), button=f"{pick('follow_check_button')}\n{pick('follow_button')}")
        out += bubble("Quem segue", msg, button="\n".join(links))
    else:
        out += bubble("Bot, na DM", msg + ("\n\n" + "\n".join(f"➡️ {t}" for t in links) if links else ""))
    return f"<div class=chat>{out}</div>"
