from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from app.db.session import engine, get_db
from app.core.config import settings
from app.repositories.cases import get_case, list_cases
from app.models import (
    AdaptiveResponse,
    DailyFollowup,
    DysregulationEvent,
    DysregulationTriggerReport,
    DysregulationTriggerTag,
    InterventionRecord,
    Prediction,
)
from app.schemas.case import (
    AdaptivePredictionOut,
    AdaptiveQuestionOut,
    AdaptiveResponseIn,
    BacktestingRunRequest,
    CaseOut,
    DysregulationCreateIn,
    DysregulationCreateOut,
    DysregulationDetailOut,
    DysregulationEventApiOut,
    DysregulationHistoryOut,
    DysregulationStrategyOut,
    ExplanationTextOut,
    FeaturesOut,
    PredictRequest,
    PredictionExplanationItem,
    PredictionOut,
    PredictionSnapshotOut,
    RiskChangeExplanationOut,
    StrategiesOut,
    TimelineItem,
    TriggerReportOut,
    TriggerSummaryOut,
    TriggerTagOut,
    InterventionCreateIn,
    InterventionOutcomeIn,
    InterventionOut,
    InterventionEffectivenessOut,
    HealthOut,
)
from app.services.feature_builder import FeatureBuilder
from app.services.timeline import case_timeline
from app.prediction.service import predict_case
from app.prediction.adaptive_question import AdaptiveQuestionService
from app.prediction.risk_model import load_model
from app.services.strategy import StrategyService
from app.nlp.services import explanation_generator, text_signal_extractor
from app.prediction.backtesting import BacktestingService
from app.prediction.risk_change import RiskChangeExplanationService, feature_label
from app.services.trigger_analysis import KeywordTriggerAnalyzer, trigger_analyzer
from app.services.dysregulation_severity import severity_level_from_intensity
from app.services.adaptive_catalog import normalize_answer, options_payload
from app.services.timezone import as_utc, local_date, local_day_bounds, to_utc_naive

router = APIRouter()

def _prediction_out(prediction: Prediction) -> dict:
    interval = None
    if prediction.interval_lower is not None and prediction.interval_upper is not None:
        interval = {"lower": float(prediction.interval_lower), "upper": float(prediction.interval_upper), "level": 0.95}
    return {
        "prediction_id": prediction.id,
        "case_id": prediction.case_id,
        "cutoff": local_date(prediction.data_cutoff),
        "risk_probability": float(prediction.risk_probability),
        "probability_interval": interval,
        "confidence": float(prediction.confidence),
        "risk_level": prediction.risk_level,
        "wallet_score": int(prediction.wallet_score),
        "decision_threshold": float(prediction.decision_threshold) if prediction.decision_threshold is not None else None,
        "alert_triggered": prediction.alert_triggered,
        "model_version": prediction.model_version,
        "training_source": "SYNTHETIC",
    }


def _naive_utc(value: datetime) -> datetime:
    return to_utc_naive(value)


def _trigger_report_out(report: DysregulationTriggerReport | None, event: DysregulationEvent) -> dict:
    if report is not None:
        return {
            "raw_text": report.raw_text,
            "analysis_status": report.analysis_status,
            "reported_by_type": report.reported_by_type,
            "observed_at": as_utc(report.observed_at),
            "recorded_at": as_utc(report.recorded_at),
            "analysis_model": report.analysis_model,
            "analysis_version": report.analysis_version,
            "tags": [{"tag": tag.tag, "confidence": float(tag.confidence) if tag.confidence is not None else None} for tag in report.tags],
        }
    text = event.detonante_gatillante
    legacy_tags = KeywordTriggerAnalyzer().analyze(text).tags if text else []
    return {
        "raw_text": text,
        "analysis_status": "LEGACY" if text else "NOT_REPORTED",
        "reported_by_type": None,
        "observed_at": as_utc(event.fecha_hora),
        "recorded_at": as_utc(event.fecha_hora),
        "analysis_model": None,
        "analysis_version": None,
        "tags": [{"tag": tag.tag, "confidence": tag.confidence} for tag in legacy_tags],
    }


def _event_out(event: DysregulationEvent) -> dict:
    return {
        "id": event.id_evento,
        "case_id": event.id_caso,
        "occurred_at": as_utc(event.fecha_hora),
        "type": event.tipo_evento,
        "intensity": event.intensidad,
        "severity_level": event.severity_level,
        "client_event_id": event.client_event_id,
    }


