from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.repositories.cases import get_case, list_cases
from app.schemas.case import CaseOut, FeaturesOut, TimelineItem
from app.services.feature_builder import FeatureBuilder
from app.services.timeline import case_timeline

router = APIRouter()
@router.get("/health")
def health(): return {"status": "ok"}
@router.get("/cases", response_model=list[CaseOut])
def cases(db: Session = Depends(get_db)): return list_cases(db)
@router.get("/cases/{case_id}", response_model=CaseOut)
def case_detail(case_id: str, db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    return result
@router.get("/cases/{case_id}/timeline", response_model=list[TimelineItem])
def timeline(case_id: str, db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    return case_timeline(result)

@router.get("/cases/{case_id}/features", response_model=FeaturesOut)
def features(case_id: str, cutoff: date = Query(..., description="Fecha de corte inclusiva (YYYY-MM-DD)"), db: Session = Depends(get_db)):
    result = get_case(db, case_id)
    if result is None: raise HTTPException(status_code=404, detail="Case not found")
    return FeatureBuilder().build(result, cutoff)
