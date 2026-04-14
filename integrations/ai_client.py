from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx


class AIClientError(RuntimeError):
    pass


@dataclass
class AIClientConfig:
    provider: str
    api_key: str
    default_model: str
    fast_model: str
    fallback_model: str


class BaseAIClient:
    async def summarize_detection(self, report: dict[str, Any], prompt_path: Path) -> str:
        raise NotImplementedError

    async def explain_failure(self, failure_text: str) -> str:
        raise NotImplementedError


class StubAIClient(BaseAIClient):
    async def summarize_detection(self, report: dict[str, Any], prompt_path: Path) -> str:
        summary = [
            f"Framework: {report.get('framework', 'unknown')}",
            f"Project type: {report.get('project_type', 'unknown')}",
            f"Vercel fit: {report.get('vercel_compatibility', 'unknown')}",
        ]
        missing = report.get("missing_config_files") or []
        if missing:
            summary.append("Main gap: " + missing[0])
        return " | ".join(summary)

    async def explain_failure(self, failure_text: str) -> str:
        return f"Deployment failed. Review this first: {failure_text[:500]}"


class OpenAICompatibleClient(BaseAIClient):
    def __init__(self, base_url: str, config: AIClientConfig, extra_headers: dict[str, str] | None = None):
        self.base_url = base_url.rstrip("/")
        self.config = config
        self.extra_headers = extra_headers or {}

    async def summarize_detection(self, report: dict[str, Any], prompt_path: Path) -> str:
        system_prompt = prompt_path.read_text(encoding="utf-8")
        user_prompt = json.dumps(report, indent=2, sort_keys=True)
        response = await self._chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model=self.config.default_model,
        )
        return response.strip()

    async def explain_failure(self, failure_text: str) -> str:
        response = await self._chat(
            messages=[
                {
                    "role": "system",
                    "content": "Explain deployment failures in plain language and suggest the next safe fix.",
                },
                {"role": "user", "content": failure_text[:4000]},
            ],
            model=self.config.fast_model or self.config.default_model,
        )
        return response.strip()

    async def _chat(self, messages: list[dict[str, str]], model: str) -> str:
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            **self.extra_headers,
        }
        payload = {"model": model, "messages": messages, "temperature": 0.1}
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
        if response.status_code >= 400:
            raise AIClientError(f"AI request failed: {response.status_code} {response.text[:500]}")
        data = response.json()
        choices = data.get("choices", [])
        if not choices:
            raise AIClientError("AI response did not contain any choices.")
        return choices[0]["message"]["content"]


class AnthropicClient(BaseAIClient):
    def __init__(self, config: AIClientConfig):
        self.config = config

    async def summarize_detection(self, report: dict[str, Any], prompt_path: Path) -> str:
        prompt = prompt_path.read_text(encoding="utf-8")
        return await self._message(f"{prompt}\n\n{json.dumps(report, indent=2)}")

    async def explain_failure(self, failure_text: str) -> str:
        return await self._message(
            "Explain this deployment failure in plain language and suggest the next safe fix:\n\n"
            + failure_text[:4000]
        )

    async def _message(self, content: str) -> str:
        headers = {
            "x-api-key": self.config.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.config.default_model,
            "max_tokens": 600,
            "messages": [{"role": "user", "content": content}],
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=payload,
            )
        if response.status_code >= 400:
            raise AIClientError(f"Anthropic request failed: {response.status_code} {response.text[:500]}")
        data = response.json()
        parts = data.get("content", [])
        if not parts:
            raise AIClientError("Anthropic response did not contain content.")
        return "".join(part.get("text", "") for part in parts)


def build_ai_client(config: AIClientConfig | None) -> BaseAIClient:
    if config is None or not config.api_key:
        return StubAIClient()
    provider = config.provider.lower()
    if provider == "openai":
        return OpenAICompatibleClient("https://api.openai.com/v1", config)
    if provider == "openrouter":
        return OpenAICompatibleClient(
            "https://openrouter.ai/api/v1",
            config,
            extra_headers={"HTTP-Referer": "https://driveclaw.local", "X-Title": "DriveClaw"},
        )
    if provider == "anthropic":
        return AnthropicClient(config)
    if provider == "google":
        raise AIClientError("Google AI provider is not wired yet in this MVP scaffold.")
    return StubAIClient()
