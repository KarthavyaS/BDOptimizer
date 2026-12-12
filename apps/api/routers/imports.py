import csv
import io
import threading

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ImportOut
from packages.integrations.graphify.indexer import index_documents
from packages.integrations.graphify.models import DocumentInput, IndexRequest
from packages.platform.models import Business, ImportRecord, User

router = APIRouter(prefix="/imports", tags=["imports"])


def _run_index(org_id, business_id, filename, content):
    from packages.platform.db import SessionLocal

    db = SessionLocal()
    try:
        doc = DocumentInput(name=filename, content=content, type="csv")
        req = IndexRequest(business_id=business_id, org_id=org_id, documents=[doc])
        index_documents(db, org_id, req)
    except Exception as exc:  # noqa: BLE001
        print("graphify index error", exc)
    finally:
        db.close()


@router.post("", response_model=ImportOut)
async def upload_import(business_id: str = Form(None), file: UploadFile = File(...),
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    content = await file.read()
    text = content.decode("utf-8", errors="ignore")
    row_count = 0
    try:
        reader = csv.reader(io.StringIO(text))
        row_count = sum(1 for _ in reader)
        if row_count > 0:
            row_count -= 1
    except Exception:
        row_count = 0

    # Tenant check before storing
    if business_id:
        biz = db.query(Business).filter(Business.id == business_id, Business.org_id == user.org_id).first()
        if not biz:
            from fastapi import HTTPException
            raise HTTPException(status_code=400, detail="business not found")

    rec = ImportRecord(org_id=user.org_id, business_id=business_id, filename=file.filename or "upload",
                       status="processing", row_count=row_count)
    try:
        rec.content = text
    except Exception:
        pass
    db.add(rec)
    db.commit()
    db.refresh(rec)

    if business_id:
        threading.Thread(target=_run_index, args=(user.org_id, business_id, file.filename or "upload", text), daemon=True).start()
        # mark completed after queuing (best-effort)
        rec.status = "completed"
        rec.completed_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        db.commit()
        db.refresh(rec)

    return ImportOut(id=rec.id, business_id=rec.business_id, filename=rec.filename, status=rec.status, row_count=rec.row_count, error=rec.error)