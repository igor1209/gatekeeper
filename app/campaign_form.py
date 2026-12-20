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


def block(st, t, *, msg: str, save_url: str, delete_url: str, back_url: str, hidden: str = "") -> str:
    """Tabela de campanhas + formulário de nova campanha + quadro explicativo. `hidden` leva campos fixos do formulário."""
    e = ui.e
    acc = st.db.get_account(t.id)
    rows = "".join(
        f"<tr><td><b>{e(c.name)}</b></td><td><small>{e(m)}</small></td><td>{e(c.keyword)}</td>"
        f"<td><span class='chip {'on' if c.gate else 'soft'}'>{'com trava' if c.gate else 'sem trava'}</span></td>"
        f"<td><form method=post action={delete_url}>{hidden}<input type=hidden name=media_id value={e(m)}>"
        f"<button class=danger>Apagar</button></form></td></tr>" for m, c in st.db.campaigns(t.id).items())
    table = (f"<div class=tablewrap><table><tr><th>Nome</th><th>Post</th><th>Palavra</th><th>Trava</th><th></th></tr>{rows}</table></div>"
             if rows else "<p class=empty>Nenhuma campanha ainda. Crie a primeira ao lado.</p>")
    posts, note = [], ""
    reg = getattr(st, "registry", None)
    if acc is not None and acc.status == "ok" and reg is not None and getattr(st.settings, "connect_enabled", False):
        client = reg.meta_for(acc)
        try:
            posts = client.list_media() if client is not None else []
        except Exception as exc:  # noqa: BLE001 - qualquer falha da Meta vira aviso, nunca erro 500
            log.warning("lista de posts do cliente %s falhou: %s", t.id, type(exc).__name__)
        if not posts:
            note = "<p class=note>Não consegui listar os posts agora. Cole o número do post no campo abaixo.</p>"
    if posts:
        options = "".join(f"<option value={e(p['id'])}>{e(p['timestamp'])} · {e(p['caption'] or p['type'])}</option>" for p in posts)
        pick = f"<label>Post<select name=media_id required>{options}</select></label>"
    else:
        pick = "<label>Número do post<input name=media_id inputmode=numeric pattern=[0-9]{5,25} required></label>"
    err = f"<p class=err>{e(msg)}</p>" if msg else ""
    return (f"{err}<section class=card><h2>Campanhas ativas</h2>{table}</section>"
            f"<div class=split><section class=card><h2>Nova campanha</h2>{note}<form class=form method=post action={save_url}>"
            f"{hidden}{pick}"
            "<label>Nome<small>Só para você se achar. Se ficar vazio, usa a palavra-chave.</small><input name=name maxlength=60></label>"
            "<label>Palavra-chave<small>Maiúsculas e acentos não importam.</small><input name=keyword maxlength=40 required></label>"
            "<label>Resposta pública no comentário<input name=public_reply maxlength=300 placeholder='Te mandei na DM ✅'></label>"
            "<label>Mensagem entregue<textarea name=message maxlength=3000></textarea></label>"
            "<label>Links, um por linha<small>Formato: Título: https://…</small><textarea name=links maxlength=2000></textarea></label>"
            "<label class=check><input type=checkbox name=gate checked>Só entrega para quem segue a conta</label>"
            f"<div class=actions><button class=solid>Salvar campanha</button><a class=btn href={back_url}>Voltar</a></div></form></section>"
            "<aside class=how><h2>O que a pessoa vive</h2><ol>"
            "<li><b>Comenta a palavra</b> no post escolhido.</li>"
            "<li>O bot responde o comentário e manda uma <b>DM com um botão</b>.</li>"
            "<li>Ao tocar, o bot confere se ela <b>segue a conta</b>.</li>"
            "<li>Quem segue recebe a mensagem e os links. Quem não segue recebe o pedido de follow.</li>"
            "<li>Ninguém recebe duas vezes no mesmo post.</li></ol></aside></div>")
