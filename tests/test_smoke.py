from app.main import app
from app.services.timeline import case_timeline

def test_app_routes_exist():
    paths = set(app.openapi()["paths"])
    assert {"/health", "/cases", "/cases/{case_id}", "/cases/{case_id}/timeline"} <= paths

def test_timeline_sorting():
    class X:
        daily_followups = []; sessions = []; dysregulation_events = []
    assert case_timeline(X()) == []
