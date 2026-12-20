"""Renovação dos tokens longos (60 dias) das contas dos clientes."""
import logging
import threading
import time
from datetime import UTC, datetime, timedelta

from . import meta

log = logging.getLogger("bot")

WINDOW = timedelta(days=10)  # renova o que vence em até 10 dias
LIFETIME = timedelta(days=60)
MIN_AGE = timedelta(hours=24)  # a Meta só renova token com 24 horas ou mais
EVERY_S = 6 * 3600


def refresh_due(st, now: datetime | None = None) -> dict:
    from app import vault  # criado pelo agente de segurança

    now = now or datetime.now(UTC)
    out = {"refreshed": 0, "failed": 0}
    if not st.settings.token_enc_key:
        return out
    key = vault.load_key(st.settings.token_enc_key)
    for acc in st.db.accounts_to_refresh((now + WINDOW).replace(microsecond=0).isoformat()):
        try:
            if now - (datetime.fromisoformat(acc.expires_at) - LIFETIME) < MIN_AGE:
                continue  # token novo demais
            aad = vault.aad_for(acc.tenant_id, acc.ig_id)
            tok = meta.refresh_token(st.settings, vault.decrypt(key, acc.token_enc, aad))
            exp = (now + timedelta(seconds=tok.expires_in)).replace(microsecond=0).isoformat()
            st.db.update_token(acc.tenant_id, vault.encrypt(key, tok.access_token, aad), exp)
            out["refreshed"] += 1
            registry = getattr(st, "registry", None)
            if registry is not None:
                registry.invalidate(acc.tenant_id)
        except meta.MetaError as exc:
            out["failed"] += 1
            if exc.code in meta.INVALID_TOKEN_CODES:  # token morto: o cliente precisa reconectar
                st.db.set_account_status(acc.tenant_id, "reconnect")
                log.warning("token do cliente %s inválido: marcado para reconectar", acc.tenant_id)
            else:  # rede ou erro passageiro: tenta na próxima volta
                log.warning("renovação falhou para %s (%s)", acc.tenant_id, type(exc).__name__)
        except Exception as exc:  # noqa: BLE001 - uma conta ruim não pode travar as outras
            out["failed"] += 1
            log.error("renovação falhou para %s (%s)", acc.tenant_id, type(exc).__name__)
    return out


def start_refresh_thread(st) -> None:
    def loop():
        while True:
            try:
                r = refresh_due(st)
                if r["refreshed"] or r["failed"]:
                    log.info("renovação de tokens: %s", r)
            except Exception as exc:  # noqa: BLE001 - nunca derruba o app
                log.error("renovação: erro inesperado (%s)", type(exc).__name__)
            time.sleep(EVERY_S)

    threading.Thread(target=loop, name="token-refresh", daemon=True).start()
