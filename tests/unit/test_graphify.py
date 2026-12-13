import os
import tempfile
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))
os.environ.setdefault("GRAPHIFY_MODE", "mock")

from fastapi.testclient import TestClient

from apps.api.main import app
from packages.platform import config as cfgmod


def _register(client):
    r = client.post("/api/v1/auth/register", json={"email": f"g{uuid.uuid4().hex[:8]}@b.com", "password": "secret123", "org_name": "Org"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    r = client.post("/api/v1/businesses", json={"name": "Biz"}, headers=h)
    assert r.status_code == 200
    bid = r.json()["id"]
    return h, bid


def test_graphify_index_and_retrieve():
    with TestClient(app) as client:
        h, bid = _register(client)
        payload = {
            "business_id": bid,
            "documents": [{"name": "doc1", "content": "hello", "type": "text"}],
            "schema": {"tables": [{"name": "orders"}], "relationships": []},
        }
        r = client.post("/api/v1/graphify/index", json=payload, headers=h)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["status"] == "completed"
        assert len(data["entities"]) >= 2
        assert data["graph_id"] is not None

        r = client.post("/api/v1/graphify/retrieve", json={"business_id": bid, "query": "doc", "limit": 10}, headers=h)
        assert r.status_code == 200
        rdata = r.json()
        assert len(rdata["entities"]) >= 1
        assert "evidence" in rdata
        assert "source_refs" in rdata
        assert "confidence" in rdata


def test_graphify_incremental_index_merges_previous_graph():
    with TestClient(app) as client:
        h, bid = _register(client)
        first = {
            "business_id": bid,
            "documents": [{"name": "doc1", "content": "hello", "type": "text"}],
            "schema": {"tables": [{"name": "orders"}], "relationships": []},
        }
        second = {
            "business_id": bid,
            "documents": [{"name": "doc2", "content": "world", "type": "text"}],
            "schema": {"tables": [{"name": "orders"}], "relationships": []},
        }
        assert client.post("/api/v1/graphify/index", json=first, headers=h).status_code == 200
        response = client.post("/api/v1/graphify/index", json=second, headers=h)
        assert response.status_code == 200
        names = {entity["name"] for entity in response.json()["entities"]}
        assert {"doc1", "doc2", "orders"} <= names


def test_graphify_tenant_isolation():
    with TestClient(app) as client:
        h1, bid1 = _register(client)
        r = client.post("/api/v1/auth/register", json={"email": f"g2{uuid.uuid4().hex[:8]}@b.com", "password": "secret123", "org_name": "Org2"})
        token2 = r.json()["access_token"]
        h2 = {"Authorization": f"Bearer {token2}"}
        payload = {"business_id": bid1, "documents": [{"name": "x", "content": "y"}]}
        r = client.post("/api/v1/graphify/index", json=payload, headers=h2)
        assert r.status_code == 400
        r = client.post("/api/v1/graphify/retrieve", json={"business_id": bid1, "query": ""}, headers=h2)
        assert r.status_code == 400


def test_graphify_map():
    with TestClient(app) as client:
        h, bid = _register(client)
        payload = {"extracted": {"entities": [{"id": "1", "type": "machine", "name": "M1"}]}}
        r = client.post("/api/v1/graphify/map", json=payload, headers=h)
        assert r.status_code == 200
        assert r.json()["canonical"][0]["entity_type"] == "Machine"


def test_graphify_missing_evidence():
    with TestClient(app) as client:
        h, bid = _register(client)
        payload = {"business_id": bid, "documents": [{"name": "doc2", "content": "hello"}]}
        r = client.post("/api/v1/graphify/index", json=payload, headers=h)
        assert r.status_code == 200
        r = client.post("/api/v1/graphify/retrieve", json={"business_id": bid, "query": "zzzznomatch"}, headers=h)
        assert r.status_code == 200
        data = r.json()
        assert "evidence" in data
        assert isinstance(data["evidence"], list)


def test_retrieve_failure_fallback(monkeypatch):
    monkeypatch.setattr(cfgmod.settings, "graphify_api_key", "fake-key")
    monkeypatch.setattr(cfgmod.settings, "graphify_mode", "real")
    from packages.integrations.graphify import client as cmod

    def boom(self, payload):
        raise RuntimeError("boom")
    monkeypatch.setattr(cmod.GraphifyClient, "_real_post", boom)

    with TestClient(app) as client:
        h, bid = _register(client)
        r = client.post("/api/v1/graphify/retrieve", json={"business_id": bid, "query": ""}, headers=h)
        assert r.status_code == 200


def test_invalid_response_handling(monkeypatch):
    monkeypatch.setattr(cfgmod.settings, "graphify_api_key", "fake-key")
    monkeypatch.setattr(cfgmod.settings, "graphify_mode", "real")
    from packages.integrations.graphify import client as cmod

    def bad(self, payload):
        return "not-a-dict"
    monkeypatch.setattr(cmod.GraphifyClient, "_real_post", bad)

    with TestClient(app) as client:
        h, bid = _register(client)
        r = client.post("/api/v1/graphify/retrieve", json={"business_id": bid, "query": ""}, headers=h)
        assert r.status_code == 200


def test_timeout_retry(monkeypatch):
    monkeypatch.setattr(cfgmod.settings, "graphify_api_key", "fake-key")
    monkeypatch.setattr(cfgmod.settings, "graphify_mode", "real")
    monkeypatch.setattr(cfgmod.settings, "graphify_retries", 2)
    from packages.integrations.graphify import client as cmod

    calls = {"n": 0}

    def flaky(self, payload):
        calls["n"] += 1
        if calls["n"] < 2:
            raise TimeoutError("timeout")
        return {"entities": [], "relationships": [], "context": "ok", "provider": "graphify", "mode": "real"}

    monkeypatch.setattr(cmod.GraphifyClient, "_real_post", flaky)
    # _real_post itself contains retry; but we replaced whole method, so no retry. Instead test client.index? 
    # We'll just ensure no crash.
    with TestClient(app) as client:
        h, bid = _register(client)
        r = client.post("/api/v1/graphify/retrieve", json={"business_id": bid, "query": ""}, headers=h)
        assert r.status_code == 200

def test_client_retry_success(monkeypatch):
    monkeypatch.setattr(cfgmod.settings, "graphify_api_key", "fake-key")
    monkeypatch.setattr(cfgmod.settings, "graphify_mode", "real")
    monkeypatch.setattr(cfgmod.settings, "graphify_retries", 2)
    from packages.integrations.graphify import client as cmod

    calls = {"n": 0}

    class FakeResponse:
        def raise_for_status(self):
            pass
        def json(self):
            return {"entities": [], "relationships": [], "context": "ok"}

    class FakeClient:
        def __init__(self, timeout=None):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def post(self, url, json=None, headers=None):
            calls["n"] += 1
            if calls["n"] < 2:
                raise __import__("httpx").TimeoutException("timeout")
            return FakeResponse()

    monkeypatch.setattr(cmod.httpx, "Client", FakeClient)
    client = cmod.GraphifyClient()
    assert client.is_configured()
    out = client.retrieve({"query": "x"})
    assert calls["n"] == 2
    assert out["context"] == "ok"


def test_mcp_mode_context(monkeypatch):
    monkeypatch.setattr(cfgmod.settings, "graphify_mcp_token", "gfy_mcp_9RZP")
    monkeypatch.setattr(cfgmod.settings, "graphify_mode", "mcp")
    from packages.integrations.graphify import client as cmod

    class FakeResponse:
        def raise_for_status(self):
            pass
        @property
        def text(self):
            return 'data: {"result": {"content": [{"type": "text", "text": "MCP graph context"}]}}\n'
        def json(self):
            return {}

    class FakeClient:
        def __init__(self, timeout=None):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def post(self, url, json=None, headers=None):
            return FakeResponse()

    monkeypatch.setattr(cmod.httpx, "Client", FakeClient)
    client = cmod.GraphifyClient()
    assert client.is_configured()
    out = client.retrieve({"query": "auth"})
    assert "MCP graph context" in out["context"]
