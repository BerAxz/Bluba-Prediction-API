from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.models import Case

def list_cases(db: Session):
    return db.scalars(select(Case).order_by(Case.id_caso)).all()
def get_case(db: Session, case_id: str):
    return db.scalar(select(Case).options(selectinload(Case.goals), selectinload(Case.sessions), selectinload(Case.daily_followups), selectinload(Case.dysregulation_events), selectinload(Case.adaptive_responses)).where(Case.id_caso == case_id))
