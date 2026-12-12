import time
from typing import Optional

import httpx

from packages.integrations.prune.config import provider_config
from packages.platform.config import settings
from packages.platform.db import SessionLocal
from packages.platform.models import UsageRecord, AuditLog


def _record_usage(org_id, provider, model, tokens_in, tokens_out, cost=0.0):
    db = SessionLocal()
    try:
        db.add(UsageRecord(org_id=org_id or "system", provider=provider, model=model,
                           tokens_in=tokens_in, tokens_out=tokens_out, cost=cost))
        db.commit()
    finally:
        db.close()


def _audit(org_id, action, details):
    db = SessionLocal()
    try:
        db.add(AuditLog(org_id=org_id, action=action, resource_type="model_gateway", details=details))
        db.commit()
    finally:
        db.close()


def chat_completion(messages, org_id: Optional[str] = None, model: Optional[str] = None,
                    temperature: float = 0.7, max_tokens: int = 512) -> dict:
    cfg = provider_config()
    primary = cfg["primary"]
    fallback = cfg["fallback"]
    chosen_model = model or cfg["default_model"]

    providers = [(primary, chosen_model)]
    if primary.get("api_key"):
        pass
    # always attempt fallback if primary unavailable
    providers.append((fallback, cfg["fallback_model"]))

    last_error = None
    for provider, mdl in providers:
        if not provider.get("api_key"):
            # mock response for dev/test
            content = "Mock response from " + provider["name"]
            _record_usage(org_id, provider["name"], mdl, 0, len(content.split()))
            _audit(org_id, "gateway.mock", {"provider": provider["name"], "model": mdl})
            return {"provider": provider["name"], "model": mdl, "content": content, "mock": True}

        url = provider["base_url"].rstrip("/") + "/chat/completions"
        payload = {
            "model": mdl,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {"Authorization": f"Bearer {provider['api_key']}", "Content-Type": "application/json"}
        try:
            with httpx.Client(timeout=cfg["timeout"]) as client:
                resp = client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            choice = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            _record_usage(org_id, provider["name"], mdl,
                          usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
            _audit(org_id, "gateway.success", {"provider": provider["name"], "model": mdl})
            return {"provider": provider["name"], "model": mdl, "content": choice, "raw": data}
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            _audit(org_id, "gateway.failure", {"provider": provider["name"], "model": mdl, "error": last_error})
            time.sleep(0.1)
            continue

    raise RuntimeError(f"all providers failed: {last_error}")