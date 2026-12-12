from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import GatewayRequest
from packages.integrations.prune.gateway import chat_completion
from packages.platform.models import User

router = APIRouter(prefix="/gateway", tags=["gateway"])


@router.post("/chat")
def chat(payload: GatewayRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org_id = payload.org_id or user.org_id
    return chat_completion(payload.messages, org_id=org_id, model=payload.model)