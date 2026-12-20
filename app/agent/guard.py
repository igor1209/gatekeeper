"""Validação da saída do agente antes de ir ao cliente. O texto do modelo nunca é confiável por si só."""
import re

from .tools import ToolHost

URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
CLAIM = re.compile(r"\b(agendad[oa]|reservad[oa]|marcad[oa]|confirmad[oa]|cancelad[oa])\b", re.IGNORECASE)
UNCONFIRMED = "Ainda não consegui confirmar isso na agenda. Quer que eu tente de novo ou prefere falar com uma pessoa?"
HANDOFF = "Uma pessoa vai continuar o atendimento por aqui."
MAX_LEN = 1000


def finalize(agent_text: str, host: ToolHost) -> str:
    """Remove links, barra confirmação que a agenda não fez e acrescenta as confirmações montadas pelo código."""
    text = URL.sub("[link removido]", agent_text.strip())
    if not host.confirmations and (host.booking_failed or CLAIM.search(text)):
        text = UNCONFIRMED  # o modelo disse que agendou, mas a agenda não registrou
    text = text[:MAX_LEN]
    if host.confirmations:
        text = (text + "\n\n" + "\n".join(host.confirmations)).strip()
    if host.handoff:
        text = (text + "\n\n" + HANDOFF).strip()
    return text
