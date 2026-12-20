"""Agenda abstrata. A real (Google Agenda) entra na etapa M3; aqui só o contrato e uma versão em memória
para testes e demonstração. As regras ficam NO CÓDIGO, não no modelo: expediente, grade de horários,
conflito e dono da reserva."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Protocol


@dataclass(frozen=True)
class Slot:
    id: str  # ISO "2026-12-21T15:00"
    start: datetime


@dataclass(frozen=True)
class Booking:
    id: str
    start: datetime


class CalendarError(Exception):
    """Falha esperada (horário ocupado, reserva de outra pessoa...). A mensagem pode ir ao agente."""


class Calendar(Protocol):
    def free_slots(self, day: date) -> list[Slot]: ...
    def book(self, slot_id: str, name: str, contact: str) -> Booking: ...
    def cancel(self, booking_id: str, contact: str) -> None: ...


@dataclass
class InMemoryCalendar:
    open_hour: int = 9
    close_hour: int = 18
    step_minutes: int = 60
    max_days_ahead: int = 30
    now: datetime = field(default_factory=datetime.now)
    _bookings: dict = field(default_factory=dict)  # booking_id -> (slot_id, name, contact)

    def _grid(self, day: date) -> list[Slot]:
        if day.weekday() >= 5:  # sem expediente no fim de semana
            return []
        t = datetime.combine(day, datetime.min.time()).replace(hour=self.open_hour)
        end = t.replace(hour=self.close_hour)
        out = []
        while t < end:
            out.append(Slot(t.strftime("%Y-%m-%dT%H:%M"), t))
            t += timedelta(minutes=self.step_minutes)
        return out

    def _taken(self) -> set[str]:
        return {v[0] for v in self._bookings.values()}

    def free_slots(self, day: date) -> list[Slot]:
        if not (self.now.date() <= day <= self.now.date() + timedelta(days=self.max_days_ahead)):
            return []
        return [s for s in self._grid(day) if s.start > self.now and s.id not in self._taken()]

    def book(self, slot_id: str, name: str, contact: str) -> Booking:
        try:
            day = datetime.strptime(slot_id, "%Y-%m-%dT%H:%M").date()
        except ValueError as exc:
            raise CalendarError("horário inválido") from exc
        slot = next((s for s in self.free_slots(day) if s.id == slot_id), None)
        if slot is None:  # fora da grade, fora do expediente, no passado ou já ocupado
            raise CalendarError("horário indisponível")
        booking_id = f"bk{len(self._bookings) + 1}-{slot_id}"
        self._bookings[booking_id] = (slot_id, name, contact)
        return Booking(booking_id, slot.start)

    def cancel(self, booking_id: str, contact: str) -> None:
        entry = self._bookings.get(booking_id)
        if entry is None or entry[2] != contact:  # a mesma resposta nos dois casos: não revela reservas alheias
            raise CalendarError("reserva não encontrada")
        del self._bookings[booking_id]
