"""Reproducible confidence comparison for longitudinal history horizons."""

from __future__ import annotations

from datetime import date, timedelta
import json
from types import SimpleNamespace

from app.prediction.confidence import ConfidenceService
from app.prediction.risk_model import LogisticRiskModel


def history(days: int, cutoff: date):
    records = [
        SimpleNamespace(
            fecha=cutoff - timedelta(days=age),
            calidad_sueno="Reparador",
            modo_despertar="Tranquilo",
            adherencia_medicacion="Adherente",
            estado_gastrointestinal="Normal",
            nivel_regulacion_general_dia="Excelente",
        )
        for age in range(days)
    ]
    return SimpleNamespace(
        daily_followups=records,
        sessions=[],
        dysregulation_events=[],
        adaptive_responses=[],
    )


def main():
    cutoff = date(2026, 8, 26)
    stable = {"sleep_quality_latest": "Reparador", "regulation_latest": "Excelente"}
    unstable = {
        "sleep_quality_latest": "Interrumpido",
        "regulation_latest": "Desregulación Frecuente",
    }
    rows = [stable, unstable] * 20
    labels = [0, 1] * 20
    groups = [f"child-{index // 5}" for index in range(len(rows))]
    model = LogisticRiskModel().fit(rows, labels)
    model.fit_bootstrap(rows, labels, groups, estimators=20, seed=42)
    service = ConfidenceService()

    results = []
    for days in (30, 90, 365, 1095, 1460):
        result = service.calculate(model, history(days, cutoff), cutoff, stable)
        results.append({
            "history_days": days,
            "effective_sample_size": result.effective_sample_size,
            "history_depth": result.history_depth,
            "confidence": result.confidence,
            "interval_lower": result.interval_lower,
            "interval_upper": result.interval_upper,
            "interval_width": round(result.interval_upper - result.interval_lower, 6),
        })
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
