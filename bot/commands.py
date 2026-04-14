from __future__ import annotations

from core.config import AppConfig
from jobs.pipeline import JobRecord
from services.user_settings_store import UserSettingsBundle


def build_help_text(app_name: str) -> str:
    return (
        f"{app_name} commands:\n"
        "/start - welcome and quick status\n"
        "/help - command list\n"
        "/upload - how to send a zip\n"
        "/status - latest job status\n"
        "/deploy - deploy the latest analyzed project\n"
        "/restore - show latest archived artifact references\n"
        "/cleanup - remove cached local archives for your jobs\n"
        "/memory - show compact project memory\n"
        "/config - show safe runtime config summary\n"
        "/bootstrap - explain admin bootstrap\n"
        "/connect - full per-user onboarding\n"
        "/settings - show your saved settings\n"
        "/providers - list supported AI providers\n"
        "/tokens - update one token\n"
        "/google - update Google tool settings"
    )


def build_settings_text(bundle: UserSettingsBundle) -> str:
    summary = bundle.masked_summary()
    return (
        "Your settings:\n"
        f"- provider: {summary['ai_provider']}\n"
        f"- default model: {summary['default_model']}\n"
        f"- fast model: {summary['fast_model']}\n"
        f"- fallback model: {summary['fallback_model']}\n"
        f"- google tools: {', '.join(summary['enabled_google_tools']) or 'none'}\n"
        f"- google config ref: {summary['google_config_ref']}\n"
        f"- auto deploy: {summary['auto_deploy']}\n"
        f"- auto cleanup: {summary['auto_cleanup']}\n"
        f"- AI key: {summary['ai_api_key']}\n"
        f"- GitHub token: {summary['github_token']}\n"
        f"- Vercel token: {summary['vercel_token']}"
    )


def build_providers_text(config: AppConfig, bundle: UserSettingsBundle) -> str:
    current = bundle.profile.ai_provider or config.ai.default_provider
    providers = ", ".join(config.ai.allowed_providers)
    return f"Supported AI providers: {providers}\nCurrent provider: {current}"


def build_job_status_text(job: JobRecord) -> str:
    return (
        f"Latest job: {job.job_id}\n"
        f"- status: {job.status}\n"
        f"- project: {job.project_slug}\n"
        f"- framework: {job.framework}\n"
        f"- package manager: {job.package_manager}\n"
        f"- project type: {job.project_type}\n"
        f"- Vercel fit: {job.vercel_compatibility}\n"
        f"- repo: {job.repo_url or 'not created yet'}\n"
        f"- deployment: {job.deployment_url or 'not deployed yet'}\n"
        f"- error: {job.last_error or 'none'}"
    )


def build_analysis_text(job: JobRecord) -> str:
    return (
        f"Analysis complete for `{job.project_slug}`.\n"
        f"- framework: {job.framework}\n"
        f"- package manager: {job.package_manager}\n"
        f"- project type: {job.project_type}\n"
        f"- Vercel fit: {job.vercel_compatibility}\n"
        f"- env vars: {', '.join(job.required_env_vars) or 'none detected'}\n"
        f"- missing config: {', '.join(job.missing_config_files) or 'none detected'}\n"
        f"- summary: {job.analysis_summary or 'No AI summary available.'}\n"
        "Send /deploy when you want me to push the latest analyzed project."
    )
