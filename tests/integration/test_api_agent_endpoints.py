import json
import os
import tempfile
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))
os.environ.setdefault("GRAPHIFY_MODE", "mock")

from fastapi.testclient import TestClient

from apps.api.main import app
from packages.agents.analyst import agent as analyst_agent
from packages.agents.extraction import agent as extraction_agent
from packages.platform import config as cfg_mod


def _register_and_create_business(client: TestClient):
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"apiagent_{uuid.uuid4().hex[:8]}@b.com",
            "password": "secret123",
            "org_name": "AgentOrg",
        },
    )
    assert r.status_code == 200, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = client.post("/api/v1/businesses", json={"name": "AgentBiz"}, headers=headers)
    assert r.status_code == 200, r.text
    return headers, r.json()["id"]


def test_requests_analyze_uses_analyst_when_configured_and_preserves_contract(monkeypatch):
    monkeypatch.setenv("FEATHERLESS_API_KEY", "test-key")
    monkeypatch.setattr(
        analyst_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
            {
                "business_domain": "manufacturing",
                "problem_type": "scheduling",
                "decision_type": "production_scheduling",
                "summary": "Schedule shop floor orders to minimize makespan.",
                "objective": "makespan",
                "required_data": ["machines", "jobs", "operations", "choices"],
                "missing_information": [],
                "clarification_questions": [],
                "is_ambiguous": False,
            }
        ),
    )

    with TestClient(app) as client:
        headers, bid = _register_and_create_business(client)
        r = client.post(
            "/api/v1/requests/analyze",
            json={"business_id": bid, "request": "Minimize makespan on Press 1 and Press 2."},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert "id" in data
        res = data["result"]
        for key in ("intent", "entities", "graph_context", "summary", "suggested_actions"):
            assert key in res
        assert res["problem_type"] == "scheduling"
        assert res["analysis"]["business_domain"] == "manufacturing"


def test_requests_analyze_falls_back_gracefully_without_llm_key(monkeypatch):
    monkeypatch.delenv("FEATHERLESS_API_KEY", raising=False)
    monkeypatch.delenv("PRUNE_API_KEY", raising=False)
    monkeypatch.setattr(cfg_mod.settings, "featherless_api_key", "")
    monkeypatch.setattr(cfg_mod.settings, "prune_api_key", "")

    with TestClient(app) as client:
        headers, bid = _register_and_create_business(client)
        r = client.post(
            "/api/v1/requests/analyze",
            json={"business_id": bid, "request": "Schedule jobs cleanly"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        res = r.json()["result"]
        assert res["intent"] == "optimize"
        assert "summary" in res


def test_extract_endpoint_enriches_rules_while_preserving_extract_out_contract(monkeypatch):
    monkeypatch.setenv("FEATHERLESS_API_KEY", "test-key")
    monkeypatch.setattr(
        extraction_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
            {
                "problem_type": "scheduling",
                "rules": [
                    {
                        "problem_type": "scheduling",
                        "constraint_type": "contractual_deadline",
                        "severity": "hard",
                        "parameters": {"job_id": "J-01", "deadline": 60},
                        "source_text": "Job J-01 must finish by minute 60.",
                        "status": "proposed",
                        "clarification": None,
                    }
                ],
                "clarification_questions": [],
                "unsupported_rules": [],
            }
        ),
    )

    with TestClient(app) as client:
        headers, bid = _register_and_create_business(client)
        r = client.post(
            "/api/v1/extract",
            json={
                "raw_text": "Job J-01 must finish by minute 60.",
                "source_kind": "text",
                "today": "2026-12-13",
                "business_id": bid,
            },
            headers=headers,
        )
        assert r.status_code == 200, r.text
        data = r.json()
        for key in (
            "source_kind",
            "raw_preview",
            "extracted_at",
            "jobs",
            "machines",
            "disruptions",
            "rules",
            "metrics",
            "source_metadata",
        ):
            assert key in data
        assert data["source_metadata"]["business_id"] == bid
        assert len(data["rules"]) == 1
        assert data["rules"][0]["constraint_type"] == "contractual_deadline"
