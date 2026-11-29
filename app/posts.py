"""Configuração por post: palavra-chave, textos, links e (opcional) trava de seguidores."""
from dataclasses import dataclass, field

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
    links_mode: str = "text"  # "text" = tudo em 1 mensagem; "buttons" = botões (máx. 3 por mensagem)

    def render_dm(self) -> str:
        numbered = "\n".join(f"{i}. {link}" for i, link in enumerate(self.links, 1))
        return self.dm_text.format(links=numbered).strip()

    def fmt(self, text: str) -> str:
        return text.format(account=self.account)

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


def load_posts(path: str) -> dict[str, PostConfig]:
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    posts: dict[str, PostConfig] = {}
    for item in raw.get("posts", []):
        item = dict(item)
        item["media_id"] = str(item["media_id"])
        item["links"] = list(item.get("links", []))
        cfg = PostConfig(**item)
        posts[cfg.media_id] = cfg
    return posts
