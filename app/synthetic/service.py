from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.models import Case, DataOrigin
from app.synthetic.generator import SyntheticDataGenerator


def generate_synthetic(cases: int, days: int, seed: int) -> dict:
    generated = SyntheticDataGenerator(seed).generate(cases, days)
    with SessionLocal.begin() as db:
        existing = db.scalars(select(Case.id_caso).where(Case.id_caso.in_([item.case.id_caso for item in generated]))).all()
        if existing:
            raise ValueError(f"Ya existen IDs sintéticos: {', '.join(existing[:5])}. Ejecuta clear-synthetic primero.")
        for item in generated:
            db.add(item.case)
            db.add_all(item.daily)
            db.add_all(item.sessions)
            db.add_all(item.events)
    return {"cases": len(generated), "days": sum(len(x.daily) for x in generated), "sessions": sum(len(x.sessions) for x in generated), "events": sum(len(x.events) for x in generated), "seed": seed}


def clear_synthetic() -> int:
    with SessionLocal.begin() as db:
        ids = db.scalars(select(Case.id_caso).where(Case.data_origin == DataOrigin.SYNTHETIC)).all()
        if ids:
            db.execute(delete(Case).where(Case.id_caso.in_(ids)))
        return len(ids)
