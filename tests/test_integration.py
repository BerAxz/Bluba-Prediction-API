import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.cli.__main__ import import_data
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import Case, DailyFollowup, DysregulationEvent, Goal, ProfessionalSession

DATA = "data"

def counts(db):
    return {m.__tablename__: db.scalar(select(func.count()).select_from(m)) for m in (Case, Goal, ProfessionalSession, DailyFollowup, DysregulationEvent)}

def test_database_connection():
    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1")).scalar_one() == 1

def test_import_counts_and_idempotency():
    first = import_data(__import__("pathlib").Path(DATA))
    with SessionLocal() as db: before = counts(db)
    import_data(__import__("pathlib").Path(DATA))
    with SessionLocal() as db: after = counts(db)
    assert first == {"cases": 4, "goals": 10, "sessions": 37, "daily": 102, "events": 7}
    assert before == after
    with SessionLocal() as db:
        assert set(db.scalars(select(DysregulationEvent.severity_level)).all()) == {1, 2, 3}

def test_foreign_keys():
    with SessionLocal() as db:
        db.add(Goal(id_objetivo="INVALID", id_caso="DOES-NOT-EXIST", profesion_responsable="x", area_intervencion="x", descripcion_objetivo="x", estado_objetivo="x"))
        with pytest.raises(IntegrityError): db.commit()
        db.rollback()

def test_endpoints_and_timeline_ordered():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    response = client.get("/cases")
    assert response.status_code == 200 and len(response.json()) == 4
    detail = client.get("/cases/PAC-001")
    assert detail.status_code == 200 and detail.json()["data_origin"] == "REAL"
    timeline = client.get("/cases/PAC-001/timeline")
    assert timeline.status_code == 200
    values = [item["timestamp"] for item in timeline.json()]
    assert values == sorted(values)
    assert {item["type"] for item in timeline.json()} == {"daily_followup", "professional_session", "dysregulation_event"}
