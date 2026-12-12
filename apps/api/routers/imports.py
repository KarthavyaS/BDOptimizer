import csv
import io

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ImportOut
from packages.platform.models import ImportRecord, User

router = APIRouter(prefix="/imports", tags=["imports"])


@router.post("", response_model=ImportOut)
async def upload_import(business_id: str = Form(None), file: UploadFile = File(...),
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    content = await file.read()
    row_count = 0
    try:
        text = content.decode("utf-8", errors="ignore")
        reader = csv.reader(io.StringIO(text))
        row_count = sum(1 for _ in reader)
        if row_count > 0:
            row_count -= 1
    except Exception:
        row_count = 0
    rec = ImportRecord(org_id=user.org_id, business_id=business_id, filename=file.filename or "upload",
                       status="completed", row_count=row_count, completed_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc))
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return ImportOut(id=rec.id, business_id=rec.business_id, filename=rec.filename, status=rec.status, row_count=rec.row_count)