def _intervention_out(intervention: InterventionRecord) -> dict:
    return {
        "id": intervention.id,
        "case_id": intervention.case_id,
        "prediction_id": intervention.prediction_id,
        "occurred_at": as_utc(intervention.occurred_at),
        "recorded_at": as_utc(intervention.recorded_at),
        "intervention_type": intervention.intervention_type,
        "description": intervention.description,
        "adherence": intervention.adherence,
        "outcome_observed_at": as_utc(intervention.outcome_observed_at),
        "outcome": intervention.outcome,
        "outcome_notes": intervention.outcome_notes,
        "client_intervention_id": intervention.client_intervention_id,
    }


def _adaptive_response_out(response: AdaptiveResponse) -> dict:
    return {
        "id": response.id,
        "case_id": response.case_id,
        "question_id": response.question_id,
        "feature_name": response.feature_name,
        "raw_answer": response.raw_answer,
        "normalized_value": response.normalized_value,
        "observed_at": as_utc(response.observed_at),
        "recorded_at": as_utc(response.recorded_at),
        "source": response.source,
        "client_response_id": response.client_response_id,
    }
@router.get(
    "/health",
    response_model=HealthOut,
    responses={503: {"model": HealthOut, "description": "Database unavailable"}},
)
def health():
    """Report API, database, model and contract availability separately."""

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "database": "unavailable",
                "model": "unknown",
                "contract_version": settings.api_contract_version,
                "timezone": settings.application_timezone,
            },
        )

    model_status = (
        "available"
        if (Path("artifacts/model.joblib").is_file() and Path("artifacts/model_metadata.json").is_file())
        else "missing"
    )
    return {
        "status": "ok" if model_status == "available" else "degraded",
        "database": "ok",
        "model": model_status,
        "contract_version": settings.api_contract_version,
        "timezone": settings.application_timezone,
    }
