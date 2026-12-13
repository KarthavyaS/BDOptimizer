import time
import uuid
from typing import Any, Optional

import httpx

from packages.platform.config import settings


def _resolve_mode(mode: Optional[str] = None, api_key: Optional[str] = None, mcp_token: Optional[str] = None) -> str:
    requested = (mode or settings.graphify_mode or "auto").strip().lower()
    key = api_key if api_key is not None else settings.graphify_api_key
    token = mcp_token if mcp_token is not None else settings.graphify_mcp_token
    if requested == "mock":
        return "mock"
    if requested == "real":
        return "real"
    if requested == "mcp":
        return "mcp"
    # auto
    if token:
        return "mcp"
    if key:
        return "real"
    return "mock"


def _mock_index(payload: dict) -> dict:
    entities = []
    relationships = []
    source_refs = []
    for doc in payload.get("documents", []) or []:
        name = doc.get("name", "document")
        source_refs.append(name)
        entities.append({
            "id": str(uuid.uuid4()),
            "type": "Document",
            "name": name,
            "attributes": {"document_type": doc.get("type", "text")},
            "evidence": [name],
            "source_refs": [name],
            "confidence": 0.6,
        })
    schema = payload.get("schema") or payload.get("schema_info") or {}
    for table in schema.get("tables", []) or []:
        table_name = table.get("name", "table")
        entities.append({
            "id": str(uuid.uuid4()),
            "type": "Table",
            "name": table_name,
            "attributes": table,
            "evidence": [table_name],
            "source_refs": source_refs or [table_name],
            "confidence": 0.7,
        })
    for rel in schema.get("relationships", []) or []:
        relationships.append({
            "source": rel.get("source", ""),
            "target": rel.get("target", ""),
            "type": rel.get("type", "related_to"),
            "evidence": rel.get("evidence", []) or [],
            "source_refs": rel.get("source_refs", []) or source_refs,
            "confidence": rel.get("confidence", 0.5),
        })
    return {
        "entities": entities,
        "relationships": relationships,
        "provider": "mock",
        "mode": "mock",
    }


def _mock_retrieve(payload: dict) -> dict:
    return {
        "entities": [],
        "relationships": [],
        "context": "mock retrieval",
        "evidence": [],
        "source_refs": [],
        "confidence": 0.0,
        "provider": "mock",
        "mode": "mock",
    }


class GraphifyClient:
    def __init__(self, mode: Optional[str] = None, base_url: Optional[str] = None,
                 api_key: Optional[str] = None, timeout: Optional[int] = None,
                 retries: Optional[int] = None, mcp_url: Optional[str] = None,
                 mcp_token: Optional[str] = None, mcp_repo: Optional[str] = None):
        self.base_url = (base_url if base_url is not None else settings.graphify_base_url).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.graphify_api_key
        self.timeout = timeout if timeout is not None else settings.graphify_timeout
        self.retries = retries if retries is not None else settings.graphify_retries
        self.mcp_repo = mcp_repo if mcp_repo is not None else settings.graphify_repo
        self.mcp_url = (mcp_url if mcp_url is not None else settings.graphify_mcp_url).rstrip("/")
        if self.mcp_repo and "?" not in self.mcp_url:
            self.mcp_url = self.mcp_url + "?repo=" + self.mcp_repo
        self.mcp_token = mcp_token if mcp_token is not None else settings.graphify_mcp_token
        self.mode = _resolve_mode(mode, self.api_key, self.mcp_token)

    def is_configured(self) -> bool:
        if self.mode == "mock":
            return False
        if self.mode == "mcp":
            return bool(self.mcp_token)
        return bool(self.api_key)

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _mcp_headers(self) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.mcp_token:
            headers["Authorization"] = f"Bearer {self.mcp_token}"
        return headers

    def _real_post(self, path: str, payload: dict) -> dict:
        url = self.base_url + path
        last_error = None
        attempts = max(1, int(self.retries) + 1)
        for attempt in range(attempts):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(url, json=payload, headers=self._headers())
                    resp.raise_for_status()
                    data = resp.json()
                if not isinstance(data, dict):
                    raise ValueError("graphify response must be a JSON object")
                return data
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:
                last_error = exc
                if attempt < attempts - 1:
                    time.sleep(min(0.5 * (attempt + 1), 2.0))
                    continue
                break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                break
        raise RuntimeError(f"graphify request failed: {last_error}")

    def _mcp_call(self, tool: str, arguments: dict) -> dict:
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }
        last_error = None
        attempts = max(1, int(self.retries) + 1)
        for attempt in range(attempts):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(self.mcp_url, json=body, headers=self._mcp_headers())
                    resp.raise_for_status()
                    # Handle SSE or JSON
                    text = resp.text
                    data = None
                    for line in text.splitlines():
                        if line.startswith("data:"):
                            try:
                                data = __import__("json").loads(line[5:].strip())
                            except Exception:
                                continue
                    if data is None:
                        try:
                            data = resp.json()
                        except Exception:
                            data = {"result": {"content": [{"type": "text", "text": text}]}}
                if not isinstance(data, dict):
                    raise ValueError("mcp response must be a JSON object")
                # Extract text content
                result = data.get("result", data)
                content = result.get("content", []) if isinstance(result, dict) else []
                texts = []
                for item in content if isinstance(content, list) else []:
                    if isinstance(item, dict) and item.get("type") == "text":
                        texts.append(str(item.get("text", "")))
                joined = "\n".join(texts).strip()
                return {
                    "entities": [],
                    "relationships": [],
                    "context": joined or str(result),
                    "evidence": [],
                    "source_refs": [],
                    "confidence": 0.0,
                    "provider": "graphify-mcp",
                    "mode": "mcp",
                }
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:
                last_error = exc
                if attempt < attempts - 1:
                    time.sleep(min(0.5 * (attempt + 1), 2.0))
                    continue
                break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                break
        raise RuntimeError(f"graphify mcp request failed: {last_error}")

    def index(self, payload: dict) -> dict:
        if self.mode == "mock" or not self.is_configured():
            result = _mock_index(payload)
            result["provider"] = "mock"
            result["mode"] = "mock"
            return result
        if self.mode == "mcp":
            # Graphify MCP has no business-document indexing; keep local mock indexing.
            result = _mock_index(payload)
            result["provider"] = "graphify-mcp"
            result["mode"] = "mcp"
            return result
        data = self._real_post("/index", payload)
        data.setdefault("provider", "graphify")
        data.setdefault("mode", "real")
        return data

    def retrieve(self, payload: dict) -> dict:
        if self.mode == "mock" or not self.is_configured():
            result = _mock_retrieve(payload)
            result["provider"] = "mock"
            result["mode"] = "mock"
            return result
        if self.mode == "mcp":
            question = payload.get("query") or "graph summary"
            args = {"question": question}
            if self.mcp_repo:
                args["repository_id"] = self.mcp_repo
            return self._mcp_call("query_graph", args)
        data = self._real_post("/retrieve", payload)
        data.setdefault("provider", "graphify")
        data.setdefault("mode", "real")
        return data

    def health(self) -> bool:
        if not self.is_configured():
            return True
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.get(self.mcp_url if self.mode == "mcp" else self.base_url + "/health", headers=self._mcp_headers() if self.mode == "mcp" else self._headers())
                return resp.status_code < 400
        except Exception:  # noqa: BLE001
            return False


def get_client(mode: Optional[str] = None, **kwargs) -> GraphifyClient:
    return GraphifyClient(mode=mode, **kwargs)


GraphifyProvider = GraphifyClient