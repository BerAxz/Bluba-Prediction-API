from pathlib import Path

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.prediction.backtesting import BacktestingService
from app.synthetic.service import clear_synthetic, generate_synthetic


def test_backtesting_uses_only_point_in_time_examples(tmp_path: Path):
    generate_synthetic(8, 15, 42)
    try:
        with SessionLocal() as db:
            service = BacktestingService()
            examples = service.build_examples(db, "SYNTHETIC")
            assert examples
            for example in examples:
                # The target is kept outside the feature dictionary. In
                # particular, future event dates are never passed to a model.
                assert "latent_risk_probability" not in example.features
                assert example.event_date > example.cutoff
                assert all(
                    record.fecha <= example.cutoff
                    for record in example.case.daily_followups
                    if record.fecha <= example.cutoff
                )
            report = service.run(db, "SYNTHETIC", seed=42, artifacts_dir=tmp_path)
        assert report["source"] == "SYNTHETIC"
        assert report["label"] == "validación funcional sobre escenarios simulados"
        assert set(report["metrics"]) == {
            "number_examples", "positives", "sensitivity", "specificity",
            "false_positive_rate", "precision", "roc_auc", "coverage",
            "average_confidence",
        }
        assert report["real_events"] == []
        assert report["metrics_by_case"]
        assert report["metrics_by_trajectory"]
        assert report["metrics_by_coverage"]
        assert (tmp_path / "backtesting_latest.json").exists()
    finally:
        clear_synthetic()


def test_backtesting_separates_real_and_synthetic_and_exposes_endpoints(tmp_path: Path, monkeypatch):
    generate_synthetic(6, 12, 7)
    try:
        with SessionLocal() as db:
            artifact_path = tmp_path / "artifacts"
            real = BacktestingService().run(db, "REAL", artifacts_dir=artifact_path)
            synthetic = BacktestingService().run(db, "SYNTHETIC", artifacts_dir=artifact_path)
        assert real["source"] == "REAL"
        assert real["label"] == "backtesting exploratorio"
        assert all(item["case_id"].startswith("PAC-") for item in real["real_events"])
        assert synthetic["source"] == "SYNTHETIC"
        assert synthetic["real_events"] == []

        monkeypatch.chdir(tmp_path)
        client = TestClient(app)
        response = client.get("/backtesting/latest")
        assert response.status_code == 200
        assert response.json()["source"] == "SYNTHETIC"
    finally:
        clear_synthetic()


def test_backtesting_run_endpoint_rejects_mixed_source():
    response = TestClient(app).post("/backtesting/run", json={"source": "COMBINED", "seed": 42})
    assert response.status_code == 422
