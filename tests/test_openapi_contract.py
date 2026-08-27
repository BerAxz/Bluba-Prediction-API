from pathlib import Path

import yaml

from app.main import app


def test_checked_in_openapi_matches_runtime_surface_and_contract_version():
    manual = yaml.safe_load((Path(__file__).parents[1] / "openapi.yaml").read_text(encoding="utf-8"))
    runtime = app.openapi()

    assert manual["info"]["version"] == runtime["info"]["version"] == "0.3.0"
    assert set(manual["paths"]) == set(runtime["paths"])
    for path in runtime["paths"]:
        assert {
            method for method in manual["paths"][path] if method in {"get", "post", "patch", "put", "delete"}
        } == {
            method for method in runtime["paths"][path] if method in {"get", "post", "patch", "put", "delete"}
        }

    assert "prediction_id" in manual["components"]["schemas"]["Prediction"]["required"]
    assert "options" in manual["components"]["schemas"]["AdaptiveQuestion"]["properties"]
    assert set(manual["components"]["schemas"]["Health"]["properties"]) == {
        "status",
        "database",
        "model",
        "contract_version",
        "timezone",
    }
