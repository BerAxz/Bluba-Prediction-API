from app.main import app
from app.services.timeline import case_timeline

def test_app_routes_exist():
    contract = app.openapi()
    paths = set(contract["paths"])
    assert {"/health", "/cases", "/cases/{case_id}", "/cases/{case_id}/timeline"} <= paths
    assert contract["info"]["version"] == "0.2.0"
    severity = contract["components"]["schemas"]["DysregulationEventApiOut"]["properties"]["severity_level"]
    integer_schema = next(item for item in severity["anyOf"] if item.get("type") == "integer")
    assert integer_schema["minimum"] == 0
    assert integer_schema["maximum"] == 4

def test_timeline_sorting():
    class X:
        daily_followups = []; sessions = []; dysregulation_events = []
    assert case_timeline(X()) == []
