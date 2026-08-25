from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Case, DataOrigin
from app.services.feature_builder import FeatureBuilder
from app.prediction.risk_model import FEATURE_NAMES, LogisticRiskModel, save_model


VALID_SOURCES = {"SYNTHETIC", "REAL", "COMBINED"}


def _cases(db: Session, source: str):
    if source not in VALID_SOURCES: raise ValueError(f"training_source inválido: {source}")
    query = select(Case).options(selectinload(Case.daily_followups), selectinload(Case.sessions), selectinload(Case.dysregulation_events)).order_by(Case.id_caso)
    if source == "SYNTHETIC": query = query.where(Case.data_origin == DataOrigin.SYNTHETIC)
    elif source == "REAL": query = query.where(Case.data_origin == DataOrigin.REAL)
    return db.scalars(query).all()


def build_training_set(db: Session, source: str, builder: FeatureBuilder | None = None):
    builder = builder or FeatureBuilder()
    rows, labels = [], []
    for case in _cases(db, source):
        observed_days = {record.fecha for record in case.daily_followups}
        event_days = {event.fecha_hora.date() for event in case.dysregulation_events}
        for cutoff in sorted(observed_days):
            # A label is only created when D+1 is an observed historical day.
            if cutoff + timedelta(days=1) not in observed_days: continue
            rows.append(builder.build(case, cutoff)["features"])
            labels.append(int(cutoff + timedelta(days=1) in event_days))
    return rows, labels


def train_model(db: Session, source: str = "SYNTHETIC", seed: int = 42, artifacts_dir: Path = Path("artifacts")) -> dict:
    rows, labels = build_training_set(db, source)
    if not rows: raise ValueError(f"No hay ejemplos de entrenamiento para source={source}")
    model = LogisticRiskModel()
    model.pipeline.named_steps["classifier"].set_params(random_state=seed)
    model.fit(rows, labels)
    version = "logistic-risk-v1"
    metadata = {
        "version": version,
        "training_date": date.today().isoformat(),
        "training_source": source,
        "number_examples": len(labels),
        "positive_examples": sum(labels),
        "features": list(FEATURE_NAMES),
        "seed": seed,
        "clinical_validation": False,
    }
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    save_model(model, artifacts_dir / "model.joblib")
    (artifacts_dir / "model_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata
