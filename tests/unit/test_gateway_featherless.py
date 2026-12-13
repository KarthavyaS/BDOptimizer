import importlib
import os
import tempfile

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))

import httpx

from packages.integrations.prune import gateway as gateway_mod
from packages.platform import config as cfg_mod


def test_featherless_client_imports_without_env(monkeypatch):
    monkeypatch.delenv("FEATHERLESS_API_KEY", raising=False)
    monkeypatch.delenv("FEATHERLESS_MODEL", raising=False)
    mod = importlib.import_module("packages.integrations.featherless.client")
    importlib.reload(mod)
    assert callable(mod.generate_response)


def test_gateway_featherless_model_override_and_no_db(monkeypatch):
    captured = {}

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"finish_reason": "stop", "message": {"content": '{"ok": true}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }

    class FakeClient:
        def __init__(self, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):
            captured["url"] = url
            captured["json"] = json
            captured["headers"] = headers
            return FakeResp()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    monkeypatch.setenv("FEATHERLESS_API_KEY", "test-key")
    monkeypatch.setenv("FEATHERLESS_MODEL", "custom/featherless-model")

    from packages.integrations.featherless.client import generate_response

    out = generate_response("sys", "usr", json_mode=True)
    assert out == '{"ok": true}'
    assert captured["url"].endswith("/chat/completions")
    assert captured["json"]["model"] == "custom/featherless-model"
    assert captured["json"]["response_format"] == {"type": "json_object"}


def test_gateway_falls_back_to_default_model_and_injectable_db(monkeypatch):
    captured = {}
    added_records = []

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"finish_reason": "stop", "message": {"content": "hello"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            }

    class FakeClient:
        def __init__(self, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):
            captured["model"] = json["model"]
            return FakeResp()

    class FakeSession:
        def add(self, obj):
            added_records.append(obj)

        def commit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(httpx, "Client", FakeClient)
    monkeypatch.setenv("FEATHERLESS_API_KEY", "test-key")
    monkeypatch.delenv("FEATHERLESS_MODEL", raising=False)
    monkeypatch.setattr(cfg_mod.settings, "featherless_model", "")
    monkeypatch.setattr(cfg_mod.settings, "default_model", "meta-llama/Meta-Llama-3.1-8B-Instruct")

    from packages.integrations.featherless.client import generate_response

    out = generate_response(
        "sys",
        "usr",
        org_id="org-1",
        persist_records=True,
        db_session_factory=FakeSession,
    )
    assert out == "hello"
    assert captured["model"] == "meta-llama/Meta-Llama-3.1-8B-Instruct"
    assert len(added_records) == 2


def test_gateway_mock_mode_preserved_when_no_keys(monkeypatch):
    monkeypatch.delenv("FEATHERLESS_API_KEY", raising=False)
    monkeypatch.delenv("PRUNE_API_KEY", raising=False)
    monkeypatch.setattr(cfg_mod.settings, "featherless_api_key", "")
    monkeypatch.setattr(cfg_mod.settings, "prune_api_key", "")

    res = gateway_mod.chat_completion(
        [{"role": "user", "content": "hi"}],
        persist_records=False,
    )
    assert res["mock"] is True
    assert res["provider"] == "prune"
