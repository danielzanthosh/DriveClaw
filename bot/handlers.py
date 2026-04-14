from __future__ import annotations

import asyncio
from dataclasses import dataclass

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from bot.commands import (
    build_analysis_text,
    build_help_text,
    build_job_status_text,
    build_providers_text,
    build_settings_text,
)
from core.config import AppConfig, SUPPORTED_GOOGLE_INTEGRATIONS
from integrations.telegram_client import download_document, is_supported_archive
from jobs.pipeline import JobPipeline
from services.memory_manager import MemoryManager
from services.user_settings_store import FileUserSettingsStore

CONNECT_PROVIDER, CONNECT_AI_KEY, CONNECT_DEFAULT_MODEL, CONNECT_FAST_MODEL, CONNECT_FALLBACK_MODEL, CONNECT_GITHUB, CONNECT_VERCEL, CONNECT_GOOGLE, CONNECT_GOOGLE_REF, CONNECT_AUTO_DEPLOY, CONNECT_AUTO_CLEAN, CONNECT_CONFIRM = range(12)
TOKEN_FIELD, TOKEN_VALUE = range(20, 22)
GOOGLE_TOOLS, GOOGLE_REF = range(30, 32)


def parse_bool(raw: str) -> bool | None:
    value = raw.strip().lower()
    if value in {"yes", "y", "true"}:
        return True
    if value in {"no", "n", "false"}:
        return False
    return None


@dataclass
class BotServices:
    config: AppConfig
    memory_manager: MemoryManager
    user_store: FileUserSettingsStore
    pipeline: JobPipeline


