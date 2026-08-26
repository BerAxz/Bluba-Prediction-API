from datetime import UTC, date, datetime, time
import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import Case, Prediction
from app.models import PredictionMissingFeature
from app.prediction.risk_model import load_model
from app.prediction.explanation import PredictionExplanationService
from app.prediction.confidence import ConfidenceService
from app.services.feature_builder import FeatureBuilder


def predict_case(db: Session, case: Case, cutoff: date | datetime, artifacts_dir: Path = Path("artifacts")) -> dict:
    metadata_path = artifacts_dir / "model_metadata.json"
    if not metadata_path.is_file(): raise FileNotFoundError(f"No existe metadata del modelo: {metadata_path}")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    model = load_model(artifacts_dir / "model.joblib")
    if isinstance(cutoff, datetime) and cutoff.tzinfo:
        cutoff = cutoff.astimezone(UTC).replace(tzinfo=None)
    features = FeatureBuilder().build(case, cutoff)["features"]
    probability = model.predict_probability(features)
    cutoff_date = cutoff.date() if isinstance(cutoff, datetime) else cutoff
    confidence_result = ConfidenceService().calculate(model, case, cutoff, features, probability)
    risk_level = "LOW" if probability < 0.35 else ("MODERATE" if probability < 0.65 else "HIGH")
    wallet_score = round(100 * (1 - probability))
    data_cutoff = cutoff if isinstance(cutoff, datetime) else datetime.combine(cutoff, time.max)
    decision_threshold = float(metadata.get("alert_threshold", {}).get("threshold", 0.5))
    alert_triggered = probability >= decision_threshold
    prediction = Prediction(
        case_id=case.id_caso,
        prediction_time=datetime.now(UTC).replace(tzinfo=None),
        data_cutoff=data_cutoff,
        prediction_horizon_hours=24,
        risk_probability=probability,
        wallet_score=wallet_score,
        risk_level=risk_level,
        confidence=confidence_result.confidence,
        trend=features.get("regulation_trend_3_days", "__MISSING__"),
        alert_type="DYSREGULATION_NEXT_DAY",
        model_version=metadata["version"],
        decision_threshold=decision_threshold,
        alert_triggered=alert_triggered,
        interval_lower=confidence_result.interval_lower,
        interval_upper=confidence_result.interval_upper,
    )
    db.add(prediction)
    db.flush()
    PredictionExplanationService().persist(db, prediction, PredictionExplanationService().explain(model, features))
    prediction.missing_features.extend(
        PredictionMissingFeature(**{key: value for key, value in item.items() if key != "coverage_penalty"})
        for item in confidence_result.missing_features
    )
    return {
        "prediction_id": prediction.id,
        "case_id": case.id_caso,
        "cutoff": cutoff_date,
        "risk_probability": round(probability, 4),
        "probability_interval": confidence_result.probability_interval,
        "confidence": confidence_result.confidence,
        "components": confidence_result.components,
        "missing_features": confidence_result.missing_features,
        "risk_level": risk_level,
        "wallet_score": wallet_score,
        "decision_threshold": round(decision_threshold, 4),
        "alert_triggered": alert_triggered,
        "model_version": metadata["version"],
        "training_source": metadata["training_source"],
    }
