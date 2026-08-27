from datetime import datetime
from types import SimpleNamespace

from app.prediction.risk_change import RiskChangeExplanationService
from app.services.feature_builder import FeatureBuilder
from app.services.trigger_analysis import KeywordTriggerAnalyzer, OpenAITriggerAnalyzer
from app.services.dysregulation_severity import is_high_alert, severity_level_from_intensity


def _prediction(prediction_id: int, probability: float, model_version: str = "v1"):
    return SimpleNamespace(
        id=prediction_id,
        risk_probability=probability,
        confidence=0.8,
        prediction_time=datetime(2026, 8, 25, prediction_id),
        model_version=model_version,
        factors=[],
    )


def _factor(feature: str, value: str, direction: str, contribution: float):
    return SimpleNamespace(feature=feature, value=value, direction=direction, relative_contribution=contribution)


def test_keyword_trigger_analyzer_returns_closed_and_interpretable_tags():
    result = KeywordTriggerAnalyzer().analyze("Cambiamos de sala, había mucho ruido y estaba cansado")

    assert {item.tag for item in result.tags} >= {"ENVIRONMENT_CHANGE", "NOISE", "AUDITORY", "FATIGUE"}
    assert all(0 <= item.confidence <= 1 for item in result.tags)
    assert result.status == "ANALYZED"


def test_ui_and_legacy_intensity_values_share_a_normalized_severity_level():
    assert severity_level_from_intensity("Nivel 1 (Activación leve)") == 1
    assert severity_level_from_intensity("Nivel 2 (Desregulación moderada)") == 2
    assert severity_level_from_intensity("Nivel 3 (Desregulación alta)") == 3
    assert severity_level_from_intensity("Nivel 4 (Crisis / riesgo de seguridad)") == 4
    assert severity_level_from_intensity("Leve (1-3)") == 1
    assert severity_level_from_intensity("Moderada (4-7)") == 2
    assert severity_level_from_intensity("Severa (8-10)") == 3
    assert severity_level_from_intensity("texto no clasificado") is None
    assert is_high_alert("Nivel 3 (Desregulación alta)") is True
    assert is_high_alert("Nivel 4 (Crisis / riesgo de seguridad)") is True
    assert is_high_alert("Nivel 2 (Desregulación moderada)") is False
    assert "HIGH_ALERT" not in {
        item.tag
        for item in KeywordTriggerAnalyzer().analyze("Nivel 2 (Desregulación moderada)").tags
    }


def test_openai_trigger_analyzer_falls_back_on_unknown_tag():
    class Response:
        output_text = '{"tags":[{"tag":"NOT_ALLOWED","confidence":0.9}]}'

    class Responses:
        def create(self, **kwargs):
            return Response()

    class Client:
        responses = Responses()

    result = OpenAITriggerAnalyzer(KeywordTriggerAnalyzer(), Client()).analyze("mucho ruido")

    assert result.status == "FALLBACK"
    assert result.extractor == "KEYWORD_FALLBACK"
    assert {item.tag for item in result.tags} >= {"NOISE", "AUDITORY"}


def test_trigger_tags_respect_recorded_at_point_in_time_cutoff():
    event = SimpleNamespace(
        fecha_hora=datetime(2026, 8, 25, 14, 20),
        id_evento="EVT-1",
        tipo_evento="Desregulación",
        detonante_gatillante="mucho ruido",
        trigger_report=SimpleNamespace(
            recorded_at=datetime(2026, 8, 25, 14, 35),
            tags=[SimpleNamespace(tag="NOISE")],
        ),
    )
    case = SimpleNamespace(
        id_caso="PAC-001",
        perfil_sensorial_predominante="Hipersensible Auditivo",
        daily_followups=[],
        sessions=[],
        dysregulation_events=[event],
        adaptive_responses=[],
    )

    before = FeatureBuilder().build(case, datetime(2026, 8, 25, 14, 30))["features"]
    after = FeatureBuilder().build(case, datetime(2026, 8, 25, 15, 0))["features"]

    assert before["historical_trigger_noise_count"] == 0
    assert after["historical_trigger_noise_count"] == 1
    assert before["sensory_trigger_history_match"] == "__MISSING__"
    assert after["sensory_trigger_history_match"] is False
    assert before["profile_signal_match"] == "__MISSING__"
    assert after["profile_signal_match"] == "MATCH"


def test_risk_change_explanation_compares_dynamic_factors_and_model_versions():
    previous = _prediction(1, 0.43)
    current = _prediction(2, 0.71)
    previous.factors = [_factor("sleep_quality", "Reparador", "DECREASE", 0.4)]
    current.factors = [
        _factor("sleep_quality", "Interrumpido", "INCREASE", 0.6),
        _factor("regulation", "Desregulación frecuente", "INCREASE", 0.4),
    ]

    result = RiskChangeExplanationService().compare(previous, current)

    assert result["comparison_supported"] is True
    assert result["risk_change"] == {"direction": "INCREASE", "delta_probability_points": 28.0}
    assert {item["feature"] for item in result["main_changes"]} == {"sleep_quality", "regulation"}
    assert result["main_changes"][0]["label"] in {"Calidad del sueño", "Regulación general"}

    incompatible = RiskChangeExplanationService().compare(previous, _prediction(3, 0.71, "v2"))
    assert incompatible["comparison_supported"] is False
    assert incompatible["reason"] == "MODEL_VERSION_CHANGED"
