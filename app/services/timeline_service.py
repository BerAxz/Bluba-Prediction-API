from datetime import date, datetime, time, timedelta

from app.models import Case


class TimelineService:
    """Provides a case timeline, always bounded by an inclusive cutoff date."""

    def _timestamp(self, value: date | datetime) -> datetime:
        return value if isinstance(value, datetime) else datetime.combine(value, time.min)

    def events_until(self, case: Case, cutoff: date) -> list[dict]:
        items: list[dict] = []
        for record in case.daily_followups:
            if record.fecha <= cutoff:
                items.append({
                    "timestamp": self._timestamp(record.fecha),
                    "type": "daily_followup",
                    "id": record.id_registro_diario,
                    "record": record,
                })
        for record in case.sessions:
            if record.fecha_sesion <= cutoff:
                items.append({
                    "timestamp": self._timestamp(record.fecha_sesion),
                    "type": "professional_session",
                    "id": record.id_sesion,
                    "record": record,
                })
        for record in case.dysregulation_events:
            if record.fecha_hora.date() <= cutoff:
                items.append({
                    "timestamp": record.fecha_hora,
                    "type": "dysregulation_event",
                    "id": record.id_evento,
                    "record": record,
                })
        return sorted(items, key=lambda item: (item["timestamp"], item["type"], item["id"]))

    def daily_window(self, case: Case, cutoff: date, days: int) -> list:
        start = cutoff - timedelta(days=days - 1)
        return sorted(
            [x for x in case.daily_followups if start <= x.fecha <= cutoff],
            key=lambda x: (x.fecha, x.id_registro_diario),
        )

    def latest(self, records: list, attribute: str, cutoff: date):
        eligible = [x for x in records if getattr(x, attribute) <= cutoff]
        return max(eligible, key=lambda x: (getattr(x, attribute), getattr(x, "id", ""))) if eligible else None

    def latest_daily(self, case: Case, cutoff: date):
        return self.latest(case.daily_followups, "fecha", cutoff)

    def latest_session(self, case: Case, cutoff: date):
        return self.latest(case.sessions, "fecha_sesion", cutoff)

    def dysregulations_until(self, case: Case, cutoff: date) -> list:
        return sorted(
            [x for x in case.dysregulation_events if x.fecha_hora.date() <= cutoff],
            key=lambda x: (x.fecha_hora, x.id_evento),
        )
