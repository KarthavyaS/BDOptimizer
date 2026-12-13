import time

from packages.integrations.graphify.indexer import index_documents
from packages.integrations.graphify.models import DocumentInput, IndexRequest
from packages.platform.config import settings
from packages.platform.db import SessionLocal
from packages.platform.jobs import execute_optimization
from packages.platform.models import ImportRecord, OptimizationRun


def _index_pending_imports(db):
    pending = db.query(ImportRecord).filter(
        ImportRecord.graph_indexed == False,  # noqa: E712
        ImportRecord.content.isnot(None),
        ImportRecord.business_id.isnot(None),
    ).all()
    for rec in pending:
        try:
            org_id = rec.org_id
            doc = DocumentInput(name=rec.filename, content=rec.content or "", type="csv")
            req = IndexRequest(business_id=rec.business_id, org_id=org_id, documents=[doc])
            index_documents(db, org_id, req)
            rec.graph_indexed = True
            db.commit()
        except Exception as exc:  # noqa: BLE001
            print("graphify index error", rec.id, exc)
            rec.error = str(exc)
            db.commit()


def main():
    print("worker started")
    while True:
        db = SessionLocal()
        try:
            queued = db.query(OptimizationRun).filter(OptimizationRun.status == "queued").all()
            ids = [r.id for r in queued]
            _index_pending_imports(db)
        finally:
            db.close()
        for rid in ids:
            try:
                execute_optimization(rid)
            except Exception as exc:  # noqa: BLE001
                print("job error", rid, exc)
        time.sleep(2)


if __name__ == "__main__":
    main()