import re

from app.models import Case


MISSING = "__MISSING__"


class SensoryProfileService:
    """Derives transparent, rule-based signals from the persisted sensory profile."""

    SIGNALS = {
        "auditivo": ("ruido", "música", "sonido", "sirena", "auditiv"),
        "táctil": ("textura", "táctil", "tactil", "contacto"),
        "gustativo": ("alimento", "comida", "sabor", "alimentación"),
        "olfativo": ("olor", "olfat", "pescado"),
        "vestibular": ("movimiento", "balanceo", "vestibular"),
        "propioceptivo": ("presión", "peso", "propiocept"),
        "visual": ("visual", "luz", "gráfico"),
    }

    def _normalise(self, value: str) -> str:
        return re.sub(r"\s+", " ", value.casefold()).strip()

    def signal_match(self, case: Case, events: list) -> str:
        profile = self._normalise(case.perfil_sensorial_predominante or "")
        if not profile or not events:
            return MISSING
        observed = self._normalise(" ".join(
            f"{event.tipo_evento} {event.detonante_gatillante}"
            for event in events
        ))
        profile_signals = [signal for signal in self.SIGNALS if signal in profile]
        if not profile_signals:
            return MISSING
        return "MATCH" if any(token in observed for signal in profile_signals for token in self.SIGNALS[signal]) else "NO_MATCH"

    def build(self, case: Case, events: list) -> dict:
        profile = case.perfil_sensorial_predominante or MISSING
        return {
            "sensory_profile": profile,
            "profile_signal_match": self.signal_match(case, events),
        }
