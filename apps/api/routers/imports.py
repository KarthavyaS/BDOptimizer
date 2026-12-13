import csv
import io
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from openpyxl import load_workbook
from pymupdf import Matrix, open as open_pdf
from PIL import Image
import pytesseract
import xlrd
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ImportOut
from packages.ingestion.profiling import profile_csv_text
from packages.integrations.graphify.indexer import index_documents
from packages.integrations.graphify.models import DocumentInput, IndexRequest
from packages.platform.models import Business, ImportRecord, User

router = APIRouter(prefix="/imports", tags=["imports"])


def _csv_text(rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerows(rows)
    return output.getvalue()


def _parse_excel(content: bytes) -> tuple[str, int]:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = workbook.active
        if sheet is None:
            raise ValueError("the Excel workbook has no worksheets")
        rows = []
        row_count = 0
        for row in sheet.iter_rows(values_only=True):
            values = ["" if value is None else str(value) for value in row]
            if not any(values):
                continue
            rows.append(values)
            row_count += 1
        if not rows:
            raise ValueError("the Excel worksheet is empty")
        return _csv_text(rows), max(row_count - 1, 0)
    finally:
        workbook.close()


def _parse_pdf(content: bytes) -> tuple[str, int]:
    document = open_pdf(stream=content, filetype="pdf")
    try:
        text = "\n".join(page.get_text("text") for page in document)
        if not text.strip():
            pages = []
            for page in document:
                pixmap = page.get_pixmap(matrix=Matrix(2, 2))
                image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                pages.append(pytesseract.image_to_string(image))
            text = "\n".join(pages)
        if not text.strip():
            raise ValueError("the PDF contains no extractable text")
        return text, len(document)
    finally:
        document.close()


def _parse_upload(filename: str, content: bytes) -> tuple[str, str, int]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        text = content.decode("utf-8-sig", errors="strict")
        reader = csv.reader(io.StringIO(text))
        row_count = max(sum(1 for _ in reader) - 1, 0)
        return text, "csv", row_count
    if suffix in {".xlsx", ".xlsm"}:
        text, row_count = _parse_excel(content)
        return text, "excel", row_count
    if suffix == ".xls":
        workbook = xlrd.open_workbook(file_contents=content)
        sheet = workbook.sheet_by_index(0)
        rows = []
        for row_index in range(sheet.nrows):
            values = [str(sheet.cell_value(row_index, column_index)) for column_index in range(sheet.ncols)]
            if any(value.strip() for value in values):
                rows.append(values)
        if not rows:
            raise ValueError("the Excel worksheet is empty")
        return _csv_text(rows), "excel", max(len(rows) - 1, 0)
    if suffix == ".pdf":
        text, page_count = _parse_pdf(content)
        return text, "pdf", page_count
    raise ValueError("supported file types are CSV, XLSX/XLSM, and PDF")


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
    try:
        text, source_kind, row_count = _parse_upload(file.filename or "upload", content)
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"could not parse {file.filename}: {exc}") from exc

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

    profile = profile_csv_text(text) if source_kind in {"csv", "excel"} else {
        "row_count": 0,
        "column_count": 0,
        "quality_score": 100,
        "issues": [],
    }
    return ImportOut(
        id=rec.id,
        business_id=rec.business_id,
        filename=rec.filename,
        status=rec.status,
        row_count=rec.row_count,
        source_kind=source_kind,
        parsed_text=text,
        profile=profile,
        error=rec.error,
    )