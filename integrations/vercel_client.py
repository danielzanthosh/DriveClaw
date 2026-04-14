from __future__ import annotations

import time
from urllib.parse import urlparse

import httpx


class VercelClientError(RuntimeError):
    pass


class VercelClient:
    def __init__(self, timeout_seconds: int = 30):
        self.timeout_seconds = timeout_seconds

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def create_deployment_from_repo(
        self,
        token: str,
        repo_url: str,
        project_name: str,
        branch: str = "main",
        framework: str | None = None,
    ) -> dict:
        parsed = urlparse(repo_url)
        repo_path = parsed.path.strip("/").removesuffix(".git")
        payload = {
            "name": project_name,
            "gitSource": {
                "type": "github",
                "repo": repo_path,
                "ref": branch,
            },
        }
        if framework and framework != "unknown":
            payload["projectSettings"] = {"framework": framework}
        response = httpx.post(
            "https://api.vercel.com/v13/deployments",
            headers=self._headers(token),
            json=payload,
            timeout=self.timeout_seconds,
        )
        if response.status_code >= 400:
            raise VercelClientError(f"Vercel deploy request failed: {response.status_code} {response.text[:500]}")
        return response.json()

    def get_deployment(self, token: str, deployment_id: str) -> dict:
        response = httpx.get(
            f"https://api.vercel.com/v13/deployments/{deployment_id}",
            headers=self._headers(token),
            timeout=self.timeout_seconds,
        )
        if response.status_code >= 400:
            raise VercelClientError(f"Vercel status lookup failed: {response.status_code} {response.text[:500]}")
        return response.json()

    def wait_for_completion(self, token: str, deployment_id: str, attempts: int = 10, interval_seconds: int = 8) -> dict:
        latest: dict = {}
        for _ in range(attempts):
            latest = self.get_deployment(token, deployment_id)
            state = latest.get("readyState") or latest.get("state")
            if state in {"READY", "ERROR", "CANCELED"}:
                return latest
            time.sleep(interval_seconds)
        return latest
