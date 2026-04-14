from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from telegram import User


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def mask_secret(value: str) -> str:
    if not value:
        return "not set"
    if len(value) <= 6:
        return "*" * len(value)
    return f"{value[:3]}...{value[-3:]}"


@dataclass
class UserProfile:
    telegram_user_id: int
    username: str = ""
    display_name: str = ""
    ai_provider: str = ""
    default_model: str = ""
    fast_model: str = ""
    fallback_model: str = ""
    enabled_google_tools: list[str] = field(default_factory=list)
    google_config_ref: str = ""
    auto_deploy: bool = False
    auto_cleanup: bool = True
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass
class UserSecrets:
    ai_api_key: str = ""
    github_token: str = ""
    vercel_token: str = ""


@dataclass
class UserSettingsBundle:
    profile: UserProfile
    secrets: UserSecrets

    def masked_summary(self) -> dict[str, Any]:
        return {
            "telegram_user_id": self.profile.telegram_user_id,
            "username": self.profile.username or "unknown",
            "display_name": self.profile.display_name or "unknown",
            "ai_provider": self.profile.ai_provider or "not set",
            "default_model": self.profile.default_model or "not set",
            "fast_model": self.profile.fast_model or "not set",
            "fallback_model": self.profile.fallback_model or "not set",
            "enabled_google_tools": self.profile.enabled_google_tools,
            "google_config_ref": self.profile.google_config_ref or "not set",
            "auto_deploy": self.profile.auto_deploy,
            "auto_cleanup": self.profile.auto_cleanup,
            "ai_api_key": mask_secret(self.secrets.ai_api_key),
            "github_token": mask_secret(self.secrets.github_token),
            "vercel_token": mask_secret(self.secrets.vercel_token),
            "updated_at": self.profile.updated_at,
        }


class FileUserSettingsStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _user_dir(self, user_id: int) -> Path:
        path = self.root / str(user_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _profile_path(self, user_id: int) -> Path:
        return self._user_dir(user_id) / "profile.json"

    def _secrets_path(self, user_id: int) -> Path:
        return self._user_dir(user_id) / "secrets.json"

    def _write_json(self, path: Path, payload: dict[str, Any]) -> None:
        with NamedTemporaryFile("w", delete=False, dir=str(path.parent), encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            temp_path = Path(handle.name)
        temp_path.replace(path)
        if os.name != "nt":
            path.chmod(0o600)

    def _read_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def get_or_create_bundle(self, telegram_user: User) -> UserSettingsBundle:
        profile_path = self._profile_path(telegram_user.id)
        secrets_path = self._secrets_path(telegram_user.id)
        profile_data = self._read_json(profile_path)
        secrets_data = self._read_json(secrets_path)
        if not profile_data:
            profile = UserProfile(
                telegram_user_id=telegram_user.id,
                username=telegram_user.username or "",
                display_name=telegram_user.full_name,
            )
            self._write_json(profile_path, asdict(profile))
        else:
            profile = UserProfile(**profile_data)
        if not secrets_data:
            secrets = UserSecrets()
            self._write_json(secrets_path, asdict(secrets))
        else:
            secrets = UserSecrets(**secrets_data)
        return UserSettingsBundle(profile=profile, secrets=secrets)

    def save_bundle(self, bundle: UserSettingsBundle) -> None:
        bundle.profile.updated_at = utc_now()
        self._write_json(self._profile_path(bundle.profile.telegram_user_id), asdict(bundle.profile))
        self._write_json(self._secrets_path(bundle.profile.telegram_user_id), asdict(bundle.secrets))

    def update_profile(self, user_id: int, updates: dict[str, Any]) -> UserSettingsBundle:
        bundle = self.load_bundle(user_id)
        for key, value in updates.items():
            if hasattr(bundle.profile, key):
                setattr(bundle.profile, key, value)
        bundle.profile.updated_at = utc_now()
        self.save_bundle(bundle)
        return bundle

    def update_secrets(self, user_id: int, updates: dict[str, str]) -> UserSettingsBundle:
        bundle = self.load_bundle(user_id)
        for key, value in updates.items():
            if hasattr(bundle.secrets, key):
                setattr(bundle.secrets, key, value)
        self.save_bundle(bundle)
        return bundle

    def load_bundle(self, user_id: int) -> UserSettingsBundle:
        profile_data = self._read_json(self._profile_path(user_id))
        secrets_data = self._read_json(self._secrets_path(user_id))
        profile = UserProfile(**profile_data) if profile_data else UserProfile(telegram_user_id=user_id)
        secrets = UserSecrets(**secrets_data) if secrets_data else UserSecrets()
        return UserSettingsBundle(profile=profile, secrets=secrets)
