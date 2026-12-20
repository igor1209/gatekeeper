"""Roteamento por cliente: do ig_id do webhook ao contexto (cliente, API da Meta, campanhas)."""
import dataclasses
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .db import DEFAULT_TENANT
from .posts import PostConfig, check_texts, check_urls

log = logging.getLogger("bot")
CTX_TTL = 60  # segundos: campanhas e token em cache; invalidate() força a releitura

_FIELDS = {f.name for f in dataclasses.fields(PostConfig)}


def config_from_dict(media_id: str, d: dict) -> PostConfig:
    """Monta o PostConfig de uma campanha do banco. ValueError se faltar a palavra-chave ou o link for inválido."""
    item = {k: v for k, v in dict(d).items() if k in _FIELDS}
    item["media_id"] = str(media_id)
    item.setdefault("name", str(media_id))
    item.setdefault("public_reply", "")
    item["links"] = list(item.get("links") or [])
    if not str(item.get("keyword", "")).strip():
        raise ValueError("palavra-chave obrigatória")
    try:
        cfg = PostConfig(**item)
    except TypeError as exc:
        raise ValueError(str(exc)) from None
    check_texts(cfg)
    check_urls(cfg, [])  # só https; lista de domínios por cliente fica para depois
    return cfg


@dataclass
class TenantCtx:
    tenant_id: str
    ig_id: str
    meta: object
    posts: dict[str, PostConfig]
    paused: bool = False


def _default_meta(settings, ig_id: str, token: str):
    from .meta import MetaClient
    return MetaClient(settings, ig_id=ig_id, token=token)


class Registry:
    def __init__(self, st, meta_factory: Callable | None = None):
        self.st = st
        self._factory = meta_factory or _default_meta  # (settings, ig_id, token) -> cliente da Meta
        self._cache: dict[str, tuple[float, str, TenantCtx]] = {}
        self._lock = threading.Lock()

    def meta_for(self, acc):
        """Cliente da Meta com o token do cliente (decifrado só aqui), ou None se não der para ler."""
        try:
            from .vault import aad_for, decrypt, load_key
            token = decrypt(load_key(self.st.settings.token_enc_key), acc.token_enc, aad_for(acc.tenant_id, acc.ig_id))
        except Exception as exc:  # noqa: BLE001 - VaultError, módulo ausente ou chave ruim
            log.error("token do cliente %s ilegível: %s", acc.tenant_id, type(exc).__name__)
            return None
        return self._factory(self.st.settings, acc.ig_id, token)

    def invalidate(self, tenant_id: str) -> None:
        with self._lock:
            self._cache.pop(tenant_id, None)

    def _own(self) -> TenantCtx:
        t = self.st.db.get_tenant(DEFAULT_TENANT)  # sempre atual: os testes trocam st.posts/st.meta
        return TenantCtx(DEFAULT_TENANT, self.st.settings.ig_id, self.st.meta, self.st.all_posts(),
                         paused=bool(t and t.status == "paused"))

    def for_ig_id(self, ig_id: str) -> TenantCtx | None:
        s = self.st.settings
        if not ig_id or ig_id == s.ig_id:
            return self._own()
        if not s.connect_enabled:
            # Sem multi-cliente não existe outro cliente: tudo é "own", como antes (o id do entry
            # pode ser outro id da mesma conta). shortcut: com connect ligado, só o ig_id exato.
            return self._own()
        acc = self.st.db.get_account_by_ig(ig_id)
        if acc is None:
            log.info("ig_id desconhecido: evento ignorado")
            return None
        tenant = self.st.db.get_tenant(acc.tenant_id)
        if tenant is None or tenant.status != "active" or acc.status != "ok":
            log.info("cliente %s sem atendimento (pausado ou a reconectar)", acc.tenant_id)
            return None
        with self._lock:
            hit = self._cache.get(acc.tenant_id)
        if hit and hit[1] == acc.token_enc and time.monotonic() - hit[0] < CTX_TTL:
            return hit[2]
        try:
            from .vault import aad_for, decrypt, load_key
            token = decrypt(load_key(s.token_enc_key), acc.token_enc, aad_for(acc.tenant_id, acc.ig_id))
        except Exception as exc:  # noqa: BLE001 - VaultError, módulo ausente ou chave ruim: não atende
            log.error("token do cliente %s ilegível: %s", acc.tenant_id, type(exc).__name__)
            return None
        ctx = TenantCtx(acc.tenant_id, acc.ig_id, self._factory(s, acc.ig_id, token),
                        self.st.db.campaigns(acc.tenant_id))
        with self._lock:
            self._cache[acc.tenant_id] = (time.monotonic(), acc.token_enc, ctx)
        return ctx
