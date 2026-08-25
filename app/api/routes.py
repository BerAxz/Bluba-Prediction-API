from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.db.session import get_db
from app.repositories.cases import get_case, list_cases
from app.models import Prediction
from app.schemas.case import AdaptiveQuestionOut, BacktestingRunRequest, CaseOut, ExplanationTextOut, FeaturesOut, PredictRequest, PredictionExplanationItem, PredictionOut, StrategiesOut, TimelineItem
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