@router.get("/cases", response_model=list[CaseOut])
def cases(db: Session = Depends(get_db)): return list_cases(db)
@router.get("/cases/{case_id}", response_model=CaseOut)
def case_detail(case_id: str, db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    return result
@router.get("/cases/{case_id}/timeline", response_model=list[TimelineItem])
def timeline(case_id: str, db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    return case_timeline(result)


@router.post("/cases/{case_id}/dysregulations", response_model=DysregulationCreateOut, status_code=201)
def create_dysregulation(case_id: str, payload: DysregulationCreateIn, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")

    occurred_at = _naive_utc(payload.occurred_at)
    client_event_id = payload.client_event_id.strip()
    duplicate = db.scalar(
        select(DysregulationEvent)
        .options(selectinload(DysregulationEvent.trigger_report).selectinload(DysregulationTriggerReport.tags))
        .where(DysregulationEvent.client_event_id == client_event_id)
    )
    if duplicate is not None:
        if duplicate.id_caso != case_id:
            raise HTTPException(status_code=409, detail="client_event_id belongs to another case")
        raw_text = payload.suspected_trigger_text.strip() if payload.suspected_trigger_text else None
        if (
            duplicate.fecha_hora != occurred_at
            or duplicate.tipo_evento != payload.type.strip()
            or duplicate.intensidad != payload.intensity.strip()
            or duplicate.detonante_gatillante != (raw_text or "")
            or duplicate.estrategia_calma_aplicada != payload.strategy_applied.strip()
            or duplicate.resultado_estrategia != payload.strategy_result.strip()
        ):
            raise HTTPException(status_code=409, detail="client_event_id already exists with another request")
        return {
            "event": _event_out(duplicate),
            "trigger_report": _trigger_report_out(duplicate.trigger_report, duplicate) if duplicate.trigger_report else None,
        }

    raw_text = payload.suspected_trigger_text.strip() if payload.suspected_trigger_text else None
    intensity = payload.intensity.strip()
    event = DysregulationEvent(
        id_evento=f"EVT-{uuid4().hex}",
        id_caso=case_id,
        fecha_hora=occurred_at,
        tipo_evento=payload.type.strip(),
        intensidad=intensity,
        severity_level=severity_level_from_intensity(intensity),
        detonante_gatillante=raw_text or "",
        estrategia_calma_aplicada=payload.strategy_applied.strip(),
        resultado_estrategia=payload.strategy_result.strip(),
        client_event_id=client_event_id,
    )
    db.add(event)
    db.flush()

    report = None
    if raw_text:
        analyzed = trigger_analyzer().analyze(raw_text)
        now = datetime.now(UTC).replace(tzinfo=None)
        report = DysregulationTriggerReport(
            case_id=case_id,
            event_id=event.id_evento,
            raw_text=raw_text,
            reported_by_type=payload.reported_by_type,
            observed_at=occurred_at,
            recorded_at=now,
            analysis_status=analyzed.status,
            analysis_model=analyzed.model,
            analysis_version=analyzed.version,
            created_at=now,
            updated_at=now,
        )
        report.tags.extend(
            DysregulationTriggerTag(
                tag=item.tag,
                confidence=item.confidence,
                extractor=analyzed.extractor,
                created_at=now,
            )
            for item in analyzed.tags
        )
        db.add(report)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        duplicate = db.scalar(
            select(DysregulationEvent)
            .options(selectinload(DysregulationEvent.trigger_report).selectinload(DysregulationTriggerReport.tags))
            .where(DysregulationEvent.client_event_id == client_event_id)
        )
        if duplicate is not None:
            if duplicate.id_caso != case_id:
                raise HTTPException(status_code=409, detail="client_event_id belongs to another case")
            return {
                "event": _event_out(duplicate),
                "trigger_report": _trigger_report_out(duplicate.trigger_report, duplicate) if duplicate.trigger_report else None,
            }
        raise HTTPException(status_code=409, detail="Could not create dysregulation event") from exc

    db.refresh(event)
    if report is not None:
        db.refresh(report)
    return {
        "event": _event_out(event),
        "trigger_report": _trigger_report_out(report, event) if report is not None else None,
    }


@router.get("/cases/{case_id}/dysregulations", response_model=DysregulationHistoryOut)
def list_dysregulations(
    case_id: str,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    from_date: date | None = Query(None, alias="from"),
    to_date: date | None = Query(None, alias="to"),
    intensity: str | None = Query(None),
    severity_level: int | None = Query(None, ge=0, le=4),
    order: Literal["asc", "desc"] = Query("desc"),
    db: Session = Depends(get_db),
):
    if get_case(db, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=422, detail="from must be before or equal to to")

    filters = [DysregulationEvent.id_caso == case_id]
    if from_date:
        filters.append(DysregulationEvent.fecha_hora >= local_day_bounds(from_date)[0])
    if to_date:
        filters.append(DysregulationEvent.fecha_hora < local_day_bounds(to_date)[1])
    intensity_level = severity_level_from_intensity(intensity)
    if severity_level is not None and intensity_level is not None and severity_level != intensity_level:
        raise HTTPException(status_code=422, detail="intensity and severity_level do not match")
    requested_level = severity_level if severity_level is not None else intensity_level
    if requested_level is not None:
        filters.append(DysregulationEvent.severity_level == requested_level)
    elif intensity:
        filters.append(DysregulationEvent.intensidad == intensity)

    total = db.scalar(select(func.count()).select_from(DysregulationEvent).where(*filters)) or 0
    ordering = DysregulationEvent.fecha_hora.asc() if order == "asc" else DysregulationEvent.fecha_hora.desc()
    tie_breaker = DysregulationEvent.id_evento.asc() if order == "asc" else DysregulationEvent.id_evento.desc()
    events = db.scalars(
        select(DysregulationEvent)
        .options(selectinload(DysregulationEvent.trigger_report).selectinload(DysregulationTriggerReport.tags))
        .where(*filters)
        .order_by(ordering, tie_breaker)
        .offset(offset)
        .limit(limit)
    ).all()
    items = []
    for event in events:
        report = _trigger_report_out(event.trigger_report, event)
        items.append({
            "event_id": event.id_evento,
            "occurred_at": as_utc(event.fecha_hora),
            "type": event.tipo_evento,
            "intensity": event.intensidad,
            "severity_level": event.severity_level,
            "suspected_trigger": {"raw_text": report["raw_text"], "tags": [tag["tag"] for tag in report["tags"]]},
            "strategy": {"description": event.estrategia_calma_aplicada, "result": event.resultado_estrategia},
        })
    return {"case_id": case_id, "total": total, "items": items}


@router.get("/cases/{case_id}/dysregulations/{event_id}", response_model=DysregulationDetailOut)
def dysregulation_detail(case_id: str, event_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    event = db.scalar(
        select(DysregulationEvent)
        .options(selectinload(DysregulationEvent.trigger_report).selectinload(DysregulationTriggerReport.tags))
        .where(DysregulationEvent.id_evento == event_id, DysregulationEvent.id_caso == case_id)
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Dysregulation event not found")

    previous_prediction = db.scalar(
        select(Prediction)
        .where(Prediction.case_id == case_id, Prediction.data_cutoff < event.fecha_hora)
        .order_by(Prediction.data_cutoff.desc(), Prediction.prediction_time.desc(), Prediction.id.desc())
        .limit(1)
    )
    prediction_before = None
    if previous_prediction is not None:
        prediction_before = {
            "id": previous_prediction.id,
            "risk_probability": float(previous_prediction.risk_probability),
            "confidence": float(previous_prediction.confidence),
            "created_at": as_utc(previous_prediction.prediction_time),
            "model_version": previous_prediction.model_version,
        }
    report = _trigger_report_out(event.trigger_report, event)
    return {
        "event": _event_out(event),
        "trigger_analysis": report,
        "strategy": {"description": event.estrategia_calma_aplicada, "result": event.resultado_estrategia},
        "context": {"prediction_before_event": prediction_before},
    }

@router.get("/cases/{case_id}/features", response_model=FeaturesOut)
def features(case_id: str, cutoff: date = Query(..., description="Fecha de corte inclusiva (YYYY-MM-DD)"), db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    return FeatureBuilder().build(result, cutoff)

@router.post("/cases/{case_id}/predict", response_model=PredictionOut)
def predict(case_id: str, request: PredictRequest, db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    try:
        cutoff = _naive_utc(request.cutoff) if isinstance(request.cutoff, datetime) else request.cutoff
        output = predict_case(db, result, cutoff)
        db.commit()
        return output
    except (FileNotFoundError, TypeError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from exc

@router.get("/cases/{case_id}/predictions/latest", response_model=PredictionOut)
def latest_prediction(case_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None: raise HTTPException(status_code=404, detail="Case not found")
    prediction = db.scalar(select(Prediction).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    if prediction is None: raise HTTPException(status_code=404, detail="No prediction found for case")
    case = get_case(db, case_id)
    result = _prediction_out(prediction)
    try:
        model = load_model(Path("artifacts") / "model.joblib")
        confidence = __import__("app.prediction.confidence", fromlist=["ConfidenceService"]).ConfidenceService().calculate(model, case, prediction.data_cutoff, FeatureBuilder().build(case, prediction.data_cutoff)["features"])
        result["components"] = confidence.components
        result["missing_features"] = confidence.missing_features
        result["probability_interval"] = confidence.probability_interval
    except (FileNotFoundError, TypeError, ValueError):
        pass
    return result

@router.get("/model/info")
def model_info():
    import json
    path = Path("artifacts/model_metadata.json")
    if not path.is_file(): raise HTTPException(status_code=404, detail="Model metadata not found")
    return json.loads(path.read_text(encoding="utf-8"))

@router.get("/cases/{case_id}/data-quality")
def data_quality(case_id: str, db: Session = Depends(get_db)):
    case = get_case(db, case_id)
    if case is None: raise HTTPException(status_code=404, detail="Case not found")
    fields = ("calidad_sueno", "modo_despertar", "adherencia_medicacion", "estado_gastrointestinal", "nivel_regulacion_general_dia")
    total = len(case.daily_followups) * len(fields)
    missing = sum(getattr(row, field) in (None, "") for row in case.daily_followups for field in fields)
    result = {"case_id": case_id, "daily_followups": len(case.daily_followups), "missing_values": missing, "total_values": total, "missingness_rate": round(missing / total, 6) if total else 0.0}
    prediction = db.scalar(select(Prediction).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    if prediction is not None:
        try:
            model = load_model(Path("artifacts") / "model.joblib")
            confidence = __import__("app.prediction.confidence", fromlist=["ConfidenceService"]).ConfidenceService().calculate(model, case, prediction.data_cutoff, FeatureBuilder().build(case, prediction.data_cutoff)["features"])
            result.update({"confidence": confidence.confidence, "components": confidence.components, "missing_features": confidence.missing_features})
        except (FileNotFoundError, TypeError, ValueError):
            pass
    return result

@router.post("/cases/{case_id}/adaptive-responses", response_model=AdaptivePredictionOut, status_code=201)
def adaptive_response(case_id: str, payload: AdaptiveResponseIn, db: Session = Depends(get_db)):
    case = get_case(db, case_id)
    if case is None: raise HTTPException(status_code=404, detail="Case not found")
    if not options_payload(payload.feature_name):
        raise HTTPException(status_code=422, detail="Unsupported feature")
    if payload.question_id != f"{case_id}:{payload.feature_name}": raise HTTPException(status_code=422, detail="question_id does not belong to case")
    normalized = normalize_answer(payload.feature_name, payload.raw_answer)
    if normalized is None: raise HTTPException(status_code=422, detail="Invalid value for feature")
    duplicate = db.scalar(select(AdaptiveResponse).where(AdaptiveResponse.client_response_id == payload.client_response_id))
    if duplicate is not None:
        if duplicate.case_id != case_id:
            raise HTTPException(status_code=409, detail="client_response_id belongs to another case")
        duplicate_observed_at = _naive_utc(payload.observed_at)
        if (
            duplicate.question_id != payload.question_id
            or duplicate.feature_name != payload.feature_name
            or duplicate.raw_answer != payload.raw_answer
            or duplicate.normalized_value != normalized
            or duplicate.observed_at != duplicate_observed_at
            or duplicate.source != payload.source
        ):
            raise HTTPException(status_code=409, detail="client_response_id already exists with another request")
        prediction = db.scalar(select(Prediction).where(Prediction.id == duplicate.prediction_id)) if duplicate.prediction_id else None
        if prediction is None: raise HTTPException(status_code=409, detail="client_response_id already exists")
        return {"response": _adaptive_response_out(duplicate), "prediction_before": _prediction_out(prediction), "prediction_after": _prediction_out(prediction)}
    received = datetime.now(UTC).replace(tzinfo=None)
    observed_at = _naive_utc(payload.observed_at)
    after_cutoff = max(observed_at, received)
    # Compare both estimates at the same availability horizon.  The before
    # estimate is computed before inserting the response, while the after
    # estimate is computed after receipt-time visibility is enabled.
    before = predict_case(db, case, after_cutoff)
    before_prediction = db.get(Prediction, before["prediction_id"])
    response = AdaptiveResponse(case_id=case_id, prediction_id=before_prediction.id, question_id=payload.question_id, feature_name=payload.feature_name, raw_answer=payload.raw_answer, normalized_value=normalized, observed_at=observed_at, recorded_at=received, source=payload.source, client_response_id=payload.client_response_id, created_at=received)
    db.add(response); db.flush()
    field = {"sleep_quality":"calidad_sueno", "wake_state":"modo_despertar", "regulation":"nivel_regulacion_general_dia", "gastrointestinal":"estado_gastrointestinal", "medication_adherence":"adherencia_medicacion"}[payload.feature_name]
    observed_date = local_date(observed_at)
    row = next((x for x in case.daily_followups if x.fecha == observed_date), None)
    if row is None:
        row = DailyFollowup(id_registro_diario=f"{case_id}-ADAPT-{response.id}", id_caso=case_id, fecha=observed_date)
        db.add(row); case.daily_followups.append(row)
    if getattr(row, field) not in (None, ""):
        db.rollback(); raise HTTPException(status_code=409, detail="Existing value not silently overwritten")
    setattr(row, field, normalized); row.adaptive_response_id = response.id
    db.commit()
    db.expire_all()
    case = get_case(db, case_id)
    # The received answer may describe an earlier observation.  The after
    # prediction must be evaluated at a cutoff that is not earlier than the
    # receipt time, otherwise the recorded answer would correctly remain
    # hidden by the point-in-time contract.
    after = predict_case(db, case, after_cutoff)
    db.commit()
    response = db.get(AdaptiveResponse, response.id)
    return {
        "response": _adaptive_response_out(response),
        "prediction_before": before,
        "prediction_after": after,
    }

@router.get("/cases/{case_id}/predictions/latest/explanation", response_model=list[PredictionExplanationItem])
def latest_prediction_explanation(case_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None: raise HTTPException(status_code=404, detail="Case not found")
    prediction = db.scalar(select(Prediction).options(selectinload(Prediction.factors)).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    if prediction is None: raise HTTPException(status_code=404, detail="No prediction found for case")
    return [
        {
            "feature": factor.feature,
            "label": feature_label(factor.feature),
            "value": factor.value,
            "direction": factor.direction,
            "relative_contribution": float(factor.relative_contribution),
        }
        for factor in prediction.factors
    ]

@router.get("/cases/{case_id}/predictions/latest/explanation/text", response_model=ExplanationTextOut)
def latest_prediction_explanation_text(case_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None: raise HTTPException(status_code=404, detail="Case not found")
    prediction = db.scalar(select(Prediction).options(selectinload(Prediction.factors)).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    if prediction is None: raise HTTPException(status_code=404, detail="No prediction found for case")
    factors = [{"feature": factor.feature, "value": factor.value, "direction": factor.direction, "relative_contribution": float(factor.relative_contribution)} for factor in prediction.factors]
    return {"explanation": explanation_generator().generate(factors)}


@router.get("/cases/{case_id}/predictions/latest/change-explanation", response_model=RiskChangeExplanationOut)
def latest_prediction_change_explanation(case_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    predictions = db.scalars(
        select(Prediction)
        .options(selectinload(Prediction.factors))
        .where(Prediction.case_id == case_id)
        .order_by(Prediction.prediction_time.desc(), Prediction.id.desc())
    ).all()
    if not predictions:
        raise HTTPException(status_code=404, detail="No prediction found for case")
    current = predictions[0]
    # Several predictions can be created at one cutoff (for example adaptive
    # before/after).  They are a within-dialog delta, not a day-over-day delta.
    previous = next(
        (item for item in predictions[1:] if item.data_cutoff < current.data_cutoff),
        None,
    )
    return {"case_id": case_id, **RiskChangeExplanationService().compare(previous, current)}

@router.get("/cases/{case_id}/adaptive-question", response_model=AdaptiveQuestionOut)
def adaptive_question(case_id: str, db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    prediction = db.scalar(select(Prediction).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    cutoff = local_date(prediction.data_cutoff) if prediction is not None else max((record.fecha for record in result.daily_followups), default=date.today())
    try:
        model = load_model(Path("artifacts") / "model.joblib")
        features = FeatureBuilder().build(result, cutoff)["features"]
        return AdaptiveQuestionService().recommend(model, result, cutoff, features)
    except (FileNotFoundError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

@router.get("/cases/{case_id}/strategies", response_model=StrategiesOut)
def strategies(case_id: str, cutoff: date = Query(..., description="Fecha de corte inclusiva (YYYY-MM-DD)"), db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    features = FeatureBuilder().build(result, cutoff)["features"]
    return StrategyService(text_signal_extractor()).recommend(result, cutoff, features)


@router.post("/cases/{case_id}/interventions", response_model=InterventionOut, status_code=201)
def create_intervention(case_id: str, payload: InterventionCreateIn, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    duplicate = db.scalar(
        select(InterventionRecord).where(
            InterventionRecord.client_intervention_id == payload.client_intervention_id.strip()
        )
    )
    if duplicate is not None:
        if duplicate.case_id != case_id:
            raise HTTPException(status_code=409, detail="client_intervention_id belongs to another case")
        occurred_at = _naive_utc(payload.occurred_at)
        if (
            duplicate.prediction_id != payload.prediction_id
            or duplicate.occurred_at != occurred_at
            or duplicate.intervention_type != payload.intervention_type.strip()
            or duplicate.description != payload.description.strip()
            or duplicate.adherence != payload.adherence
        ):
            raise HTTPException(status_code=409, detail="client_intervention_id already exists with another request")
        return _intervention_out(duplicate)
    if payload.prediction_id is not None:
        prediction = db.get(Prediction, payload.prediction_id)
        if prediction is None or prediction.case_id != case_id:
            raise HTTPException(status_code=422, detail="prediction_id does not belong to case")
    now = datetime.now(UTC).replace(tzinfo=None)
    occurred_at = _naive_utc(payload.occurred_at)
    intervention = InterventionRecord(
        case_id=case_id,
        prediction_id=payload.prediction_id,
        occurred_at=occurred_at,
        recorded_at=now,
        intervention_type=payload.intervention_type.strip(),
        description=payload.description.strip(),
        adherence=payload.adherence,
        client_intervention_id=payload.client_intervention_id.strip(),
        created_at=now,
        updated_at=now,
    )
    db.add(intervention)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="client_intervention_id already exists") from exc
    db.refresh(intervention)
    return _intervention_out(intervention)


@router.get("/cases/{case_id}/interventions", response_model=list[InterventionOut])
def list_interventions(
    case_id: str,
    from_date: date | None = Query(None, alias="from"),
    to_date: date | None = Query(None, alias="to"),
    db: Session = Depends(get_db),
):
    if get_case(db, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=422, detail="from must be before or equal to to")
    filters = [InterventionRecord.case_id == case_id]
    if from_date:
        filters.append(InterventionRecord.occurred_at >= local_day_bounds(from_date)[0])
    if to_date:
        filters.append(InterventionRecord.occurred_at < local_day_bounds(to_date)[1])
    records = db.scalars(
        select(InterventionRecord)
        .where(*filters)
        .order_by(InterventionRecord.occurred_at.desc(), InterventionRecord.id.desc())
    ).all()
    return [_intervention_out(item) for item in records]


@router.get(
    "/cases/{case_id}/interventions/effectiveness",
    response_model=InterventionEffectivenessOut,
)
def intervention_effectiveness(case_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    records = db.scalars(
        select(InterventionRecord).where(InterventionRecord.case_id == case_id)
    ).all()
    completed = [item for item in records if item.outcome is not None]
    outcomes = {
        outcome: sum(item.outcome == outcome for item in completed)
        for outcome in ("REGULATED", "PARTIAL", "NO_CHANGE", "WORSENED", "UNKNOWN")
    }
    by_type = {}
    for item in completed:
        group = by_type.setdefault(item.intervention_type, {"completed": 0, "regulated": 0, "worsened": 0})
        group["completed"] += 1
        group["regulated"] += int(item.outcome == "REGULATED")
        group["worsened"] += int(item.outcome == "WORSENED")
    for group in by_type.values():
        group["regulated_rate"] = round(group["regulated"] / group["completed"], 6) if group["completed"] else None
    return {
        "case_id": case_id,
        "interventions": len(records),
        "completed_outcomes": len(completed),
        "outcome_completion_rate": round(len(completed) / len(records), 6) if records else 0.0,
        "regulated_rate": round(outcomes["REGULATED"] / len(completed), 6) if completed else None,
        "outcomes": outcomes,
        "by_intervention_type": by_type,
        "causal_effect_estimated": False,
        "reason": "DESCRIPTIVE_ONLY_NO_CONTROL_GROUP",
    }


@router.patch("/cases/{case_id}/interventions/{intervention_id}/outcome", response_model=InterventionOut)
def update_intervention_outcome(
    case_id: str,
    intervention_id: int,
    payload: InterventionOutcomeIn,
    db: Session = Depends(get_db),
):
    intervention = db.scalar(
        select(InterventionRecord).where(
            InterventionRecord.id == intervention_id,
            InterventionRecord.case_id == case_id,
        )
    )
    if intervention is None:
        raise HTTPException(status_code=404, detail="Intervention not found")
    observed_at = _naive_utc(payload.outcome_observed_at)
    if observed_at < intervention.occurred_at:
        raise HTTPException(status_code=422, detail="outcome_observed_at must not precede intervention")
    if intervention.outcome is not None:
        same = (
            intervention.outcome == payload.outcome
            and intervention.outcome_observed_at == observed_at
            and intervention.outcome_notes == payload.notes
        )
        if not same:
            raise HTTPException(status_code=409, detail="Outcome already recorded and is immutable")
        return _intervention_out(intervention)
    intervention.outcome_observed_at = observed_at
    intervention.outcome = payload.outcome
    intervention.outcome_notes = payload.notes
    intervention.updated_at = datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    db.refresh(intervention)
    return _intervention_out(intervention)

@router.post("/backtesting/run")
def run_backtesting(request: BacktestingRunRequest, db: Session = Depends(get_db)):
    try:
        return BacktestingService().run(db, request.source.upper(), request.seed)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get("/backtesting/latest")
def latest_backtesting():
    try:
        return BacktestingService.latest()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
