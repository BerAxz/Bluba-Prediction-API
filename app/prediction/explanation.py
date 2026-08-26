from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from app.models import Prediction, PredictionFactor
from app.prediction.risk_model import FEATURE_NAMES, LogisticRiskModel


class PredictionExplanationService:
    """Explains a LogisticRegression prediction from encoded coefficient products."""

    def _conceptual_name(self, feature: str) -> str:
        if feature.endswith("_is_missing"):
            feature = feature[:-len("_is_missing")].removesuffix("_latest") + "_missingness"
            return feature
        return feature.removesuffix("_latest")

    def explain(self, model: LogisticRiskModel, features: dict) -> list[dict]:
        if not isinstance(model, LogisticRiskModel):
            return []
        encoder = model.pipeline.named_steps["one_hot"]
        classifier = model.pipeline.named_steps["classifier"]
        model_features = tuple(getattr(encoder, "feature_names_in_", FEATURE_NAMES))
        frame = pd.DataFrame(
            [{name: str(features.get(name, "__MISSING__")) for name in model_features}],
            columns=model_features,
        )
        encoded = encoder.transform(frame)
        coefficients = classifier.coef_[0]
        grouped: dict[str, dict] = defaultdict(lambda: {"contribution": 0.0, "values": []})
        offset = 0
        for feature, categories in zip(model_features, encoder.categories_):
            category_count = len(categories)
            active = encoded[0, offset:offset + category_count]
            active_indexes = active.nonzero()[1] if hasattr(active, "nonzero") else []
            for index in active_indexes:
                category = str(categories[index])
                contribution = float(coefficients[offset + index])
                conceptual = self._conceptual_name(feature)
                grouped[conceptual]["contribution"] += contribution
                grouped[conceptual]["values"].append(category)
            offset += category_count
        total = sum(abs(item["contribution"]) for item in grouped.values())
        if total == 0: return []
        result = []
        for feature, item in grouped.items():
            contribution = item["contribution"]
            if contribution == 0: continue
            result.append({
                "feature": feature,
                "value": ", ".join(dict.fromkeys(item["values"])),
                "direction": "INCREASE" if contribution > 0 else "DECREASE",
                "relative_contribution": round(abs(contribution) / total, 6),
            })
        return sorted(result, key=lambda item: (-item["relative_contribution"], item["feature"]))

    def persist(self, db: Session, prediction: Prediction, factors: list[dict]) -> None:
        prediction.factors.clear()
        prediction.factors.extend(PredictionFactor(**factor) for factor in factors)
