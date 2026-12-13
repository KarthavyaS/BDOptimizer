import os
import time
from typing import Callable, Optional

import httpx

from packages.integrations.prune.config import provider_config
from packages.platform.models import AuditLog, UsageRecord


def _record_usage(
    org_id,
    provider,
    model,
    tokens_in,
    tokens_out,
    cost=0.0,
    *,
    db_session_factory: Optional[Callable] = None,
):
    if db_session_factory is None:
        from packages.platform.db import SessionLocal

        factory = SessionLocal
    else:
        factory = db_session_factory
    db = factory()
    try:
        db.add(
            UsageRecord(
                org_id=org_id or "system",
                provider=provider,
                model=model,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost=cost,
            )
        )
        db.commit()
    finally:
        db.close()


def _audit(
    org_id,
    action,
    details,
    *,
    db_session_factory: Optional[Callable] = None,
):
    if db_session_factory is None:
        from packages.platform.db import SessionLocal

        factory = SessionLocal
    else:
        factory = db_session_factory
    db = factory()
    try:
        db.add(AuditLog(org_id=org_id, action=action, resource_type="model_gateway", details=details))
        db.commit()
    finally:
        db.close()


def _resolve_api_key(provider: dict) -> str:
    if provider["name"] == "featherless":
        return os.getenv("FEATHERLESS_API_KEY") or provider.get("api_key") or ""
    if provider["name"] == "prune":
        return os.getenv("PRUNE_API_KEY") or provider.get("api_key") or ""
    return provider.get("api_key") or ""


def _resolve_model(
    provider: dict,
    cfg: dict,
    explicit_model: Optional[str],
    *,
    is_fallback: bool,
) -> str:
    if explicit_model:
        return explicit_model
    if provider["name"] == "featherless":
        return (
            os.getenv("FEATHERLESS_MODEL")
            or cfg.get("featherless_model")
            or cfg["default_model"]
        )
    if is_fallback:
        return cfg["fallback_model"]
    return cfg["default_model"]


def chat_completion(
    messages,
    org_id: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.7,
    max_tokens: int = 512,
    *,
    json_mode: bool = False,
    persist_records: bool = True,
    db_session_factory: Optional[Callable] = None,
    prefer_provider: Optional[str] = None,
    require_live: bool = False,
) -> dict:
    cfg = provider_config()
    primary = cfg["primary"]
    fallback = cfg["fallback"]

    if prefer_provider == "featherless":
        ordered = [(fallback, False), (primary, True)]
    else:
        ordered = [(primary, False), (fallback, True)]

    providers = [
        (prov, _resolve_model(prov, cfg, model, is_fallback=is_fb))
        for prov, is_fb in ordered
    ]

    # When prefer_provider is set or one provider has a key, try configured providers first.
    configured = [(prov, mdl) for prov, mdl in providers if _resolve_api_key(prov)]
    if not configured:
        if require_live:
            raise ValueError("No live LLM provider API key is configured.")
        prov, mdl = providers[0]
        content = "Mock response from " + prov["name"]
        if persist_records:
            _record_usage(
                org_id,
                prov["name"],
                mdl,
                0,
                len(content.split()),
                db_session_factory=db_session_factory,
            )
            _audit(
                org_id,
                "gateway.mock",
                {"provider": prov["name"], "model": mdl},
                db_session_factory=db_session_factory,
            )
        return {"provider": prov["name"], "model": mdl, "content": content, "mock": True}

    last_error = None
    for provider, mdl in configured:
        api_key = _resolve_api_key(provider)
        url = provider["base_url"].rstrip("/") + "/chat/completions"
        payload = {
            "model": mdl,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        try:
            with httpx.Client(timeout=cfg["timeout"]) as client:
                resp = client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            choice_obj = data["choices"][0]
            if choice_obj.get("finish_reason") == "length":
                raise RuntimeError(
                    "AI response was truncated because it reached the output token limit."
                )
            choice = choice_obj["message"]["content"]
            if not choice or not choice.strip():
                raise RuntimeError(f"{provider['name']} returned no visible text.")
            usage = data.get("usage", {})
            if persist_records:
                _record_usage(
                    org_id,
                    provider["name"],
                    mdl,
                    usage.get("prompt_tokens", 0),
                    usage.get("completion_tokens", 0),
                    db_session_factory=db_session_factory,
                )
                _audit(
                    org_id,
                    "gateway.success",
                    {"provider": provider["name"], "model": mdl},
                    db_session_factory=db_session_factory,
                )
            return {"provider": provider["name"], "model": mdl, "content": choice.strip(), "raw": data}
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            if persist_records:
                _audit(
                    org_id,
                    "gateway.failure",
                    {"provider": provider["name"], "model": mdl, "error": last_error},
                    db_session_factory=db_session_factory,
                )
            time.sleep(0.1)
            continue

    raise RuntimeError(f"all providers failed: {last_error}")