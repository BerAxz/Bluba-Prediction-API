from __future__ import annotations

import json
import re
import unicodedata
from typing import Protocol

from app.core.config import settings
from app.services.ai_usage import record_openai_usage


ALLOWED_TAGS = (
    "AUDITORY", "TACTILE", "VISUAL", "OLFACTORY", "GUSTATORY", "VESTIBULAR", "PROPRIOCEPTIVE",
    "NOISE", "CROWD", "ROUTINE_CHANGE", "TRANSITION", "FOOD", "SOCIAL_INTERACTION", "FATIGUE",
    "SLEEP", "FRUSTRATION", "WAITING", "UNEXPECTED_EVENT", "HIGH_ALERT", "ENVIRONMENT_CHANGE", "UNKNOWN",
)
TAG_PATTERNS = {
    "AUDITORY": ("auditiv", "musica", "sonido", "sirena"), "TACTILE": ("tactil", "textura", "contacto", "cepillado"),
    "VISUAL": ("visual", "luz", "brillo", "pantalla", "imagen"),
    "OLFACTORY": ("olor", "olfat", "pescado", "aroma"), "GUSTATORY": ("gusto", "sabor", "alimentacion", "comida"),
    "VESTIBULAR": ("vestibular", "movimiento", "balanceo", "hamaca"), "PROPRIOCEPTIVE": ("propiocept", "presion", "peso", "compresion"),
    "NOISE": ("ruido", "musica", "sonido", "sirena"), "CROWD": ("aglomeracion", "personas", "supermercado", "multitud"),
    "ROUTINE_CHANGE": ("rutina", "cambio", "sala nueva", "imprevisto"), "TRANSITION": ("transicion", "termino", "actividad", "pantalla"),
    "FOOD": ("alimento", "comida", "plato", "alimentacion", "verdura"),
    "SOCIAL_INTERACTION": ("social", "interaccion", "interactuar", "companero", "persona"),
    "FATIGUE": ("cansado", "cansancio", "fatiga", "agotado", "agotamiento"),
    "SLEEP": ("sueno", "dormir", "durmio", "desvelo", "noche"),
    "FRUSTRATION": ("frustracion", "frustrado", "enojo", "molesto"),
    "WAITING": ("espera", "esperar", "demora", "turno"),
    "UNEXPECTED_EVENT": ("inesperado", "sorpresa", "imprevisto"),
    "HIGH_ALERT": ("alto", "sobreexcitado", "severa", "desregulacion alta", "nivel 3", "nivel 4", "crisis", "riesgo de seguridad"),
    "ENVIRONMENT_CHANGE": ("ambiente", "entorno", "sala", "espacio", "cambio de lugar"),
}


def normalise(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().casefold()


class TextSignalExtractor(Protocol):
    def extract(self, text: str) -> list[str]: ...


class ExplanationGenerator(Protocol):
    def generate(self, factors: list[dict]) -> str: ...


class QuestionGenerator(Protocol):
    def generate(self, feature: str, template: str, context: dict) -> str: ...


class KeywordTextSignalExtractor:
    def extract(self, text: str) -> list[str]:
        value = normalise(text)
        return sorted(tag for tag, patterns in TAG_PATTERNS.items() if any(pattern in value for pattern in patterns))


class TemplateExplanationGenerator:
    def generate(self, factors: list[dict]) -> str:
        if not factors: return "No hay factores explicativos disponibles."
        parts = [f"{item['feature']} ({item['value']})" for item in factors[:5]]
        return "Factores principales de la predicción: " + "; ".join(parts) + "."


class TemplateQuestionGenerator:
    def generate(self, feature: str, template: str, context: dict) -> str:
        return template


class _OpenAIBase:
    def __init__(self, fallback, client=None):
        self.fallback = fallback
        self.client = client
        if self.client is None and settings.openai_enabled and settings.openai_api_key and settings.openai_model:
            from openai import OpenAI
            self.client = OpenAI(api_key=settings.openai_api_key, timeout=10.0, max_retries=0)

    def _call(self, prompt: str) -> str:
        if self.client is None: raise RuntimeError("OpenAI no está configurado")
        response = self.client.responses.create(model=settings.openai_model, input=prompt)
        record_openai_usage(response, settings.openai_model, "nlp", settings.openai_usage_log)
        output = getattr(response, "output_text", None)
        if not output: raise ValueError("Respuesta OpenAI vacía")
        return output


class OpenAITextSignalExtractor(_OpenAIBase):
    def extract(self, text: str) -> list[str]:
        try:
            raw = self._call(f"Clasifica únicamente estas observaciones en tags de la lista permitida. Devuelve JSON {{\"tags\":[]}} y no agregues tags. Lista: {', '.join(ALLOWED_TAGS)}. Observaciones: {text}")
            tags = json.loads(raw)["tags"]
            if not isinstance(tags, list) or any(tag not in ALLOWED_TAGS for tag in tags): raise ValueError("Tags inválidos")
            return sorted(set(tags))
        except Exception:
            return self.fallback.extract(text)


class OpenAIExplanationGenerator(_OpenAIBase):
    def generate(self, factors: list[dict]) -> str:
        try:
            safe = [{"feature": item.get("feature"), "value": item.get("value"), "direction": item.get("direction"), "relative_contribution": item.get("relative_contribution")} for item in factors]
            raw = self._call("Redacta una explicación breve en español usando exclusivamente estos factores estructurados. No inventes diagnósticos, tratamientos, medicación ni estrategias. Devuelve JSON {\"text\":\"...\"}. Factores: " + json.dumps(safe, ensure_ascii=False))
            text = json.loads(raw)["text"]
            if not isinstance(text, str) or not text.strip(): raise ValueError("Texto inválido")
            return text.strip()
        except Exception:
            return self.fallback.generate(factors)


class OpenAIQuestionGenerator(_OpenAIBase):
    def generate(self, feature: str, template: str, context: dict) -> str:
        try:
            safe_context = {"feature": feature, "template": template, "signals": context.get("signals", [])}
            raw = self._call("Reformula de forma natural esta pregunta para un tutor. Conserva exactamente el dato solicitado, no agregues diagnósticos, tratamientos, medicación ni recomendaciones. Devuelve JSON {\"text\":\"...\"}. Contexto: " + json.dumps(safe_context, ensure_ascii=False))
            text = json.loads(raw)["text"]
            if not isinstance(text, str) or not text.strip(): raise ValueError("Texto inválido")
            return text.strip()
        except Exception:
            return self.fallback.generate(feature, template, context)


def text_signal_extractor() -> TextSignalExtractor:
    return OpenAITextSignalExtractor(KeywordTextSignalExtractor()) if settings.openai_enabled else KeywordTextSignalExtractor()


def explanation_generator() -> ExplanationGenerator:
    return OpenAIExplanationGenerator(TemplateExplanationGenerator()) if settings.openai_enabled else TemplateExplanationGenerator()


def question_generator() -> QuestionGenerator:
    return OpenAIQuestionGenerator(TemplateQuestionGenerator()) if settings.openai_enabled else TemplateQuestionGenerator()
