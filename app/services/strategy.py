from __future__ import annotations

from datetime import date, datetime
import math
import re
import unicodedata

from app.models import Case, DysregulationEvent
from app.nlp.services import KeywordTextSignalExtractor, TextSignalExtractor
from app.services.dysregulation_severity import is_high_alert
from app.services.timezone import local_date


class StrategyService:
    TAG_PATTERNS = {
        "AUDITORY": ("auditiv", "musica", "sonido", "sirena"),
        "TACTILE": ("tactil", "textura", "contacto", "cepillado"),
        "OLFACTORY": ("olor", "olfat", "pescado", "aroma"),
        "GUSTATORY": ("gusto", "sabor", "alimentacion", "comida"),
        "VESTIBULAR": ("vestibular", "movimiento", "balanceo", "hamaca"),
        "PROPRIOCEPTIVE": ("propiocept", "presion", "peso", "compresion"),
        "NOISE": ("ruido", "musica", "sonido", "sirena"),
        "CROWD": ("aglomeracion", "personas", "supermercado", "multitud"),
        "ROUTINE_CHANGE": ("rutina", "cambio", "imprevisto"),
        "TRANSITION": ("transicion", "termino", "actividad", "pantalla"),
        "FOOD": ("alimento", "comida", "plato", "alimentacion", "verdura"),
        "HIGH_ALERT": ("alto", "sobreexcitado", "severa", "desregulacion alta", "nivel 3", "nivel 4", "crisis", "riesgo de seguridad"),
    }
    OUTCOME_SCORE = {"regulacion exitosa": 1.0, "regulacion parcial": 0.66, "sin efecto": 0.33}
    NON_ACTIONABLE_STRATEGIES = {"acompanamiento sin apoyo especifico", "no informado"}

    def __init__(self, extractor: TextSignalExtractor | None = None):
        self.extractor = extractor or KeywordTextSignalExtractor()

    def _text(self, value: str | None) -> str:
        value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().casefold()
        return re.sub(r"\s+", " ", value)

    def extract_tags(self, *values: str | None) -> list[str]:
        return self.extractor.extract(" ".join(value or "" for value in values))

    def _event_tags(self, event: DysregulationEvent, cutoff: date) -> set[str]:
        report = getattr(event, "trigger_report", None)
        if report is not None:
            if local_date(report.recorded_at) > cutoff:
                tags = set(self.extract_tags(event.tipo_evento, event.intensidad))
            else:
                persisted = {tag.tag for tag in report.tags}
                tags = persisted | set(self.extract_tags(event.tipo_evento, event.intensidad))
        else:
            tags = set(self.extract_tags(event.tipo_evento, event.detonante_gatillante, event.intensidad))
        if is_high_alert(event.intensidad, getattr(event, "severity_level", None)):
            tags.add("HIGH_ALERT")
        return tags

    def _current_tags(self, case: Case, cutoff: date, features: dict) -> set[str]:
        values = [case.perfil_sensorial_predominante]
        latest = max((event for event in case.dysregulation_events if local_date(event.fecha_hora) <= cutoff), key=lambda event: event.fecha_hora, default=None)
        if latest:
            values.extend((latest.tipo_evento, latest.intensidad))
        values.extend((features.get("regulation_latest"), features.get("wake_state_latest"), features.get("latest_session_initial_alert")))
        tags = set(self.extract_tags(*values))
        if latest:
            tags |= self._event_tags(latest, cutoff)
        return tags

    def recommend(self, case: Case, cutoff: date, features: dict) -> dict:
        events = sorted((event for event in case.dysregulation_events if local_date(event.fecha_hora) <= cutoff), key=lambda event: event.fecha_hora)
        current = events[-1] if events else None
        current_tags = self._current_tags(case, cutoff, features)
        applied_strategies = {
            self._text(value)
            for intervention in getattr(case, "interventions", [])
            for value in (intervention.intervention_type, intervention.description)
            if value
        }
        previous = [event for event in events if current is None or event.fecha_hora < current.fecha_hora]
        ranked = []
        for event in previous:
            tags = set(self.extract_tags(case.perfil_sensorial_predominante)) | self._event_tags(event, cutoff)
            matched = sorted(current_tags & tags)
            similarity = len(matched) / max(len(current_tags), 1)
            outcome = self._outcome(event.resultado_estrategia)
            strategy = self._text(event.estrategia_calma_aplicada)
            if strategy in applied_strategies:
                continue
            age = max((cutoff - local_date(event.fecha_hora)).days, 0)
            recency = math.exp(-age / 30)
            score = 0.6 * similarity + 0.3 * outcome + 0.1 * recency
            actionable = strategy not in self.NON_ACTIONABLE_STRATEGIES
            if event.estrategia_calma_aplicada and actionable and matched:
                ranked.append((score, event, matched))
        # Keep the best historical evidence per strategy; never synthesize a strategy.
        best_by_strategy = {}
        for score, event, matched in ranked:
            key = event.estrategia_calma_aplicada
            if key not in best_by_strategy or score > best_by_strategy[key][0]:
                best_by_strategy[key] = (score, event, matched)
        ordered = sorted(best_by_strategy.values(), key=lambda item: (-item[0], -self._outcome(item[1].resultado_estrategia), -item[1].fecha_hora.timestamp()))
        return {
            "similar_previous_events": len(ranked),
            "strategies": [{"strategy": event.estrategia_calma_aplicada, "previous_outcome": event.resultado_estrategia, "matched_signals": matched} for _, event, matched in ordered],
        }

    def _outcome(self, outcome: str | None) -> float:
        normalized = self._text(outcome)
        if normalized in self.OUTCOME_SCORE: return self.OUTCOME_SCORE[normalized]
        return 0.0
