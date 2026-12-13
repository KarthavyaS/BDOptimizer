from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from packages.integrations.graphify.indexer import index_documents
from packages.integrations.graphify.mapper import map_to_canonical
from packages.integrations.graphify.models import IndexRequest, IndexResult, MapRequest, MapResult, RetrieveRequest, RetrieveResult
from packages.integrations.graphify.retriever import retrieve_entities
from packages.platform.models import User

router = APIRouter(prefix="/graphify", tags=["graphify"])


@router.post("/index", response_model=IndexResult)
def index(payload: IndexRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org_id = payload.org_id or user.org_id
    try:
        return index_documents(db, org_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/retrieve", response_model=RetrieveResult)
def retrieve(payload: RetrieveRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org_id = payload.org_id or user.org_id
    # enforce org from authenticated user for tenant isolation
    try:
        return retrieve_entities(db, user.org_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/map", response_model=MapResult)
def map_graph(payload: MapRequest, user: User = Depends(get_current_user)):
    return map_to_canonical(payload.extracted)