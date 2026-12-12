from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import BusinessCreate, BusinessOut
from packages.platform.models import Business, User

router = APIRouter(prefix="/businesses", tags=["businesses"])


@router.post("", response_model=BusinessOut)
def create_business(payload: BusinessCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    b = Business(org_id=user.org_id, name=payload.name, config=payload.config)
    db.add(b)
    db.commit()
    db.refresh(b)
    return BusinessOut(id=b.id, org_id=b.org_id, name=b.name, config=b.config or {})


@router.get("", response_model=list[BusinessOut])
def list_businesses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Business).filter(Business.org_id == user.org_id).all()
    return [BusinessOut(id=b.id, org_id=b.org_id, name=b.name, config=b.config or {}) for b in rows]


@router.get("/{business_id}", response_model=BusinessOut)
def get_business(business_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    b = db.query(Business).filter(Business.org_id == user.org_id, Business.id == business_id).first()
    if not b:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="not found")
    return BusinessOut(id=b.id, org_id=b.org_id, name=b.name, config=b.config or {})