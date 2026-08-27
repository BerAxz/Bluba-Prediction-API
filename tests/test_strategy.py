from datetime import date
from datetime import datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.repositories.cases import get_case
from app.services.feature_builder import FeatureBuilder
from app.services.strategy import StrategyService


def test_strategy_tags_and_same_case_cutoff():
    with SessionLocal() as db:
        case = get_case(db, "PAC-001")
        service = StrategyService()
        assert {"AUDITORY", "NOISE", "CROWD"} <= set(service.extract_tags("Música fuerte en supermercado y aglomeración de personas"))
        before_second = service.recommend(case, date(2026, 7, 11), FeatureBuilder().build(case, date(2026, 7, 11))["features"])
        after_second = service.recommend(case, date(2026, 7, 31), FeatureBuilder().build(case, date(2026, 7, 31))["features"])
        assert before_second["similar_previous_events"] == 0
        assert after_second["similar_previous_events"] >= 1
        assert after_second["strategies"]
        assert after_second["strategies"][0]["previous_outcome"] == "Regulación Exitosa"
        assert "presión" in after_second["strategies"][0]["strategy"] or "espacio" in after_second["strategies"][0]["strategy"]


def test_strategy_never_uses_other_case_or_future_events():
    client = TestClient(app)
    response = client.get("/cases/PAC-001/strategies?cutoff=2026-07-11")
    assert response.status_code == 200
    assert response.json()["similar_previous_events"] == 0
    other = client.get("/cases/PAC-002/strategies?cutoff=2026-07-05")
    assert other.status_code == 200
    assert all("PAC-001" not in item["strategy"] for item in other.json()["strategies"])


def test_ui_placeholder_is_not_returned_as_a_suggested_care_strategy():
    previous = SimpleNamespace(
        fecha_hora=datetime(2026, 8, 24, 10),
        tipo_evento="Desregulación Emocional",
        intensidad="Nivel 3 (Desregulación alta)",
        severity_level=3,
        detonante_gatillante="ruido inesperado",
        estrategia_calma_aplicada="Acompañamiento sin apoyo específico",
        resultado_estrategia="Regulación Parcial",
        trigger_report=None,
    )
    current = SimpleNamespace(
        fecha_hora=datetime(2026, 8, 25, 10),
        tipo_evento="Desregulación Emocional",
        intensidad="Nivel 3 (Desregulación alta)",
        severity_level=3,
        detonante_gatillante="mucho ruido",
        estrategia_calma_aplicada="Acompañamiento sin apoyo específico",
        resultado_estrategia="Regulación Parcial",
        trigger_report=None,
    )
    case = SimpleNamespace(
        perfil_sensorial_predominante="Hipersensible Auditivo",
        dysregulation_events=[previous, current],
    )

    result = StrategyService().recommend(case, date(2026, 8, 25), {})

    assert result == {"similar_previous_events": 0, "strategies": []}


def test_strategy_already_recorded_as_intervention_is_excluded_permanently():
    previous = SimpleNamespace(
        fecha_hora=datetime(2026, 8, 24, 10),
        tipo_evento="Desregulación Emocional",
        intensidad="Nivel 3 (Desregulación alta)",
        severity_level=3,
        detonante_gatillante="ruido inesperado",
        estrategia_calma_aplicada="Espacio tranquilo",
        resultado_estrategia="Regulación Exitosa",
        trigger_report=None,
    )
    current = SimpleNamespace(
        fecha_hora=datetime(2026, 8, 25, 10),
        tipo_evento="Desregulación Emocional",
        intensidad="Nivel 3 (Desregulación alta)",
        severity_level=3,
        detonante_gatillante="mucho ruido",
        estrategia_calma_aplicada="No informado",
        resultado_estrategia="No informado",
        trigger_report=None,
    )
    case = SimpleNamespace(
        perfil_sensorial_predominante="Hipersensible Auditivo",
        dysregulation_events=[previous, current],
        interventions=[SimpleNamespace(intervention_type="Espacio tranquilo", description="Pausa")],
    )

    result = StrategyService().recommend(case, date(2026, 8, 25), {})

    assert all(item["strategy"] != "Espacio tranquilo" for item in result["strategies"])
