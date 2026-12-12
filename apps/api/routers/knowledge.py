from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import KnowledgeGraphOut
from packages.platform.models import KnowledgeGraph, User

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.get("/graph", response_model=KnowledgeGraphOut)
def get_graph(business_id: str = Query(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from packages.platform.models import Business
    biz = db.query(Business).filter(Business.id == business_id, Business.org_id == user.org_id).first()
    if not biz:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="business not found")
    kg = (db.query(KnowledgeGraph)
          .filter(KnowledgeGraph.org_id == user.org_id, KnowledgeGraph.business_id == business_id)
          .order_by(KnowledgeGraph.version.desc()).first())
    if not kg:
        return KnowledgeGraphOut(business_id=business_id, version=0, graph={})
    return KnowledgeGraphOut(id=kg.id, business_id=kg.business_id, version=kg.version, graph=kg.graph or {})