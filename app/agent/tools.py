"""Ferramentas do agente: lista fixa, entrada validada no servidor, confirmação escrita pelo código."""
import re
from dataclasses import dataclass, field
from datetime import date

from .calendar import Calendar, CalendarError

TOOL_SCHEMAS = [
    {"type": "custom", "name": "consultar_horarios", "permission_policy": {"type": "auto"},
     "description": "Lista os horários livres de um dia. Use antes de oferecer qualquer horário.",
     "input_schema": {"type": "object", "properties": {"data": {"type": "string", "description": "AAAA-MM-DD"}},
                      "required": ["data"], "additionalProperties": False}},
    {"type": "custom", "name": "reservar", "permission_policy": {"type": "auto"},
     "description": "Reserva um horário devolvido por consultar_horarios.",
     "input_schema": {"type": "object", "properties": {"horario_id": {"type": "string"}, "nome": {"type": "string"}},
                      "required": ["horario_id", "nome"], "additionalProperties": False}},
    {"type": "custom", "name": "cancelar", "permission_policy": {"type": "auto"},
     "description": "Cancela uma reserva feita nesta conversa.",
     "input_schema": {"type": "object", "properties": {"reserva_id": {"type": "string"}},
                      "required": ["reserva_id"], "additionalProperties": False}},
    {"type": "custom", "name": "atendimento_humano", "permission_policy": {"type": "auto"},
     "description": "Passa a conversa para uma pessoa. Use quando não souber ou o cliente pedir.",
     "input_schema": {"type": "object", "properties": {"motivo": {"type": "string"}},
                      "required": ["motivo"], "additionalProperties": False}},
]
TOOL_NAMES = {t["name"] for t in TOOL_SCHEMAS}
# nome de pessoa: só letras, até 5 palavras separadas por espaço, apóstrofo, hífen ou ponto; frases de ataque não passam
_NAME = re.compile(r"[^\W\d_]+(?:[ '.-][^\W\d_]+){0,4}\.?")
_ID = re.compile(r"[\w:.-]{1,64}")


@dataclass
class ToolHost:
    """Executa as ferramentas de UM contato. `confirmations` só recebe texto montado aqui, a partir do
    que a agenda devolveu; o modelo nunca escreve a confirmação."""
    calendar: Calendar
    contact: str  # HMAC do telefone
    confirmations: list[str] = field(default_factory=list)
    handoff: bool = False
    booking_failed: bool = False

    def call(self, name: str, args: dict) -> tuple[str, bool]:
        """Devolve (texto, is_error). Nunca levanta: erro vira resultado de ferramenta."""
        if name not in TOOL_NAMES or not isinstance(args, dict):
            return "ferramenta desconhecida", True
        try:
            return getattr(self, f"_{name}")(args), False
        except (CalendarError, ValueError) as exc:
            if name == "reservar":
                self.booking_failed = True
            return str(exc), True

    def _consultar_horarios(self, a: dict) -> str:
        day = date.fromisoformat(str(a.get("data", "")))  # ValueError -> erro de ferramenta
        slots = self.calendar.free_slots(day)
        # JSON: texto vindo da agenda é dado, não instrução
        import json
        return json.dumps({"horarios_livres": [{"id": s.id, "inicio": s.start.strftime("%H:%M")} for s in slots]})

    def _reservar(self, a: dict) -> str:
        nome, slot = str(a.get("nome", "")).strip(), str(a.get("horario_id", ""))
        if len(nome) > 40 or not _NAME.fullmatch(nome) or not _ID.fullmatch(slot):
            raise ValueError("nome ou horário inválido")
        b = self.calendar.book(slot, nome, self.contact)
        self.confirmations.append(f"✅ Agendado: {b.start:%d/%m às %H:%M}, em nome de {nome}. Código {b.id}.")
        return f"reservado; código {b.id}"

    def _cancelar(self, a: dict) -> str:
        rid = str(a.get("reserva_id", ""))
        if not _ID.fullmatch(rid):
            raise ValueError("código inválido")
        self.calendar.cancel(rid, self.contact)
        self.confirmations.append(f"✅ Reserva {rid} cancelada.")
        return "cancelada"

    def _atendimento_humano(self, a: dict) -> str:
        self.handoff = True  # o motivo não é guardado nem logado: pode conter dado pessoal
        return "ok; uma pessoa vai assumir"
