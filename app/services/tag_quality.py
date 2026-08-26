from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import DysregulationTriggerReport
from app.nlp.services import ALLOWED_TAGS


def summarize_tag_quality(db: Session) -> dict:
    reports = db.scalars(
        select(DysregulationTriggerReport)
        .options(selectinload(DysregulationTriggerReport.tags))
        .order_by(DysregulationTriggerReport.id)
    ).all()
    duplicate_tags = invalid_tags = invalid_confidences = low_confidence_tags = 0
    reports_with_tags = total_tags = 0
    for report in reports:
        values = [tag.tag for tag in report.tags]
        duplicate_tags += len(values) - len(set(values))
        reports_with_tags += int(bool(values))
        total_tags += len(values)
        for tag in report.tags:
            invalid_tags += int(tag.tag not in ALLOWED_TAGS)
            if tag.confidence is None or not 0 <= float(tag.confidence) <= 1:
                invalid_confidences += 1
            elif float(tag.confidence) < 0.5:
                low_confidence_tags += 1
    blocking_errors = invalid_tags + duplicate_tags + invalid_confidences
    return {
        "status": "REVIEW" if blocking_errors else "PASS",
        "reports": len(reports),
        "reports_with_tags": reports_with_tags,
        "coverage": round(reports_with_tags / len(reports), 6) if reports else 0.0,
        "tags": total_tags,
        "duplicate_tags": duplicate_tags,
        "invalid_tags": invalid_tags,
        "invalid_confidences": invalid_confidences,
        "low_confidence_tags": low_confidence_tags,
    }
