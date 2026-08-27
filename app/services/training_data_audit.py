from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Case, DataOrigin
from app.services.timezone import local_date


READINESS_THRESHOLDS = {
    "minimum_cases": 30,
    "minimum_positive_labels": 100,
    "minimum_median_history_days": 90,
    "minimum_cases_with_positive_labels": 15,
}


def audit_training_data(db: Session, source: str) -> dict:
    source = source.upper()
    query = select(Case).options(
        selectinload(Case.daily_followups),
        selectinload(Case.dysregulation_events),
    ).order_by(Case.id_caso)
    if source == "REAL":
        query = query.where(Case.data_origin == DataOrigin.REAL)
    elif source == "SYNTHETIC":
        query = query.where(Case.data_origin == DataOrigin.SYNTHETIC)
    elif source != "COMBINED":
        raise ValueError("source debe ser REAL, SYNTHETIC o COMBINED")
    cases = db.scalars(query).all()
    case_rows = []
    labels_total = positives_total = 0
    events_without_observed_day = 0
    for case in cases:
        observed_days = {record.fecha for record in case.daily_followups}
        event_days = {local_date(event.fecha_hora) for event in case.dysregulation_events}
        eligible = [day for day in observed_days if day + timedelta(days=1) in observed_days]
        positives = sum(day + timedelta(days=1) in event_days for day in eligible)
        spans = (max(observed_days) - min(observed_days)).days + 1 if observed_days else 0
        non_missing = sum(
            value not in (None, "")
            for record in case.daily_followups
            for value in (
                record.calidad_sueno,
                record.modo_despertar,
                record.adherencia_medicacion,
                record.estado_gastrointestinal,
                record.nivel_regulacion_general_dia,
            )
        )
        possible = len(case.daily_followups) * 5
        outside = len(event_days - observed_days)
        events_without_observed_day += outside
        labels_total += len(eligible)
        positives_total += positives
        case_rows.append({
            "case_id": case.id_caso,
            "history_days": spans,
            "daily_followups": len(case.daily_followups),
            "eligible_labels": len(eligible),
            "positive_labels": positives,
            "event_days_without_daily_observation": outside,
            "field_coverage": round(non_missing / possible, 6) if possible else 0.0,
        })
    history_values = sorted(item["history_days"] for item in case_rows)
    median_history = (
        history_values[len(history_values) // 2]
        if len(history_values) % 2 == 1
        else (history_values[len(history_values) // 2 - 1] + history_values[len(history_values) // 2]) / 2
        if history_values else 0
    )
    cases_with_positives = sum(item["positive_labels"] > 0 for item in case_rows)
    blockers = []
    if len(cases) < READINESS_THRESHOLDS["minimum_cases"]:
        blockers.append("INSUFFICIENT_CASES")
    if positives_total < READINESS_THRESHOLDS["minimum_positive_labels"]:
        blockers.append("INSUFFICIENT_POSITIVE_LABELS")
    if median_history < READINESS_THRESHOLDS["minimum_median_history_days"]:
        blockers.append("INSUFFICIENT_LONGITUDINAL_HISTORY")
    if cases_with_positives < READINESS_THRESHOLDS["minimum_cases_with_positive_labels"]:
        blockers.append("POSITIVE_LABELS_CONCENTRATED_IN_TOO_FEW_CASES")
    if events_without_observed_day:
        blockers.append("EVENT_DAYS_WITHOUT_DAILY_OBSERVATION")
    return {
        "source": source,
        "clinical_training_ready": not blockers,
        "blockers": blockers,
        "thresholds": READINESS_THRESHOLDS,
        "cases": len(cases),
        "cases_with_positive_labels": cases_with_positives,
        "eligible_labels": labels_total,
        "positive_labels": positives_total,
        "positive_rate": round(positives_total / labels_total, 6) if labels_total else 0.0,
        "median_history_days": median_history,
        "event_days_without_daily_observation": events_without_observed_day,
        "per_case": case_rows,
    }
