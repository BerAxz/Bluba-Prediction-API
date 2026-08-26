from datetime import date, timedelta
from types import SimpleNamespace

from app.prediction.confidence import ConfidenceService
from app.prediction.risk_model import LogisticRiskModel
from app.prediction.training import optimize_alert_threshold


def _history(days: int, cutoff: date):
    daily = []
    for age in range(days):
        daily.append(SimpleNamespace(
            fecha=cutoff - timedelta(days=age),
            calidad_sueno="Reparador",
            modo_despertar="Tranquilo",
            adherencia_medicacion="Adherente",
            estado_gastrointestinal="Normal",
            nivel_regulacion_general_dia="Excelente",
        ))
    return SimpleNamespace(
        daily_followups=daily,
        sessions=[],
        dysregulation_events=[],
        adaptive_responses=[],
    )


def test_effective_sample_size_supports_one_month_to_more_than_three_years():
    cutoff = date(2026, 8, 26)
    service = ConfidenceService()
    one_month = service._effective_sample_size(_history(30, cutoff), cutoff)
    one_year = service._effective_sample_size(_history(365, cutoff), cutoff)
    three_years = service._effective_sample_size(_history(1095, cutoff), cutoff)

    assert 0 < one_month < one_year < three_years
    assert one_year - one_month > three_years - one_year


def test_probability_interval_narrows_with_more_effective_history():
    cutoff = date(2026, 8, 26)
    rows = [
        {"sleep_quality_latest": "Reparador", "regulation_latest": "Excelente"},
        {"sleep_quality_latest": "Interrumpido", "regulation_latest": "DesregulaciÃ³n Frecuente"},
    ] * 8
    model = LogisticRiskModel().fit(rows, [0, 1] * 8)
    features = rows[0]
    service = ConfidenceService()

    one_month = service.calculate(model, _history(30, cutoff), cutoff, features)
    three_years = service.calculate(model, _history(1095, cutoff), cutoff, features)

    one_month_width = one_month.interval_upper - one_month.interval_lower
    three_year_width = three_years.interval_upper - three_years.interval_lower
    assert three_year_width < one_month_width
    assert three_years.effective_sample_size > one_month.effective_sample_size


def test_model_without_bootstrap_does_not_claim_perfect_stability():
    cutoff = date(2026, 8, 26)
    rows = [
        {"sleep_quality_latest": "Reparador", "regulation_latest": "Excelente"},
        {"sleep_quality_latest": "Interrumpido", "regulation_latest": "DesregulaciÃ³n Frecuente"},
    ] * 8
    model = LogisticRiskModel().fit(rows, [0, 1] * 8)

    result = ConfidenceService().calculate(model, _history(30, cutoff), cutoff, rows[0])

    assert result.model_stability == 0.0


def test_bootstrap_produces_a_probability_interval_and_calibration():
    rows = [
        {"sleep_quality_latest": "Reparador", "regulation_latest": "Excelente"},
        {"sleep_quality_latest": "Interrumpido", "regulation_latest": "Desregulación Frecuente"},
    ] * 12
    labels = [0, 1] * 12
    groups = [f"case-{index // 4}" for index in range(len(rows))]
    model = LogisticRiskModel().fit(rows, labels)

    assert model.calibrate(rows, labels) is True
    assert model.fit_bootstrap(rows, labels, groups, estimators=8, seed=9) >= 2
    lower, upper = model.predict_interval(rows[1])

    assert 0 <= lower <= upper <= 1
    assert len(model.predict_distribution(rows[1])) >= 2


def test_alert_threshold_uses_configured_error_costs():
    labels = [1, 1, 0, 0]
    probabilities = [0.45, 0.35, 0.30, 0.10]
    high_false_negative_cost = optimize_alert_threshold(labels, probabilities, 10.0, 1.0)
    balanced_cost = optimize_alert_threshold(labels, probabilities, 1.0, 1.0)

    assert high_false_negative_cost["threshold"] <= balanced_cost["threshold"]
    assert high_false_negative_cost["false_negatives"] == 0