class DriveClawHandlers:
    def __init__(self, services: BotServices):
        self.services = services

    def register(self, application: Application) -> None:
        application.add_handler(self._connect_conversation())
        application.add_handler(self._token_conversation())
        application.add_handler(self._google_conversation())
        application.add_handler(CommandHandler("start", self.start))
        application.add_handler(CommandHandler("help", self.help))
        application.add_handler(CommandHandler("upload", self.upload))
        application.add_handler(CommandHandler("status", self.status))
        application.add_handler(CommandHandler("deploy", self.deploy))
        application.add_handler(CommandHandler("restore", self.restore))
        application.add_handler(CommandHandler("cleanup", self.cleanup))
        application.add_handler(CommandHandler("memory", self.memory))
        application.add_handler(CommandHandler("config", self.config))
        application.add_handler(CommandHandler("bootstrap", self.bootstrap))
        application.add_handler(CommandHandler("settings", self.settings))
        application.add_handler(CommandHandler("providers", self.providers))
        application.add_handler(MessageHandler(filters.Document.ALL, self.handle_document))

    def _connect_conversation(self) -> ConversationHandler:
        return ConversationHandler(
            entry_points=[CommandHandler("connect", self.connect_start)],
            states={
                CONNECT_PROVIDER: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_provider)],
                CONNECT_AI_KEY: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_ai_key)],
                CONNECT_DEFAULT_MODEL: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_default_model)],
                CONNECT_FAST_MODEL: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_fast_model)],
                CONNECT_FALLBACK_MODEL: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_fallback_model)],
                CONNECT_GITHUB: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_github)],
                CONNECT_VERCEL: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_vercel)],
                CONNECT_GOOGLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_google)],
                CONNECT_GOOGLE_REF: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_google_ref)],
                CONNECT_AUTO_DEPLOY: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_auto_deploy)],
                CONNECT_AUTO_CLEAN: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_auto_clean)],
                CONNECT_CONFIRM: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.connect_confirm)],
            },
            fallbacks=[CommandHandler("cancel", self.cancel)],
        )

    def _token_conversation(self) -> ConversationHandler:
        return ConversationHandler(
            entry_points=[CommandHandler("tokens", self.tokens_start)],
            states={
                TOKEN_FIELD: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.tokens_field)],
                TOKEN_VALUE: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.tokens_value)],
            },
            fallbacks=[CommandHandler("cancel", self.cancel)],
        )

    def _google_conversation(self) -> ConversationHandler:
        return ConversationHandler(
            entry_points=[CommandHandler("google", self.google_start)],
            states={
                GOOGLE_TOOLS: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.google_tools)],
                GOOGLE_REF: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.google_ref)],
            },
            fallbacks=[CommandHandler("cancel", self.cancel)],
        )

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(
            f"{self.services.config.app.name} is ready.\n"
            "Use /connect to save your personal credentials, then send a .zip archive."
        )

    async def help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(build_help_text(self.services.config.app.name))

    async def upload(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text("Send a .zip file in this chat and I will inspect it safely without running the code.")

    async def status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        job = self.services.pipeline.get_latest_job(update.effective_user.id)
        if not job:
            await update.message.reply_text("No jobs yet. Send a .zip file to start.")
            return
        await update.message.reply_text(build_job_status_text(job))

    async def deploy(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        progress = await update.message.reply_text("Starting deploy for your latest analyzed project...")
        try:
            job = await asyncio.to_thread(
                self.services.pipeline.deploy_latest_job,
                update.effective_user.id,
                bundle,
            )
            await progress.edit_text(build_job_status_text(job))
        except Exception as exc:
            await progress.edit_text(f"Deployment failed before completion: {exc}")

    async def restore(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        job = self.services.pipeline.get_latest_job(update.effective_user.id)
        if not job:
            await update.message.reply_text("No archived job found for this user.")
            return
        await update.message.reply_text(
            "Latest artifact references:\n"
            f"- archive cache: {job.local_archive_path or 'missing'}\n"
            f"- drive archive: {job.drive_archive_url or 'not uploaded'}\n"
            f"- analysis report: {job.analysis_report_path or 'missing'}\n"
            f"- repo: {job.repo_url or 'not created'}\n"
            f"- deployment: {job.deployment_url or 'not deployed'}"
        )

    async def cleanup(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        removed = await asyncio.to_thread(self.services.pipeline.cleanup_user_cache, update.effective_user.id)
        await update.message.reply_text(f"Cleanup finished. Removed {removed} local archive cache item(s).")

    async def memory(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(self.services.memory_manager.summary_text())

    async def config(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        config = self.services.config
        await update.message.reply_text(
            "Safe runtime config summary:\n"
            f"- app: {config.app.name}\n"
            f"- ai default provider: {config.ai.default_provider}\n"
            f"- google integrations: {', '.join(config.google.enabled_integrations)}\n"
            f"- temp root: {config.storage.temp_root}\n"
            f"- users root: {config.storage.users_root}\n"
            f"- admin token fallback: {config.security.allow_admin_token_fallback}"
        )

    async def bootstrap(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(
            "Admin bootstrap is terminal-only.\n"
            "Run `driveclaw bootstrap` or `python main.py --bootstrap` on the server.\n"
            "Telegram users should use /connect instead."
        )

    async def settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        await update.message.reply_text(build_settings_text(bundle))

    async def providers(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        await update.message.reply_text(build_providers_text(self.services.config, bundle))

    async def handle_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        document = update.message.document
        if not is_supported_archive(document):
            await update.message.reply_text("DriveClaw accepts .zip archives only.")
            return
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        job = self.services.pipeline.create_job(
            update.effective_user.id,
            update.effective_user.username or str(update.effective_user.id),
            document.file_name,
        )
        archive_path = self.services.pipeline.archive_destination(job.job_id, document.file_name)
        progress = await update.message.reply_text("Downloading archive safely...")
        try:
            await download_document(context.bot, document, archive_path)
            await progress.edit_text("Analyzing project structure without running code...")
            result = await asyncio.to_thread(self.services.pipeline.analyze_job, job.job_id, archive_path, bundle)
            await progress.edit_text(build_analysis_text(result))
        except Exception as exc:
            await progress.edit_text(f"Upload processing failed: {exc}")

    async def connect_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        context.user_data["connect"] = {}
        await update.message.reply_text(
            "User onboarding started.\n"
            f"Reply with your AI provider ({', '.join(self.services.config.ai.allowed_providers)}).\n"
            f"Current: {bundle.profile.ai_provider or self.services.config.ai.default_provider}"
        )
        return CONNECT_PROVIDER

    async def connect_provider(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        provider = update.message.text.strip().lower()
        if provider not in self.services.config.ai.allowed_providers:
            await update.message.reply_text("Unsupported provider. Try again.")
            return CONNECT_PROVIDER
        context.user_data["connect"]["ai_provider"] = provider
        await update.message.reply_text("Send your AI API key, or reply `skip` to keep the current value.")
        return CONNECT_AI_KEY

    async def connect_ai_key(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = update.message.text.strip()
        context.user_data["connect"]["ai_api_key"] = None if value.lower() == "skip" else value
        await update.message.reply_text(
            "Send your default model name, or reply `default` to use the app default."
        )
        return CONNECT_DEFAULT_MODEL

    async def connect_default_model(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = update.message.text.strip()
        context.user_data["connect"]["default_model"] = (
            self.services.config.ai.default_model if value.lower() == "default" else value
        )
        await update.message.reply_text("Send your fast model name, or reply `default`.")
        return CONNECT_FAST_MODEL

    async def connect_fast_model(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = update.message.text.strip()
        context.user_data["connect"]["fast_model"] = (
            self.services.config.ai.fast_model if value.lower() == "default" else value
        )
        await update.message.reply_text("Send your fallback model name, or reply `default`.")
        return CONNECT_FALLBACK_MODEL

    async def connect_fallback_model(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = update.message.text.strip()
        context.user_data["connect"]["fallback_model"] = (
            self.services.config.ai.fallback_model if value.lower() == "default" else value
        )
        await update.message.reply_text("Send your GitHub token, or reply `skip` to keep the current value.")
        return CONNECT_GITHUB

    async def connect_github(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = update.message.text.strip()
        context.user_data["connect"]["github_token"] = None if value.lower() == "skip" else value
        await update.message.reply_text("Send your Vercel token, or reply `skip` to keep the current value.")
        return CONNECT_VERCEL

    async def connect_vercel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = update.message.text.strip()
        context.user_data["connect"]["vercel_token"] = None if value.lower() == "skip" else value
        await update.message.reply_text(
            "Send enabled Google tools as comma-separated values from "
            f"{', '.join(SUPPORTED_GOOGLE_INTEGRATIONS)}, or `none`."
        )
        return CONNECT_GOOGLE

    async def connect_google(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        raw = update.message.text.strip().lower()
        if raw == "none":
            tools: list[str] = []
        else:
            tools = [item.strip() for item in raw.split(",") if item.strip()]
            if any(item not in SUPPORTED_GOOGLE_INTEGRATIONS for item in tools):
                await update.message.reply_text("Unsupported Google tool. Try again.")
                return CONNECT_GOOGLE
        context.user_data["connect"]["enabled_google_tools"] = sorted(set(tools))
        await update.message.reply_text(
            "Send your Google credentials/config reference, or reply `skip` to keep the current value."
        )
        return CONNECT_GOOGLE_REF

    async def connect_google_ref(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = update.message.text.strip()
        context.user_data["connect"]["google_config_ref"] = None if value.lower() == "skip" else value
        await update.message.reply_text("Auto-deploy after GitHub push? Reply yes or no.")
        return CONNECT_AUTO_DEPLOY

    async def connect_auto_deploy(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = parse_bool(update.message.text)
        if value is None:
            await update.message.reply_text("Please reply yes or no.")
            return CONNECT_AUTO_DEPLOY
        context.user_data["connect"]["auto_deploy"] = value
        await update.message.reply_text(
            "Auto-clean local cached artifacts after completion? Reply yes or no."
        )
        return CONNECT_AUTO_CLEAN

    async def connect_auto_clean(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        value = parse_bool(update.message.text)
        if value is None:
            await update.message.reply_text("Please reply yes or no.")
            return CONNECT_AUTO_CLEAN
        context.user_data["connect"]["auto_cleanup"] = value
        await update.message.reply_text("Reply `save` to persist these settings, or `cancel` to abort.")
        return CONNECT_CONFIRM

    async def connect_confirm(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if update.message.text.strip().lower() != "save":
            await update.message.reply_text("Onboarding cancelled. Nothing was changed.")
            return ConversationHandler.END
        payload = context.user_data.get("connect", {})
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        if "ai_provider" in payload:
            bundle.profile.ai_provider = payload["ai_provider"]
        for field_name in ("default_model", "fast_model", "fallback_model", "enabled_google_tools", "auto_deploy", "auto_cleanup"):
            if field_name in payload:
                setattr(bundle.profile, field_name, payload[field_name])
        if payload.get("google_config_ref") is not None:
            bundle.profile.google_config_ref = payload["google_config_ref"]
        if payload.get("ai_api_key") is not None:
            bundle.secrets.ai_api_key = payload["ai_api_key"]
        if payload.get("github_token") is not None:
            bundle.secrets.github_token = payload["github_token"]
        if payload.get("vercel_token") is not None:
            bundle.secrets.vercel_token = payload["vercel_token"]
        self.services.user_store.save_bundle(bundle)
        self.services.memory_manager.record_action(
            "user_settings_saved",
            f"user={bundle.profile.telegram_user_id} provider={bundle.profile.ai_provider}",
        )
        await update.message.reply_text("Your settings were saved. Use /settings to review them.")
        return ConversationHandler.END

    async def tokens_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        await update.message.reply_text("Which token do you want to update? Reply with `ai`, `github`, or `vercel`.")
        return TOKEN_FIELD

    async def tokens_field(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        field = update.message.text.strip().lower()
        if field not in {"ai", "github", "vercel"}:
            await update.message.reply_text("Please reply with `ai`, `github`, or `vercel`.")
            return TOKEN_FIELD
        context.user_data["token_field"] = field
        await update.message.reply_text("Send the new token value, or reply `clear` to remove it.")
        return TOKEN_VALUE

    async def tokens_value(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        field = context.user_data.get("token_field")
        raw = update.message.text.strip()
        value = "" if raw.lower() == "clear" else raw
        secret_field = {"ai": "ai_api_key", "github": "github_token", "vercel": "vercel_token"}[field]
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        setattr(bundle.secrets, secret_field, value)
        self.services.user_store.save_bundle(bundle)
        await update.message.reply_text(f"Updated {field} token.")
        return ConversationHandler.END

    async def google_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        await update.message.reply_text(
            "Reply with enabled Google tools as comma-separated values from "
            f"{', '.join(SUPPORTED_GOOGLE_INTEGRATIONS)}, or `none`."
        )
        return GOOGLE_TOOLS

    async def google_tools(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        raw = update.message.text.strip().lower()
        if raw == "none":
            tools: list[str] = []
        else:
            tools = [item.strip() for item in raw.split(",") if item.strip()]
            if any(item not in SUPPORTED_GOOGLE_INTEGRATIONS for item in tools):
                await update.message.reply_text("Unsupported tool. Try again.")
                return GOOGLE_TOOLS
        context.user_data["google_tools"] = sorted(set(tools))
        await update.message.reply_text("Send your Google config reference, or reply `clear`.")
        return GOOGLE_REF

    async def google_ref(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        bundle = self.services.user_store.get_or_create_bundle(update.effective_user)
        bundle.profile.enabled_google_tools = context.user_data.get("google_tools", [])
        raw = update.message.text.strip()
        bundle.profile.google_config_ref = "" if raw.lower() == "clear" else raw
        self.services.user_store.save_bundle(bundle)
        await update.message.reply_text("Google settings updated.")
        return ConversationHandler.END

    async def cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        await update.message.reply_text("Cancelled.")
        return ConversationHandler.END
