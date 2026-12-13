import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from apps.api.deps import get_db
from apps.api.schemas import LoginRequest, RegisterRequest, TokenResponse
from packages.platform.auth import create_access_token, hash_password, verify_password
from packages.platform.models import Organization, User

router = APIRouter(prefix="/auth", tags=["auth"])


def _slug(name: str) -> str:
    return name.lower().replace(" ", "-") + "-" + uuid.uuid4().hex[:6]


@router.post("/register", response_model=TokenResponse)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=400, detail="email already registered")
    org = Organization(name=payload.org_name, slug=_slug(payload.org_name))
    db.add(org)
    db.commit()
    db.refresh(org)
    user = User(org_id=org.id, email=payload.email, hashed_password=hash_password(payload.password), role="admin")
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, org.id, user.role)
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="invalid credentials")
    token = create_access_token(user.id, user.org_id, user.role)
    return TokenResponse(access_token=token)