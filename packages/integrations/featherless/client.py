from typing import Any, Callable, Optional


def generate_response(
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    *,
    model: Optional[str] = None,
    org_id: Optional[str] = None,
    persist_records: bool = False,
    db_session_factory: Optional[Callable[[], Any]] = None,
) -> str:
    """Invoke the platform LLM gateway targeting Featherless (with configured fallbacks)."""
    from packages.integrations.prune.gateway import chat_completion

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    result = chat_completion(
        messages=messages,
        org_id=org_id,
        model=model,
        temperature=0.2,
        max_tokens=6000,
        json_mode=json_mode,
        persist_records=persist_records,
        db_session_factory=db_session_factory,
        prefer_provider="featherless",
        require_live=True,
    )
    content = str(result.get("content", "")).strip()
    if not content:
        raise RuntimeError("Featherless returned no visible text.")
    return content
