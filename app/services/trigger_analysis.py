from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from app.core.config import settings
from app.nlp.services import ALLOWED_TAGS, TAG_PATTERNS, normalise
from app.services.ai_usage import record_openai_usage


ANALYSIS_VERSION = "trigger-tags-v1"


@dataclass(frozen=True)
class TriggerTagResult:
    tag: str
    confidence: float


@dataclass(frozen=True)
class TriggerAnalysisResult:
    tags: list[TriggerTagResult]
    status: str
    extractor: str
    model: str | None
    version: str


class TriggerAnalysisService(Protocol):
    def analyze(self, text: str) -> TriggerAnalysisResult: ...


class KeywordTriggerAnalyzer:
    """Deterministic trigger extractor with a closed tag vocabulary."""

    def analyze(self, text: str) -> TriggerAnalysisResult:
        value = normalise(text)
        tags = set(tag for tag, patterns in TAG_PATTERNS.items() if any(pattern in value for pattern in patterns))
        # Noise is an auditory signal even when the reporter does not use the
        # word "auditivo" explicitly.
        if "NOISE" in tags:
            tags.add("AUDITORY")
        if not tags:
            tags.add("UNKNOWN")
        result = [TriggerTagResult(tag=tag, confidence=0.80 if tag != "UNKNOWN" else 0.35) for tag in sorted(tags)]
        return TriggerAnalysisResult(result, "ANALYZED", "KEYWORD", None, ANALYSIS_VERSION)


class OpenAITriggerAnalyzer:
    def __init__(self, fallback: TriggerAnalysisService, client=None):
        self.fallback = fallback
        self.client = client
        if self.client is None and settings.openai_enabled and settings.openai_api_key and settings.openai_model:
            from openai import OpenAI
            self.client = OpenAI(api_key=settings.openai_api_key, timeout=10.0, max_retries=0)

    def _call(self, prompt: str) -> str:
        if self.client is None:
            raise RuntimeError("OpenAI no está configurado")
        response = self.client.responses.create(model=settings.openai_model, input=prompt)
        record_openai_usage(response, settings.openai_model, "trigger_analysis", settings.openai_usage_log)
        output = getattr(response, "output_text", None)
        if not output:
            raise ValueError("Respuesta OpenAI vacía")
        return output

    def analyze(self, text: str) -> TriggerAnalysisResult:
        try:
            prompt = (
                "Extrae únicamente señales observables del texto. Devuelve JSON con formato "
                '{"tags":[{"tag":"NOISE","confidence":0.9}]}. '
                f"Usa exclusivamente estos tags: {', '.join(ALLOWED_TAGS)}. "
                "No diagnostiques, no recomiendes tratamientos y no calcules riesgo. Texto: " + text
            )
            payload = json.loads(self._call(prompt))
            raw_tags = payload.get("tags")
            if not isinstance(raw_tags, list):
                raise ValueError("Formato de tags inválido")
            tags: list[TriggerTagResult] = []
            for item in raw_tags:
                if not isinstance(item, dict) or item.get("tag") not in ALLOWED_TAGS:
                    raise ValueError("Tag inválido")
                confidence = float(item.get("confidence", 0.5))
                if not 0 <= confidence <= 1:
                    raise ValueError("Confidence inválida")
                tags.append(TriggerTagResult(item["tag"], round(confidence, 4)))
            deduplicated = {item.tag: item for item in tags}
            return TriggerAnalysisResult(
                sorted(deduplicated.values(), key=lambda item: item.tag),
                "ANALYZED",
                "OPENAI",
                settings.openai_model or None,
                ANALYSIS_VERSION,
            )
        except Exception:
            fallback = self.fallback.analyze(text)
            return TriggerAnalysisResult(
                fallback.tags,
                "FALLBACK",
                "KEYWORD_FALLBACK",
                settings.openai_model or None,
                ANALYSIS_VERSION,
            )


def trigger_analyzer() -> TriggerAnalysisService:
    fallback = KeywordTriggerAnalyzer()
    return OpenAITriggerAnalyzer(fallback) if settings.openai_enabled else fallback
