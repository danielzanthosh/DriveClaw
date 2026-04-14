from __future__ import annotations

import argparse
from pathlib import Path

from telegram.ext import Application

from bot.handlers import BotServices, DriveClawHandlers
from core.config import default_config, load_app_config
from core.logger import configure_logging
from integrations.drive_client import GoogleDriveClient
from integrations.github_client import GitHubClient
from integrations.vercel_client import VercelClient
from jobs.pipeline import JobPipeline
from services.bootstrap import BootstrapWizard
from services.memory_manager import MemoryManager
from services.project_detector import ProjectDetector
from services.user_settings_store import FileUserSettingsStore
from services.workspace import WorkspaceManager


def build_services(root_dir: Path) -> BotServices:
    config_path = root_dir / "config.toml"
    env_path = root_dir / ".env"
    config = load_app_config(config_path, env_path) if config_path.exists() else default_config(root_dir)
    config.ensure_runtime_directories()
    memory_manager = MemoryManager(config.memory_path)
    memory_manager.ensure_file()
    user_store = FileUserSettingsStore(config.users_root_path)
    workspace_manager = WorkspaceManager(config.temp_root_path)
    detector = ProjectDetector()
    drive_client = GoogleDriveClient(config)
    github_client = GitHubClient()
    vercel_client = VercelClient()
    pipeline = JobPipeline(
        config=config,
        memory_manager=memory_manager,
        workspace_manager=workspace_manager,
        detector=detector,
        drive_client=drive_client,
        github_client=github_client,
        vercel_client=vercel_client,
    )
    return BotServices(
        config=config,
        memory_manager=memory_manager,
        user_store=user_store,
        pipeline=pipeline,
    )


def run_bot(root_dir: Path) -> None:
    services = build_services(root_dir)
    token = services.config.telegram_token()
    if not token:
        raise RuntimeError("Telegram bot token is missing. Run bootstrap first.")
    application = Application.builder().token(token).concurrent_updates(False).build()
    handlers = DriveClawHandlers(services)
    handlers.register(application)
    application.run_polling(poll_interval=1.5, timeout=services.config.telegram.polling_timeout_seconds)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="DriveClaw Telegram dev bot")
    parser.add_argument("--bootstrap", action="store_true", help="Run terminal bootstrap")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("bootstrap", help="Run terminal bootstrap")
    subparsers.add_parser("run", help="Run the Telegram bot")
    return parser.parse_args()


def main() -> None:
    configure_logging()
    root_dir = Path(__file__).resolve().parent
    args = parse_args()
    if args.bootstrap or args.command == "bootstrap":
        BootstrapWizard(root_dir).run()
        return
    run_bot(root_dir)


if __name__ == "__main__":
    main()
