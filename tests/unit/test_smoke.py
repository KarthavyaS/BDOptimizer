import os
import tempfile
import time

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))

from fastapi.testclient import TestClient

from apps.api.main import app


def test_health():
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_register_and_business():
    with TestClient(app) as client:
        r = client.post("/api/v1/auth/register", json={"email": "a@b.com", "password": "secret123", "org_name": "Org"})
        assert r.status_code == 200
        token = r.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        r = client.post("/api/v1/businesses", json={"name": "Biz"}, headers=h)
        assert r.status_code == 200
        bid = r.json()["id"]
        r = client.post("/api/v1/optimization/runs", json={"business_id": bid, "input": {"x": 1}}, headers=h)
        assert r.status_code == 200
        rid = r.json()["id"]
        time.sleep(0.5)
        r = client.get(f"/api/v1/optimization/runs/{rid}", headers=h)
        assert r.status_code == 200
        assert r.json()["status"] in ("completed", "queued", "running", "failed")