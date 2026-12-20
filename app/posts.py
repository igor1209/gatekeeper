"""Configuração por post: palavra-chave, textos, links e (opcional) trava de seguidores."""
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlparse

import yaml


def _chunks(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


@dataclass(frozen=True)
class PostConfig:
    name: str
    media_id: str
    keyword: str
    public_reply: str
    links: list[str] = field(default_factory=list)  # "Título: https://..."
    # modo simples (gate=False): uma DM de texto com os links
    dm_text: str = ""
    # modo com trava de seguidores (gate=True)
    gate: bool = False
    account: str = ""  # @ da conta que a pessoa precisa seguir
    gate_text: str = "Opa! Vi seu comentário 👀\n\nToque no botão abaixo que eu libero o material pra você."
    gate_button: str = "➡️ CLICA AQUI ⬅️"
    follow_text: str = 'Falta só uma coisa 👀\nPara liberar o material, segue @{account} no Instagram.\n\nDepois toque em "Já estou seguindo" no botão abaixo que eu libero na hora.'
    not_following_text: str = 'Ainda não vi o follow por aqui 👀\nSegue @{account} e toque em "Já estou seguindo" de novo.'
    follow_check_button: str = "➡️ Já estou seguindo"
    follow_button: str = "➡️ Seguir @{account}"
    links_text: str = "Tá na mão! Aqui estão os links ⬇️"
    links_more_text: str = "E mais ⬇️"
    only_posts_after: str = ""  # ISO 8601 com fuso; só vale p/ posts publicados depois (use com media_id "*")
    final_message: str = ""  # texto final verbatim; se preenchido, substitui links_text + links
    active_until: str = ""  # ISO 8601 com fuso; depois disso novos comentários são ignorados
    paused: bool = False  # pausada pelo cliente ou operador: novos comentários são ignorados
    links_mode: str = "text"  # "text" = tudo em 1 mensagem; "buttons" = botões (máx. 3 por mensagem)

    def expired(self) -> bool:
        return bool(self.active_until) and datetime.now(UTC) > datetime.fromisoformat(self.active_until)

    def inactive(self) -> bool:
        return self.paused or self.expired()

    def render_dm(self) -> str:
        numbered = "\n".join(f"{i}. {link}" for i, link in enumerate(self.links, 1))
        return self.dm_text.format(links=numbered).strip()

    def fmt(self, text: str) -> str:
        return text.format(account=self.account)

    def follow_title(self) -> str:
        """Título do botão de seguir; @ longo estoura os 20 caracteres da Meta, então cai num texto fixo."""
        t = self.fmt(self.follow_button)
        return t if len(t) <= BUTTON_MAX else "➡️ Seguir a conta"

    def link_buttons(self) -> list[tuple[str, str]]:
        out = []
        for item in self.links:
            title, _, url = item.partition(": ")
            out.append((title.strip(), url.strip()))
        return out

    def link_groups(self) -> list[list[tuple[str, str]]]:
        return _chunks(self.link_buttons(), 3)  # máx. 3 botões por mensagem

    def links_plain_text(self) -> str:
        return "\n\n".join(f"➡️ {t}\n{u}" for t, u in self.link_buttons())

    def links_message(self) -> str:
        if self.final_message:
            return self.final_message.strip()
        return f"{self.links_text}\n\n{self.links_plain_text()}"


def split_message(text: str, limit: int = 900) -> list[str]:
    """Divide por parágrafos em blocos de até `limit` bytes (a Meta aceita texto de até 1000 bytes).
    shortcut: um parágrafo único maior que o limite não é quebrado; se ocorrer, dividir por linha."""
    chunks, cur = [], ""
    for block in text.split("\n\n"):
        nxt = f"{cur}\n\n{block}" if cur else block
        if cur and len(nxt.encode()) > limit:
            chunks.append(cur)
            cur = block
        else:
            cur = nxt
    chunks.append(cur)
    return chunks


_FORMATTED = ("dm_text", "follow_text", "not_following_text", "follow_button")  # passam por str.format
_LIMITS = {"public_reply": 300, "gate_text": 1000, "follow_text": 1000, "not_following_text": 1000, "links_text": 1000,
           "links_more_text": 1000, "dm_text": 1000, "final_message": 4000}  # bytes; a Meta aceita 1000 por mensagem
BUTTON_MAX = 20  # caracteres no título de um botão
_TEXT_FIELDS = tuple(_LIMITS) + ("gate_button", "follow_check_button", "follow_button")


def check_texts(cfg: PostConfig) -> None:
    """Texto de campanha vem de gente: só {account} e {links}, tamanhos da Meta, @ válido, datas com fuso."""
    if cfg.account and not re.fullmatch(r"[A-Za-z0-9._]{1,30}", cfg.account):
        raise ValueError(f"post {cfg.name}: @ da conta inválido")
    for name in _FORMATTED:
        try:
            getattr(cfg, name).format(account=cfg.account or "conta", links="x")
        except (KeyError, IndexError, ValueError, AttributeError):
            raise ValueError(f"post {cfg.name}: {name} só aceita os marcadores {{account}} e {{links}}") from None
    for name, cap in _LIMITS.items():
        if len(getattr(cfg, name).encode()) > cap:
            raise ValueError(f"post {cfg.name}: {name} passa de {cap} bytes")
    for name in ("gate_button", "follow_check_button"):
        if len(getattr(cfg, name)) > BUTTON_MAX:
            raise ValueError(f"post {cfg.name}: {name} passa de {BUTTON_MAX} caracteres")
    for name in ("only_posts_after", "active_until"):
        v = getattr(cfg, name)
        if v:
            try:
                ok = datetime.fromisoformat(v).tzinfo is not None
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(f"post {cfg.name}: {name} precisa de data ISO com fuso")


def check_urls(cfg: PostConfig, allowed: list[str]) -> None:
    """Todo link enviado precisa ser https e, se houver allowlist, de um domínio permitido."""
    every_text = " ".join(getattr(cfg, n) for n in _TEXT_FIELDS)
    urls = [u for _, u in cfg.link_buttons()] + re.findall(r"https?://\S+", every_text)
    for u in urls:
        p = urlparse(u)
        host = p.hostname or ""
        if p.scheme != "https" or (allowed and not any(host == d or host.endswith("." + d) for d in allowed)):
            raise ValueError(f"post {cfg.name}: link não permitido: {u}")


def load_posts(path: str) -> dict[str, PostConfig]:
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    allowed = [d.lower() for d in raw.get("allowed_domains", [])]
    posts: dict[str, PostConfig] = {}
    for item in raw.get("posts", []):
        item = dict(item)
        item["media_id"] = str(item["media_id"])
        item["links"] = list(item.get("links", []))
        cfg = PostConfig(**item)
        check_texts(cfg)
        check_urls(cfg, allowed)
        posts[cfg.media_id] = cfg
    return posts
