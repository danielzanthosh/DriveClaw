from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED_AI_PROVIDERS = ("openai", "openrouter", "anthropic", "google", "stub")
SUPPORTED_GOOGLE_INTEGRATIONS = ("drive", "gmail", "calendar", "docs", "sheets")


@dataclass
class AppSection:
    name: str = "DriveClaw"
    environment: str = "production"
    memory_file: str = "memory/project_memory.txt"


@dataclass
class TelegramSection:
    bot_token_env: str = "TELEGRAM_BOT_TOKEN"
    polling_timeout_seconds: int = 30
    archive_extensions: list[str] = field(default_factory=lambda: ["zip"])
    owner_chat_id: str = ""


@dataclass
class AISection:
    default_provider: str = "stub"
    default_model: str = "stub-main"
    fast_model: str = "stub-fast"
    fallback_model: str = "stub-fallback"
    admin_api_key_env: str = "DRIVECLAW_ADMIN_AI_API_KEY"
    allowed_providers: list[str] = field(default_factory=lambda: list(SUPPORTED_AI_PROVIDERS))


@dataclass
class GoogleSection:
    enabled_integrations: list[str] = field(default_factory=lambda: ["drive"])
    root_folder_name: str = "DriveClaw"
    credentials_path: str = "secrets/google_credentials.json"
    token_store_path: str = "secrets/google_token.json"


@dataclass
class GitHubSection:
    admin_token_env: str = "DRIVECLAW_ADMIN_GITHUB_TOKEN"
    default_repo_private: bool = True


@dataclass
class VercelSection:
    admin_token_env: str = "DRIVECLAW_ADMIN_VERCEL_TOKEN"
    auto_deploy_after_push: bool = False
    poll_attempts: int = 10
    poll_interval_seconds: int = 8


@dataclass
class StorageSection:
    temp_root: str = "temp/jobs"
    jobs_root: str = "data/jobs"
    users_root: str = "data/users"
    reports_root: str = "data/reports"
    archive_cache_root: str = "data/archive_cache"
    auto_clean_temp: bool = True


@dataclass
class SecuritySection:
    user_store_backend: str = "file"
    separate_user_directories: bool = True
    allow_admin_token_fallback: bool = False
    mask_secrets_in_logs: bool = True


@dataclass
class AppConfig:
    root_dir: Path
    app: AppSection = field(default_factory=AppSection)
    telegram: TelegramSection = field(default_factory=TelegramSection)
    ai: AISection = field(default_factory=AISection)
    google: GoogleSection = field(default_factory=GoogleSection)
    github: GitHubSection = field(default_factory=GitHubSection)
    vercel: VercelSection = field(default_factory=VercelSection)
    storage: StorageSection = field(default_factory=StorageSection)
    security: SecuritySection = field(default_factory=SecuritySection)

    def resolve_path(self, raw_path: str) -> Path:
        path = Path(raw_path)
        if path.is_absolute():
            return path
        return self.root_dir / path

    @property
    def memory_path(self) -> Path:
        return self.resolve_path(self.app.memory_file)

    @property
    def temp_root_path(self) -> Path:
        return self.resolve_path(self.storage.temp_root)

    @property
    def jobs_root_path(self) -> Path:
        return self.resolve_path(self.storage.jobs_root)

    @property
    def users_root_path(self) -> Path:
        return self.resolve_path(self.storage.users_root)

    @property
    def reports_root_path(self) -> Path:
        return self.resolve_path(self.storage.reports_root)

    @property
    def archive_cache_root_path(self) -> Path:
        return self.resolve_path(self.storage.archive_cache_root)

    @property
    def google_credentials_path(self) -> Path:
        return self.resolve_path(self.google.credentials_path)

    @property
    def google_token_store_path(self) -> Path:
        return self.resolve_path(self.google.token_store_path)

    def get_secret(self, env_name: str) -> str:
        return os.getenv(env_name, "").strip()

    def telegram_token(self) -> str:
        return self.get_secret(self.telegram.bot_token_env)

    def admin_ai_api_key(self) -> str:
        return self.get_secret(self.ai.admin_api_key_env)

    def admin_github_token(self) -> str:
        return self.get_secret(self.github.admin_token_env)

    def admin_vercel_token(self) -> str:
        return self.get_secret(self.vercel.admin_token_env)

    def ensure_runtime_directories(self) -> None:
        required = (
            self.memory_path.parent,
            self.temp_root_path,
            self.jobs_root_path,
            self.users_root_path,
            self.reports_root_path,
            self.archive_cache_root_path,
        )
        for path in required:
            path.mkdir(parents=True, exist_ok=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "app": self.app.__dict__,
            "telegram": self.telegram.__dict__,
            "ai": self.ai.__dict__,
            "google": self.google.__dict__,
            "github": self.github.__dict__,
            "vercel": self.vercel.__dict__,
            "storage": self.storage.__dict__,
            "security": self.security.__dict__,
        }


def default_config(root_dir: Path) -> AppConfig:
    return AppConfig(root_dir=root_dir)


def _merge_section(section: Any, values: dict[str, Any]) -> Any:
    for key, value in values.items():
        if hasattr(section, key):
            setattr(section, key, value)
    return section


def load_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    for key, value in values.items():
        os.environ.setdefault(key, value)
    return values


def load_app_config(config_path: Path, env_path: Path | None = None) -> AppConfig:
    root_dir = config_path.parent
    if env_path is not None:
        load_env_file(env_path)
    config = default_config(root_dir)
    if not config_path.exists():
        return config
    data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    _merge_section(config.app, data.get("app", {}))
    _merge_section(config.telegram, data.get("telegram", {}))
    _merge_section(config.ai, data.get("ai", {}))
    _merge_section(config.google, data.get("google", {}))
    _merge_section(config.github, data.get("github", {}))
    _merge_section(config.vercel, data.get("vercel", {}))
    _merge_section(config.storage, data.get("storage", {}))
    _merge_section(config.security, data.get("security", {}))
    return config


def save_env_file(env_path: Path, values: dict[str, str]) -> None:
    lines = ["# DriveClaw admin secrets"]
    for key, value in values.items():
        escaped = value.replace("\n", "\\n")
        lines.append(f"{key}={escaped}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _toml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        inner = ", ".join(_toml_scalar(item) for item in value)
        return f"[{inner}]"
    escaped = str(value).replace("\\", "\\\\").replace("\"", "\\\"")
    return f"\"{escaped}\""


def render_toml(data: dict[str, dict[str, Any]]) -> str:
    lines: list[str] = []
    for section_name, section_values in data.items():
        lines.append(f"[{section_name}]")
        for key, value in section_values.items():
            lines.append(f"{key} = {_toml_scalar(value)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def save_app_config(config_path: Path, config: AppConfig, env_path: Path, env_values: dict[str, str]) -> None:
    config_path.write_text(render_toml(config.to_dict()), encoding="utf-8")
    save_env_file(env_path, env_values)
    config.ensure_runtime_directories()
