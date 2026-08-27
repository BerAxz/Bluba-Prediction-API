from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path
from statistics import fmean

from sklearn.metrics import roc_auc_score
from sqlalchemy.orm import Session

from app.prediction.confidence import ConfidenceService
from app.prediction.risk_model import LogisticRiskModel
from app.services.feature_builder import FeatureBuilder
from app.models import Case, DataOrigin
from app.prediction.training import _cases
from app.services.timezone import local_date


LABELS = {
    DataOrigin.REAL.value: "backtesting exploratorio",
    DataOrigin.SYNTHETIC.value: "validación funcional sobre escenarios simulados",
}


@dataclass(frozen=True)
class BacktestExample:
    case: Case
    cutoff: date
    features: dict
    target: int
    event_date: date


class BacktestingService:
    """Walk-forward evaluation with a point-in-time feature contract.

    Each prediction is trained only with examples whose cutoff is strictly
    earlier than the prediction cutoff. This is deliberately conservative:
    neither the target day nor any later day can influence the model.
    """

    def __init__(self, builder: FeatureBuilder | None = None, confidence: ConfidenceService | None = None):
        self.builder = builder or FeatureBuilder()
        self.confidence = confidence or ConfidenceService()

    def build_examples(self, db: Session, source: str) -> list[BacktestExample]:
        if source not in LABELS:
            raise ValueError("source debe ser REAL o SYNTHETIC")
        examples: list[BacktestExample] = []
        for case in _cases(db, source):
            observed_days = {record.fecha for record in case.daily_followups}
            event_days = {local_date(event.fecha_hora) for event in case.dysregulation_events}
            for cutoff in sorted(observed_days):
                event_date = cutoff + timedelta(days=1)
                if event_date not in observed_days:
                    continue
                examples.append(BacktestExample(
                    case=case,
                    cutoff=cutoff,
                    features=self.builder.build(case, cutoff)["features"],
                    target=int(event_date in event_days),
                    event_date=event_date,
                ))
        return sorted(examples, key=lambda item: (item.cutoff, item.case.id_caso))

    @staticmethod
    def _metrics(targets: list[int], probabilities: list[float], confidence: list[float], total: int) -> dict:
        decisions = [int(probability >= 0.5) for probability in probabilities]
        tp = sum(pred == 1 and target == 1 for pred, target in zip(decisions, targets))
        tn = sum(pred == 0 and target == 0 for pred, target in zip(decisions, targets))
        fp = sum(pred == 1 and target == 0 for pred, target in zip(decisions, targets))
        fn = sum(pred == 0 and target == 1 for pred, target in zip(decisions, targets))

        def ratio(numerator: int, denominator: int):
            return round(numerator / denominator, 6) if denominator else None

        auc = None
        if len(set(targets)) == 2:
            auc = round(float(roc_auc_score(targets, probabilities)), 6)
        return {
            "number_examples": len(targets),
            "positives": sum(targets),
            "sensitivity": ratio(tp, tp + fn),
            "specificity": ratio(tn, tn + fp),
            "false_positive_rate": ratio(fp, fp + tn),
            "precision": ratio(tp, tp + fp),
            "roc_auc": auc,
            "coverage": round(len(targets) / total, 6) if total else 0.0,
            "average_confidence": round(fmean(confidence), 6) if confidence else None,
        }

    def run(self, db: Session, source: str, seed: int = 42, artifacts_dir: Path = Path("artifacts")) -> dict:
        examples = self.build_examples(db, source)
        if not examples:
            raise ValueError(f"No hay ejemplos elegibles para backtesting source={source}")

        evaluated: list[tuple[BacktestExample, float, float, float]] = []
        models_by_cutoff: dict[date, LogisticRiskModel] = {}
        for example in examples:
            # Strictly earlier cutoffs prevent using D+1 labels from the current
            # day or any information from a later temporal slice.
            if example.cutoff not in models_by_cutoff:
                past = [item for item in examples if item.cutoff < example.cutoff]
                if not past or len({item.target for item in past}) < 2:
                    models_by_cutoff[example.cutoff] = None
                else:
                    model = LogisticRiskModel()
                    model.pipeline.named_steps["classifier"].set_params(random_state=seed)
                    model.fit([item.features for item in past], [item.target for item in past])
                    models_by_cutoff[example.cutoff] = model
            model = models_by_cutoff[example.cutoff]
            if model is None:
                continue
            probability = model.predict_probability(example.features)
            confidence_result = self.confidence.calculate(model, example.case, example.cutoff, example.features, probability)
            evaluated.append((example, probability, confidence_result.confidence, confidence_result.data_coverage))

        targets = [item.target for item, _, _, _ in evaluated]
        probabilities = [probability for _, probability, _, _ in evaluated]
        confidences = [confidence for _, _, confidence, _ in evaluated]

        def segment_metrics(key_function):
            totals: dict[str, int] = {}
            for example in examples:
                key = str(key_function(example))
                totals[key] = totals.get(key, 0) + 1
            groups: dict[str, list[tuple[BacktestExample, float, float, float]]] = {}
            for record in evaluated:
                groups.setdefault(str(key_function(record[0])), []).append(record)
            return {
                key: self._metrics(
                    [item.target for item, _, _, _ in records],
                    [probability for _, probability, _, _ in records],
                    [confidence for _, _, confidence, _ in records],
                    totals[key],
                )
                for key, records in sorted(groups.items())
            }

        def coverage_group(example: BacktestExample):
            configured = getattr(example.case, "synthetic_coverage_profile", None)
            if configured:
                return configured
            conceptual_features = {
                feature
                for names in ConfidenceService.GROUP_FEATURES.values()
                for feature in names
            }
            available = sum(
                example.features.get(feature) not in (None, "__MISSING__")
                and example.features.get(f"{feature}_is_missing") is not True
                for feature in conceptual_features
            )
            coverage = available / len(conceptual_features)
            if coverage >= 0.9:
                return "COMPLETE"
            if coverage >= 0.7:
                return "MEDIUM"
            if coverage >= 0.4:
                return "SPARSE"
            return "VERY_SPARSE"
        report = {
            "source": source,
            "label": LABELS[source],
            "metrics": self._metrics(targets, probabilities, confidences, len(examples)),
            "metrics_by_case": segment_metrics(lambda example: example.case.id_caso),
            "metrics_by_trajectory": segment_metrics(
                lambda example: getattr(example.case, "synthetic_trajectory", None) or "UNKNOWN"
            ),
            "metrics_by_coverage": segment_metrics(coverage_group),
            "real_events": [
                {
                    "case_id": item.case.id_caso,
                    "prediction_date": item.cutoff.isoformat(),
                    "event_date": item.event_date.isoformat(),
                    "risk_probability": round(probability, 6),
                    "confidence": round(confidence, 6),
                    "wallet": round(100 * (1 - probability)),
                }
                for item, probability, confidence, _ in evaluated
                if source == DataOrigin.REAL.value and item.target == 1
            ],
        }
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        (artifacts_dir / "backtesting_latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    @staticmethod
    def latest(artifacts_dir: Path = Path("artifacts")) -> dict:
        path = artifacts_dir / "backtesting_latest.json"
        if not path.is_file():
            raise FileNotFoundError("Todavía no existe un resultado de backtesting")
        return json.loads(path.read_text(encoding="utf-8"))
