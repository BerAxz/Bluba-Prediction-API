"""Single source of truth for adaptive-question answer options."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AdaptiveOption:
    code: str
    label: str


ADAPTIVE_OPTIONS: dict[str, tuple[AdaptiveOption, ...]] = {
    "sleep_quality": (
        AdaptiveOption("RESTFUL", "Reparador"),
        AdaptiveOption("INTERRUPTED", "Interrumpido"),
        AdaptiveOption("DIFFICULTY_FALLING_ASLEEP", "Dificultad de conciliación"),
    ),
    "wake_state": (
        AdaptiveOption("CALM", "Tranquilo"),
        AdaptiveOption("IRRITABLE", "Irritable/Llorando"),
    ),
    "regulation": (
        AdaptiveOption("EXCELLENT", "Excelente"),
        AdaptiveOption("STABLE_WITH_SUPPORT", "Estable con Apoyo"),
        AdaptiveOption("FREQUENT_DYSREGULATION", "Desregulación Frecuente"),
    ),
    "gastrointestinal": (
        AdaptiveOption("NORMAL", "Normal"),
        AdaptiveOption("CONSTIPATION", "Estreñimiento"),
        AdaptiveOption("DIARRHEA", "Diarrea"),
    ),
    "medication_adherence": (
        AdaptiveOption("ADHERENT", "Adherente"),
        AdaptiveOption("PARTIAL", "Parcial"),
        AdaptiveOption("NOT_APPLICABLE", "No Aplica"),
    ),
}


def options_for(feature: str) -> tuple[AdaptiveOption, ...]:
    return ADAPTIVE_OPTIONS.get(feature, ())


def normalize_answer(feature: str, raw_answer: str) -> str | None:
    code = raw_answer.strip().upper()
    return next((option.label for option in options_for(feature) if option.code == code), None)


def options_payload(feature: str) -> list[dict[str, str]]:
    return [{"code": option.code, "label": option.label} for option in options_for(feature)]
