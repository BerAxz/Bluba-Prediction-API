from datetime import UTC, date, datetime, time
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.db.session import get_db
from app.repositories.cases import get_case, list_cases
from app.models import AdaptiveResponse, DailyFollowup, Prediction
from app.schemas.case import AdaptivePredictionOut, AdaptiveQuestionOut, AdaptiveResponseIn, BacktestingRunRequest, CaseOut, ExplanationTextOut, FeaturesOut, PredictRequest, PredictionExplanationItem, PredictionOut, StrategiesOut, TimelineItem
from app.services.feature_builder import FeatureBuilder
from app.services.timeline import case_timeline
from app.prediction.service import predict_case
from app.prediction.adaptive_question import AdaptiveQuestionService
from app.prediction.risk_model import load_model
from pathlib import Path
from app.services.strategy import StrategyService
from app.nlp.services import explanation_generator, text_signal_extractor
from app.prediction.backtesting import BacktestingService

router = APIRouter()

def _prediction_out(prediction: Prediction) -> dict:
    return {"case_id": prediction.case_id, "cutoff": prediction.data_cutoff.date(), "risk_probability": float(prediction.risk_probability), "confidence": float(prediction.confidence), "risk_level": prediction.risk_level, "wallet_score": int(prediction.wallet_score), "model_version": prediction.model_version, "training_source": "SYNTHETIC"}
@router.get("/health")
def health(): return {"status": "ok"}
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
        output = predict_case(db, result, request.cutoff)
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
        confidence = __import__("app.prediction.confidence", fromlist=["ConfidenceService"]).ConfidenceService().calculate(model, case, prediction.data_cutoff.date(), FeatureBuilder().build(case, prediction.data_cutoff.date())["features"])
        result["components"] = confidence.components
        result["missing_features"] = confidence.missing_features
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
            confidence = __import__("app.prediction.confidence", fromlist=["ConfidenceService"]).ConfidenceService().calculate(model, case, prediction.data_cutoff.date(), FeatureBuilder().build(case, prediction.data_cutoff.date())["features"])
            result.update({"confidence": confidence.confidence, "components": confidence.components, "missing_features": confidence.missing_features})
        except (FileNotFoundError, TypeError, ValueError):
            pass
    return result

@router.post("/cases/{case_id}/adaptive-responses", response_model=AdaptivePredictionOut, status_code=201)
def adaptive_response(case_id: str, payload: AdaptiveResponseIn, db: Session = Depends(get_db)):
    case = get_case(db, case_id)
    if case is None: raise HTTPException(status_code=404, detail="Case not found")
    allowed = {
        "sleep_quality": {"INTERRUPTED": "Interrumpido", "DIFFICULTY_FALLING_ASLEEP": "Dificultad de Conciliación", "RESTFUL": "Reparador"},
        "wake_state": {"IRRITABLE": "Irritable/Llorando", "CALM": "Tranquilo"},
        "regulation": {"EXCELLENT": "Excelente", "STABLE_WITH_SUPPORT": "Estable con Apoyo", "FREQUENT_DYSREGULATION": "Desregulación Frecuente"},
        "gastrointestinal": {"NORMAL": "Normal", "CONSTIPATION": "Estreñimiento", "DIARRHEA": "Diarrea"},
        "medication_adherence": {"ADHERENT": "Adherente", "PARTIAL": "Parcial", "NOT_APPLICABLE": "No Aplica"},
    }
    if payload.feature_name not in allowed: raise HTTPException(status_code=422, detail="Unsupported feature")
    if payload.question_id != f"{case_id}:{payload.feature_name}": raise HTTPException(status_code=422, detail="question_id does not belong to case")
    normalized = allowed[payload.feature_name].get(payload.raw_answer.strip().upper())
    if normalized is None: raise HTTPException(status_code=422, detail="Invalid value for feature")
    duplicate = db.scalar(select(AdaptiveResponse).where(AdaptiveResponse.client_response_id == payload.client_response_id))
    if duplicate is not None:
        prediction = db.scalar(select(Prediction).where(Prediction.id == duplicate.prediction_id)) if duplicate.prediction_id else None
        if prediction is None: raise HTTPException(status_code=409, detail="client_response_id already exists")
        return {"response": duplicate, "prediction_before": _prediction_out(prediction), "prediction_after": _prediction_out(prediction)}
    received = datetime.now(UTC).replace(tzinfo=None)
    after_cutoff = max(payload.observed_at.date(), received.date())
    # Compare both estimates at the same availability horizon.  The before
    # estimate is computed before inserting the response, while the after
    # estimate is computed after receipt-time visibility is enabled.
    before = predict_case(db, case, after_cutoff)
    before_prediction = db.get(Prediction, before["prediction_id"])
    response = AdaptiveResponse(case_id=case_id, prediction_id=before_prediction.id, question_id=payload.question_id, feature_name=payload.feature_name, raw_answer=payload.raw_answer, normalized_value=normalized, observed_at=payload.observed_at.replace(tzinfo=None), recorded_at=received, source=payload.source, client_response_id=payload.client_response_id, created_at=received)
    db.add(response); db.flush()
    field = {"sleep_quality":"calidad_sueno", "wake_state":"modo_despertar", "regulation":"nivel_regulacion_general_dia", "gastrointestinal":"estado_gastrointestinal", "medication_adherence":"adherencia_medicacion"}[payload.feature_name]
    row = next((x for x in case.daily_followups if x.fecha == payload.observed_at.date()), None)
    if row is None:
        row = DailyFollowup(id_registro_diario=f"{case_id}-ADAPT-{response.id}", id_caso=case_id, fecha=payload.observed_at.date())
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
    return {"response": response, "prediction_before": before, "prediction_after": after}

@router.get("/cases/{case_id}/predictions/latest/explanation", response_model=list[PredictionExplanationItem])
def latest_prediction_explanation(case_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None: raise HTTPException(status_code=404, detail="Case not found")
    prediction = db.scalar(select(Prediction).options(selectinload(Prediction.factors)).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    if prediction is None: raise HTTPException(status_code=404, detail="No prediction found for case")
    return prediction.factors

@router.get("/cases/{case_id}/predictions/latest/explanation/text", response_model=ExplanationTextOut)
def latest_prediction_explanation_text(case_id: str, db: Session = Depends(get_db)):
    if get_case(db, case_id) is None: raise HTTPException(status_code=404, detail="Case not found")
    prediction = db.scalar(select(Prediction).options(selectinload(Prediction.factors)).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    if prediction is None: raise HTTPException(status_code=404, detail="No prediction found for case")
    factors = [{"feature": factor.feature, "value": factor.value, "direction": factor.direction, "relative_contribution": float(factor.relative_contribution)} for factor in prediction.factors]
    return {"explanation": explanation_generator().generate(factors)}

@router.get("/cases/{case_id}/adaptive-question", response_model=AdaptiveQuestionOut)
def adaptive_question(case_id: str, db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    prediction = db.scalar(select(Prediction).where(Prediction.case_id == case_id).order_by(Prediction.prediction_time.desc(), Prediction.id.desc()).limit(1))
    cutoff = prediction.data_cutoff.date() if prediction is not None else max((record.fecha for record in result.daily_followups), default=date.today())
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
