from __future__ import annotations

import re
import unicodedata


SEVERITY_LABELS = {
    0: "Nivel 0 (Sin señales de desregulación)",
    1: "Nivel 1 (Activación leve)",
    2: "Nivel 2 (Desregulación moderada)",
    3: "Nivel 3 (Desregulación alta)",
    4: "Nivel 4 (Crisis / riesgo de seguridad)",
}


def _normalized(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().casefold()
    return re.sub(r"\s+", " ", text).strip()


def severity_level_from_intensity(intensity: str | None) -> int | None:
    """Map the UI scale and historical labels to a stable numeric level."""
    value = _normalized(intensity)
    if not value:
        return None
    explicit = re.search(r"\bnivel\s*([0-4])\b", value)
    if explicit:
        return int(explicit.group(1))
    if "crisis" in value or "riesgo de seguridad" in value:
        return 4
    if value.startswith("severa") or value.startswith("alta") or "desregulacion alta" in value:
        return 3
    if value.startswith("moderada") or "desregulacion moderada" in value:
        return 2
    if value.startswith("leve") or "activacion leve" in value:
        return 1
    return None


def is_high_alert(intensity: str | None, severity_level: int | None = None) -> bool:
    level = severity_level if severity_level is not None else severity_level_from_intensity(intensity)
    return level is not None and level >= 3
