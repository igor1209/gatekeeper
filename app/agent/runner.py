"""Um turno de conversa numa sessão do Managed Agents: manda a mensagem, atende as chamadas de
ferramenta com o nosso código e devolve o texto do agente. Sem dependência direta do SDK: recebe o cliente
(`anthropic.Anthropic`) já pronto, o que permite testar com um falso."""
import logging
import time

from .tools import ToolHost

log = logging.getLogger("bot")
DENY = "Ninguém está disponível para aprovar esta chamada."


def _send(client, sid: str, event: dict) -> None:
    client.beta.sessions.events.send(session_id=sid, events=[event])


def _handle(client, sid: str, ev, host: ToolHost, answered: set, parts: list) -> str | None:
    """Trata um evento. Devolve o motivo de parada da vez (end_turn, budget_reached, ...) ou None."""
    t = ev.type
    if t == "agent.message":
        parts.extend(b.text for b in ev.content if getattr(b, "type", "") == "text")
    elif t == "agent.custom_tool_use" and ev.id not in answered:
        answered.add(ev.id)
        perm = getattr(ev, "evaluated_permission", "allow")
        if perm == "allow":
            text, is_error = host.call(ev.name, ev.input)
            _send(client, sid, {"type": "user.custom_tool_result", "custom_tool_use_id": ev.id,
                                "content": [{"type": "text", "text": text}], "is_error": is_error})
        elif perm == "ask":  # ninguém aprova nada aqui: nega
            _send(client, sid, {"type": "user.tool_confirmation", "tool_use_id": ev.id,
                                "result": "deny", "deny_message": DENY})
    elif t in ("agent.tool_use", "agent.mcp_tool_use") and ev.id not in answered:
        if getattr(ev, "evaluated_permission", "") == "ask":  # o agente não tem ferramentas embutidas; se aparecer, nega
            answered.add(ev.id)
            _send(client, sid, {"type": "user.tool_confirmation", "tool_use_id": ev.id,
                                "result": "deny", "deny_message": DENY})
    elif t == "session.status_idle":
        reason = ev.stop_reason.type
        return None if reason == "requires_action" else reason
    elif t == "session.status_terminated":
        return "terminated"
    return None


def _catch_up(client, sid: str, host: ToolHost, answered: set, parts: list) -> str | None:
    """Depois de uma queda do stream: relê o histórico e responde chamadas que ficaram sem resposta."""
    closed, calls, status = set(), {}, None
    for ev in client.beta.sessions.events.list(session_id=sid):
        if not getattr(ev, "processed_at", None):
            continue
        if ev.type == "user.custom_tool_result":
            closed.add(ev.custom_tool_use_id)
        elif ev.type == "agent.custom_tool_use":
            calls[ev.id] = ev
        elif ev.type == "session.status_idle":
            status = None if ev.stop_reason.type == "requires_action" else ev.stop_reason.type
        elif ev.type in ("session.status_running", "user.message"):
            status = None
    answered |= closed
    for ev in calls.values():
        if ev.id not in answered:
            _handle(client, sid, ev, host, answered, parts)
    return status


def run_turn(client, session_id: str, text: str, host: ToolHost, timeout: float = 90, reconnects: int = 3) -> tuple[str, str]:
    """Devolve (texto do agente, motivo da parada). Motivo 'end_turn' é o único que conta como sucesso."""
    deadline = time.monotonic() + timeout
    parts: list[str] = []
    answered: set[str] = set()
    sent, stop = False, None
    for attempt in range(reconnects + 1):
        try:
            with client.beta.sessions.events.stream(session_id=session_id) as stream:  # abre o stream antes de enviar
                if not sent:
                    _send(client, session_id, {"type": "user.message", "content": [{"type": "text", "text": text}]})
                    sent = True
                else:
                    stop = _catch_up(client, session_id, host, answered, parts)
                if not stop:
                    for ev in stream:
                        if time.monotonic() > deadline:
                            raise TimeoutError
                        stop = _handle(client, session_id, ev, host, answered, parts)
                        if stop:
                            break
            if stop:
                break
        except TimeoutError:
            try:
                _send(client, session_id, {"type": "user.interrupt"})
            except Exception as exc:  # noqa: BLE001 - melhor esforço
                log.warning("agente: interrupt falhou (%s)", type(exc).__name__)
            return "".join(parts), "timeout"
        except Exception as exc:  # noqa: BLE001 - queda de rede ou erro da API: tenta reconectar
            log.warning("agente: stream caiu (%s), tentativa %d", type(exc).__name__, attempt + 1)
            time.sleep(min(2**attempt, 5))
    return "".join(parts), stop or "stream_lost"
