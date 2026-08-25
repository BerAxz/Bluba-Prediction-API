from datetime import date

from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models import Case, DailyFollowup, DataOrigin, DysregulationEvent, ProfessionalSession
from app.synthetic.generator import SyntheticDataGenerator
from app.synthetic.service import clear_synthetic, generate_synthetic


def test_generator_is_reproducible():
    first = SyntheticDataGenerator(42).generate(2, 10)
    second = SyntheticDataGenerator(42).generate(2, 10)
    def snapshot(items):
        return [(x.case.id_caso, x.case.perfil_sensorial_predominante, x.trajectory, x.coverage_profile, [(d.fecha, d.nivel_regulacion_general_dia, d.latent_risk_probability) for d in x.daily], [(e.fecha_hora, e.tipo_evento, e.intensidad) for e in x.events]) for x in items]
    assert snapshot(first) == snapshot(second)


def test_generator_relationships_and_latent_risk():
    item = SyntheticDataGenerator(7).generate(1, 20)[0]
    assert item.case.id_caso == "SYN-00001"
    assert item.case.data_origin == DataOrigin.SYNTHETIC
    assert len(item.daily) == 20
    assert all(x.id_caso == item.case.id_caso for x in item.daily + item.sessions + item.events)
    assert all(0.0 <= x.latent_risk_probability <= 1.0 for x in item.daily)
    assert not hasattr(item.daily[0], "risk_probability")


def test_database_generation_and_clear_never_removes_real():
    with SessionLocal() as db:
        real_before = db.scalar(select(func.count()).select_from(Case).where(Case.data_origin == DataOrigin.REAL))
    result = generate_synthetic(2, 5, 42)
    assert result["cases"] == 2 and result["days"] == 10
    with SessionLocal() as db:
        synthetic = db.scalar(select(func.count()).select_from(Case).where(Case.data_origin == DataOrigin.SYNTHETIC))
        latent = db.scalar(select(func.count()).select_from(DailyFollowup).where(DailyFollowup.id_caso.like("SYN-%"), DailyFollowup.latent_risk_probability.is_not(None)))
        assert synthetic == 2 and latent == 10
        assert db.scalar(select(func.count()).select_from(ProfessionalSession).where(ProfessionalSession.id_caso.like("SYN-%"))) >= 0
    assert clear_synthetic() == 2
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Case).where(Case.data_origin == DataOrigin.REAL)) == real_before
        assert db.scalar(select(func.count()).select_from(Case).where(Case.data_origin == DataOrigin.SYNTHETIC)) == 0
