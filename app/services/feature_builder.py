from datetime import date, timedelta

from app.models import Case
from app.services.sensory_profile_service import MISSING, SensoryProfileService
from app.services.timeline_service import TimelineService


class FeatureBuilder:
    """Builds a point-in-time feature vector. All source selection is cutoff inclusive."""

    REGULATION_SCORE = {
        "excelente": 3,
        "estable con apoyo": 2,
        "desregulación frecuente": 1,
    }

    def __init__(self, timeline_service: TimelineService | None = None, sensory_profile_service: SensoryProfileService | None = None):
        self.timeline = timeline_service or TimelineService()
        self.sensory = sensory_profile_service or SensoryProfileService()

    def _categorical(self, value):
        return value if value not in (None, "") else MISSING

    def _set(self, features: dict, name: str, value):
        missing = value is None or value == MISSING
        features[name] = MISSING if missing and isinstance(value, str) else value
        features[f"{name}_is_missing"] = missing

    def _regulation_score(self, value: str) -> int | None:
        return self.REGULATION_SCORE.get(value.casefold()) if value else None

    def build(self, case: Case, cutoff: date) -> dict:
        visible_responses = {x.id for x in getattr(case, "adaptive_responses", []) if x.recorded_at.date() <= cutoff}
        daily_candidates = [x for x in case.daily_followups if x.fecha <= cutoff and (not x.adaptive_response_id or x.adaptive_response_id in visible_responses)]
        daily = max(daily_candidates, key=lambda x: (x.fecha, x.id_registro_diario), default=None)
        session = self.timeline.latest_session(case, cutoff)
        dysregulations = self.timeline.dysregulations_until(case, cutoff)
        features: dict = {}

        daily_values = {
            "sleep_quality_latest": daily.calidad_sueno if daily else None,
            "wake_state_latest": daily.modo_despertar if daily else None,
            "regulation_latest": daily.nivel_regulacion_general_dia if daily else None,
            "gastrointestinal_latest": daily.estado_gastrointestinal if daily else None,
            "medication_adherence_latest": daily.adherencia_medicacion if daily else None,
        }
        for name, value in daily_values.items():
            self._set(features, name, self._categorical(value))

        session_values = {
            "latest_session_initial_alert": session.nivel_alerta_inicial if session else None,
            "latest_session_final_alert": session.nivel_alerta_final if session else None,
        }
        for name, value in session_values.items():
            self._set(features, name, self._categorical(value))

        last_event = dysregulations[-1] if dysregulations else None
        self._set(features, "days_since_last_dysregulation", (cutoff - last_event.fecha_hora.date()).days if last_event else None)

        recent_events = [x for x in dysregulations if cutoff - timedelta(days=2) <= x.fecha_hora.date() <= cutoff]
        self._set(features, "dysregulations_last_3_days", len(recent_events) if dysregulations else None)

        recent_daily = [x for x in self.timeline.daily_window(case, cutoff, 3) if not x.adaptive_response_id or x.adaptive_response_id in visible_responses]
        scores = [self._regulation_score(x.nivel_regulacion_general_dia) for x in recent_daily]
        scores = [x for x in scores if x is not None]
        if len(scores) < 2:
            trend = MISSING
        elif scores[-1] > scores[0]:
            trend = "IMPROVING"
        elif scores[-1] < scores[0]:
            trend = "WORSENING"
        else:
            trend = "STABLE"
        self._set(features, "regulation_trend_3_days", trend)

        for name, value in self.sensory.build(case, dysregulations).items():
            self._set(features, name, value)

        return {
            "case_id": case.id_caso,
            "cutoff": cutoff,
            "features": features,
        }
