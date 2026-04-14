from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.config import (
    SUPPORTED_AI_PROVIDERS,
    SUPPORTED_GOOGLE_INTEGRATIONS,
    AppConfig,
    default_config,
    load_app_config,
    save_app_config,
)
from services.memory_manager import MemoryManager


def ask_text(label: str, default: str = "", required: bool = False) -> str:
    prompt = f"{label}"
    if default:
        prompt += f" [{default}]"
    prompt += ": "
    while True:
        value = input(prompt).strip()
        if value:
            return value
        if default:
            return default
        if not required:
            return ""
        print("This field is required.")


def ask_secret(label: str, current_value: str = "", required: bool = False) -> str:
    while True:
        suffix = " [leave blank to keep current]" if current_value else ""
        value = input(f"{label}{suffix}: ").strip()
        if value:
            return value
        if current_value:
            return current_value
        if not required:
            return ""
        print("This field is required.")


def ask_bool(label: str, default: bool = True) -> bool:
    default_hint = "Y/n" if default else "y/N"
    while True:
        value = input(f"{label} [{default_hint}]: ").strip().lower()
        if not value:
            return default
        if value in {"y", "yes"}:
            return True
        if value in {"n", "no"}:
            return False
        print("Please answer yes or no.")


def ask_choice(label: str, options: list[str], default: str) -> str:
    options_text = ", ".join(options)
    while True:
        value = ask_text(f"{label} ({options_text})", default=default, required=True).lower()
        if value in options:
            return value
        print(f"Choose one of: {options_text}")


def ask_csv(label: str, options: tuple[str, ...], default: list[str]) -> list[str]:
    default_text = ", ".join(default)
    while True:
        raw = ask_text(label, default=default_text)
        values = [item.strip().lower() for item in raw.split(",") if item.strip()]
        if all(item in options for item in values):
            return sorted(set(values))
        print(f"Choose only from: {', '.join(options)}")


@dataclass
class BootstrapResult:
    config: AppConfig
    env_values: dict[str, str]


class BootstrapWizard:
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.config_path = self.root_dir / "config.toml"
        self.env_path = self.root_dir / ".env"

    def run(self) -> BootstrapResult | None:
        print("DriveClaw bootstrap")
        print("This config is for the bot owner and shared app runtime only.")
        print("")

        if self.config_path.exists():
            config = load_app_config(self.config_path, self.env_path)
        else:
            config = default_config(self.root_dir)
        config.app.name = ask_text("Bot/app name", default=config.app.name, required=True)
        telegram_token = ask_secret(
            "Telegram bot token",
            current_value=config.telegram_token(),
            required=True,
        )
        config.ai.default_provider = ask_choice(
            "Default AI provider",
            list(SUPPORTED_AI_PROVIDERS),
            default=config.ai.default_provider,
        )
        admin_ai_key = ask_secret(
            "Admin/default AI API key",
            current_value=config.admin_ai_api_key(),
        )
        config.ai.default_model = ask_text("Default model", default=config.ai.default_model, required=True)
        config.ai.fast_model = ask_text("Fast model", default=config.ai.fast_model, required=True)
        config.ai.fallback_model = ask_text("Fallback model", default=config.ai.fallback_model, required=True)
        config.google.enabled_integrations = ask_csv(
            "Enabled Google integrations (comma separated)",
            SUPPORTED_GOOGLE_INTEGRATIONS,
            default=config.google.enabled_integrations,
        )
        config.google.root_folder_name = ask_text(
            "Google Drive root folder name",
            default=config.google.root_folder_name,
            required=True,
        )
        config.google.credentials_path = ask_text(
            "Google credentials file path",
            default=config.google.credentials_path,
            required=True,
        )
        config.google.token_store_path = ask_text(
            "Google token config path",
            default=config.google.token_store_path,
            required=True,
        )
        admin_github_token = ask_secret(
            "Admin/default GitHub token",
            current_value=config.admin_github_token(),
        )
        admin_vercel_token = ask_secret(
            "Admin/default Vercel token",
            current_value=config.admin_vercel_token(),
        )
        config.vercel.auto_deploy_after_push = ask_bool(
            "Auto-deploy after GitHub upload?",
            default=config.vercel.auto_deploy_after_push,
        )
        config.storage.auto_clean_temp = ask_bool(
            "Auto-clean temp files?",
            default=config.storage.auto_clean_temp,
        )
        config.storage.temp_root = ask_text("Temp workspace root", default=config.storage.temp_root, required=True)
        config.storage.jobs_root = ask_text("Jobs data root", default=config.storage.jobs_root, required=True)
        config.storage.users_root = ask_text("Per-user settings root", default=config.storage.users_root, required=True)
        config.storage.reports_root = ask_text("Reports root", default=config.storage.reports_root, required=True)
        config.storage.archive_cache_root = ask_text(
            "Archive cache root",
            default=config.storage.archive_cache_root,
            required=True,
        )
        config.app.memory_file = ask_text("Memory file path", default=config.app.memory_file, required=True)

        env_values = {
            config.telegram.bot_token_env: telegram_token,
            config.ai.admin_api_key_env: admin_ai_key,
            config.github.admin_token_env: admin_github_token,
            config.vercel.admin_token_env: admin_vercel_token,
        }

        print("")
        print("Summary")
        print(f"- app: {config.app.name}")
        print(f"- ai provider: {config.ai.default_provider}")
        print(
            f"- models: {config.ai.default_model} | {config.ai.fast_model} | {config.ai.fallback_model}"
        )
        print(f"- google integrations: {', '.join(config.google.enabled_integrations) or 'none'}")
        print(f"- temp root: {config.storage.temp_root}")
        print(f"- users root: {config.storage.users_root}")
        print(f"- memory file: {config.app.memory_file}")
        print("")

        if not ask_bool("Save config now?", default=True):
            print("Bootstrap cancelled without writing files.")
            return None

        save_app_config(self.config_path, config, self.env_path, env_values)
        memory_manager = MemoryManager(config.memory_path)
        memory_manager.ensure_file()
        memory_manager.update_summary(
            {
                "app_name": config.app.name,
                "default_provider": config.ai.default_provider,
                "default_models": (
                    f"{config.ai.default_model} | {config.ai.fast_model} | {config.ai.fallback_model}"
                ),
                "enabled_google_integrations": ", ".join(config.google.enabled_integrations),
                "user_preferences": (
                    f"auto_deploy={config.vercel.auto_deploy_after_push}, "
                    f"auto_cleanup={config.storage.auto_clean_temp}"
                ),
            }
        )
        memory_manager.append_decision("bootstrap | admin configuration saved")
        print(f"Saved config to {self.config_path}")
        print(f"Saved secrets to {self.env_path}")
        print(f"Ensured memory file at {config.memory_path}")
        return BootstrapResult(config=config, env_values=env_values)
