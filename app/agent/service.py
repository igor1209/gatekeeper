"""Liga o WhatsApp ao agente: uma sessão por contato, tetos de uso, 'parar', aviso de automação e
apagamento das sessões antigas (LGPD: o histórico mora na Anthropic até alguém apagar)."""
import logging
import re
import threading
import unicodedata

from .guard import finalize
from .runner import run_turn
from .tools import ToolHost

log = logging.getLogger("bot")
NOTICE = ("Olá! Sou um assistente automático: tiro dúvidas e marco horários. "
          "Para falar com uma pessoa, é só pedir. Para encerrar, escreva *parar*.")
STOP_REPLY = "Atendimento automático encerrado e conversa apagada. Se precisar, é só escrever de novo."
LIMIT_REPLY = "Chegamos ao limite de mensagens de hoje. Uma pessoa continua com você em breve."
FALLBACK = "Desculpe, não consegui responder agora. Uma pessoa vai continuar o atendimento."

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(contact: str) -> threading.Lock:
    """Uma mensagem por vez por contato: evita reservar o mesmo horário duas vezes.
    shortcut: o dicionário nunca encolhe (um Lock por contato); trocar por LRU se passar de milhares."""
    with _locks_guard:
        return _locks.setdefault(contact, threading.Lock())


def _is_stop(text: str) -> bool:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.fullmatch(r"\W*parar\W*", plain) is not None


def delete_session(client, sid: str) -> bool:
    """True se a sessão não existe mais (apagada agora ou já inexistente)."""
    try:
        client.beta.sessions.delete(session_id=sid)
        return True
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "status_code", None) == 404:
            return True
        log.warning("agente: não consegui apagar sessão (%s)", type(exc).__name__)
        return False


def respond(st, wa_id: str, text: str) -> str:
    s, db, client = st.settings, st.db, st.agent
    contact = db.contact(wa_id)
    with _lock_for(contact):
        sid = db.get_session(contact)
        if _is_stop(text):
            if sid and not delete_session(client, sid):
                return FALLBACK  # não confirma apagamento que não aconteceu
            db.drop_session(contact)
            return STOP_REPLY
        if db.bump_usage(contact) > s.agent_max_msgs_per_day:
            return LIMIT_REPLY  # sem chamar o modelo
        new = sid is None
        if new:
            sid = client.beta.sessions.create(
                agent={"type": "agent", "id": s.agent_id},
                environment_id=s.agent_environment_id,
                async_tools={"type": "enabled"},
                budget={"type": "limit", "max_list_cost": {"amount": str(s.agent_model_budget_cents), "currency": "USD"}},
                metadata={"contact": contact},  # só o HMAC; permite achar sessões órfãs
            ).id
            db.set_session(contact, sid)
        host = ToolHost(st.calendar, contact)
        agent_text, stop = run_turn(client, sid, text, host)
        db.touch_session(contact)
        if stop != "end_turn":
            log.warning("agente: turno terminou com %s para %s", stop, db.tag(wa_id))
            reply = FALLBACK
        else:
            reply = finalize(agent_text, host) or FALLBACK
        return f"{NOTICE}\n\n{reply}" if new else reply


def cleanup_sessions(client, db, days: int) -> int:
    """Apaga na Anthropic as sessões sem uso há mais de `days` dias e o mapa local."""
    n = 0
    for contact, sid in db.stale_sessions(days):
        if delete_session(client, sid):
            db.drop_session(contact)
            n += 1
    return n


def start_cleanup_thread(st, every_seconds: int = 3600) -> threading.Thread:
    def loop():
        stop = threading.Event()
        while not stop.wait(every_seconds):
            try:
                cleanup_sessions(st.agent, st.db, st.settings.agent_session_days)
            except Exception as exc:  # noqa: BLE001
                log.warning("agente: limpeza falhou (%s)", type(exc).__name__)

    t = threading.Thread(target=loop, daemon=True, name="agent-cleanup")
    t.start()
    return t
