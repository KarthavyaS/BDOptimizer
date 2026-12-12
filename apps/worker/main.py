import time

from packages.platform.config import settings
from packages.platform.db import SessionLocal
from packages.platform.jobs import execute_optimization
from packages.platform.models import OptimizationRun


def main():
    print("worker started")
    while True:
        db = SessionLocal()
        try:
            queued = db.query(OptimizationRun).filter(OptimizationRun.status == "queued").all()
            ids = [r.id for r in queued]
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