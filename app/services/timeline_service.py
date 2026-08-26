from datetime import UTC, date, datetime, time, timedelta

from app.models import Case


class TimelineService:
    """Provides a case timeline, always bounded by an inclusive cutoff date."""

    def _timestamp(self, value: date | datetime) -> datetime:
        return value if isinstance(value, datetime) else datetime.combine(value, time.min)

    def _cutoff_date(self, cutoff: date | datetime) -> date:
        return cutoff.date() if isinstance(cutoff, datetime) else cutoff

    def _cutoff_datetime(self, cutoff: date | datetime) -> datetime:
        if isinstance(cutoff, datetime):
            return cutoff.astimezone(UTC).replace(tzinfo=None) if cutoff.tzinfo else cutoff
        return datetime.combine(cutoff, time.max)

    def events_until(self, case: Case, cutoff: date | datetime) -> list[dict]:
        cutoff_date = self._cutoff_date(cutoff)
        cutoff_datetime = self._cutoff_datetime(cutoff)
        items: list[dict] = []
        for record in case.daily_followups:
            if record.fecha <= cutoff_date:
                items.append({
                    "timestamp": self._timestamp(record.fecha),
                    "type": "daily_followup",
                    "id": record.id_registro_diario,
                    "record": record,
                })
        for record in case.sessions:
            if record.fecha_sesion <= cutoff_date:
                items.append({
                    "timestamp": self._timestamp(record.fecha_sesion),
                    "type": "professional_session",
                    "id": record.id_sesion,
                    "record": record,
                })
        for record in case.dysregulation_events:
            if record.fecha_hora <= cutoff_datetime:
                items.append({
                    "timestamp": record.fecha_hora,
                    "type": "dysregulation_event",
                    "id": record.id_evento,
                    "record": record,
                })
        return sorted(items, key=lambda item: (item["timestamp"], item["type"], item["id"]))

    def daily_window(self, case: Case, cutoff: date | datetime, days: int) -> list:
        cutoff = self._cutoff_date(cutoff)
        start = cutoff - timedelta(days=days - 1)
        return sorted(
            [x for x in case.daily_followups if start <= x.fecha <= cutoff],
            key=lambda x: (x.fecha, x.id_registro_diario),
        )

    def latest(self, records: list, attribute: str, cutoff: date | datetime):
        cutoff = self._cutoff_date(cutoff)
        eligible = [x for x in records if getattr(x, attribute) <= cutoff]
        return max(eligible, key=lambda x: (getattr(x, attribute), getattr(x, "id", ""))) if eligible else None

    def latest_daily(self, case: Case, cutoff: date | datetime):
        return self.latest(case.daily_followups, "fecha", cutoff)

    def latest_session(self, case: Case, cutoff: date | datetime):
        return self.latest(case.sessions, "fecha_sesion", cutoff)

    def dysregulations_until(self, case: Case, cutoff: date | datetime) -> list:
        cutoff_datetime = self._cutoff_datetime(cutoff)
        return sorted(
            [x for x in case.dysregulation_events if x.fecha_hora <= cutoff_datetime],
            key=lambda x: (x.fecha_hora, x.id_evento),
        )
