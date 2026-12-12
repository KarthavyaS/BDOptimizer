import httpx

from packages.platform.config import settings


class GraphifyClient:
    def __init__(self):
        self.base_url = settings.graphify_base_url.rstrip("/")
        self.api_key = settings.graphify_api_key
        self.timeout = settings.graphify_timeout

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _post(self, path: str, payload: dict) -> dict:
        url = self.base_url + path
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, json=payload, headers=self._headers())
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"graphify request failed: {exc}") from exc

    def index(self, payload: dict) -> dict:
        return self._post("/index", payload)

    def retrieve(self, payload: dict) -> dict:
        return self._post("/retrieve", payload)
