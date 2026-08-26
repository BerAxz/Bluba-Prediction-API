import json
from types import SimpleNamespace

from app.nlp.services import (
    KeywordTextSignalExtractor,
    OpenAIExplanationGenerator,
    OpenAIQuestionGenerator,
    OpenAITextSignalExtractor,
    TemplateExplanationGenerator,
    TemplateQuestionGenerator,
    text_signal_extractor,
)
from app.services.strategy import StrategyService
from app.services.ai_usage import record_openai_usage, summarize_openai_usage


class FakeResponse:
    def __init__(self, payload):
        self.output_text = json.dumps(payload, ensure_ascii=False)


class FakeResponses:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.last_input = None

    def create(self, **kwargs):
        self.last_input = kwargs["input"]
        if self.error: raise self.error
        return FakeResponse(self.payload)


class FakeClient:
    def __init__(self, payload=None, error=None):
        self.responses = FakeResponses(payload, error)


def test_openai_success_is_validated_and_contains_no_case_id():
    client = FakeClient({"tags": ["AUDITORY", "NOISE"]})
    extractor = OpenAITextSignalExtractor(KeywordTextSignalExtractor(), client)
    assert extractor.extract("ruido de sirena") == ["AUDITORY", "NOISE"]
    assert "PAC-001" not in client.responses.last_input


def test_openai_invalid_json_and_error_fallback():
    invalid = FakeClient({"tags": ["NOT_ALLOWED"]})
    assert OpenAITextSignalExtractor(KeywordTextSignalExtractor(), invalid).extract("música fuerte") == ["AUDITORY", "NOISE"]
    failed = FakeClient(error=TimeoutError("timeout"))
    assert OpenAIQuestionGenerator(TemplateQuestionGenerator(), failed).generate("sleep_quality", "¿Cómo durmió anoche?", {}) == "¿Cómo durmió anoche?"


def test_explanation_and_question_openai_fallbacks_are_safe():
    explanation = OpenAIExplanationGenerator(TemplateExplanationGenerator(), FakeClient(error=RuntimeError("rate limit")))
    assert "Factores principales" in explanation.generate([{"feature": "sleep_quality", "value": "Interrumpido", "direction": "INCREASE", "relative_contribution": 0.4}])
    question_client = FakeClient({"text": "¿Pudo descansar durante la noche?"})
    question = OpenAIQuestionGenerator(TemplateQuestionGenerator(), question_client).generate("sleep_quality", "¿Cómo durmió anoche?", {"signals": ["sleep_quality"]})
    assert question == "¿Pudo descansar durante la noche?"
    assert "case_id" not in question_client.responses.last_input


def test_strategy_accepts_injected_signal_extractor():
    class StubExtractor:
        def extract(self, text): return ["NOISE"]
    assert StrategyService(StubExtractor()).extract_tags("texto sin keywords") == ["NOISE"]


def test_openai_disabled_uses_keyword_fallback(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "openai_enabled", False)
    assert isinstance(text_signal_extractor(), KeywordTextSignalExtractor)


def test_openai_usage_is_estimated_from_response_tokens(tmp_path):
    response = SimpleNamespace(usage=SimpleNamespace(input_tokens=1000, output_tokens=500))
    path = tmp_path / "usage.jsonl"

    record_openai_usage(response, "gpt-4o-mini", "test", path)
    summary = summarize_openai_usage(path)

    assert summary["requests"] == 1
    assert summary["input_tokens"] == 1000
    assert summary["output_tokens"] == 500
    assert summary["estimated_cost_usd"] == 0.00045
