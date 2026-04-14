from __future__ import annotations

import asyncio
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from core.config import AppConfig
from integrations.ai_client import AIClientConfig, AIClientError, build_ai_client
from integrations.drive_client import DriveClientError, GoogleDriveClient
from integrations.github_client import GitHubClient, GitHubClientError
from integrations.vercel_client import VercelClient, VercelClientError
from jobs.cleanup import remove_path
from services.memory_manager import MemoryManager
from services.project_detector import DetectionReport, ProjectDetector
from services.user_settings_store import UserSettingsBundle
from services.workspace import WorkspaceError, WorkspaceManager


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned or "project"


@dataclass
class JobRecord:
    job_id: str
    user_id: int
    username: str
    project_slug: str
    original_filename: str
    status: str = "created"
    local_archive_path: str = ""
    drive_archive_file_id: str = ""
    drive_archive_url: str = ""
    analysis_report_path: str = ""
    analysis_report_drive_url: str = ""
    repo_name: str = ""
    repo_url: str = ""
    deployment_id: str = ""
    deployment_url: str = ""
    framework: str = "unknown"
    package_manager: str = "unknown"
    project_type: str = "unknown"
    vercel_compatibility: str = "unknown"
    required_env_vars: list[str] = field(default_factory=list)
    missing_config_files: list[str] = field(default_factory=list)
    analysis_summary: str = ""
    deployment_summary: str = ""
    last_error: str = ""
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class JobPipeline:
    def __init__(
        self,
        config: AppConfig,
        memory_manager: MemoryManager,
        workspace_manager: WorkspaceManager,
        detector: ProjectDetector,
        drive_client: GoogleDriveClient,
        github_client: GitHubClient,
        vercel_client: VercelClient,
    ):
        self.config = config
        self.memory_manager = memory_manager
        self.workspace_manager = workspace_manager
        self.detector = detector
        self.drive_client = drive_client
        self.github_client = github_client
        self.vercel_client = vercel_client
        self.prompt_path = self.config.root_dir / "prompts" / "project_analysis_prompt.txt"
        self.config.jobs_root_path.mkdir(parents=True, exist_ok=True)

    def create_job(self, user_id: int, username: str, original_filename: str) -> JobRecord:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        project_slug = slugify(Path(original_filename).stem)
        job_id = f"{user_id}-{timestamp}-{project_slug}"
        record = JobRecord(
            job_id=job_id,
            user_id=user_id,
            username=username or str(user_id),
            project_slug=project_slug,
            original_filename=original_filename,
        )
        self._save_job(record)
        self._write_latest_pointer(user_id, job_id)
        self.memory_manager.record_action("job_created", f"user={user_id} job={job_id}")
        return record

    def archive_destination(self, job_id: str, original_filename: str) -> Path:
        return self._job_dir(job_id) / "original" / original_filename

    def get_latest_job(self, user_id: int) -> JobRecord | None:
        pointer = self.config.jobs_root_path / f"latest-{user_id}.txt"
        if not pointer.exists():
            return None
        job_id = pointer.read_text(encoding="utf-8").strip()
        if not job_id:
            return None
        return self.load_job(job_id)

    def load_job(self, job_id: str) -> JobRecord:
        payload = json.loads(self._job_json_path(job_id).read_text(encoding="utf-8"))
        return JobRecord(**payload)

    def analyze_job(self, job_id: str, archive_path: Path, bundle: UserSettingsBundle) -> JobRecord:
        job = self.load_job(job_id)
        workspace = self.workspace_manager.create_workspace(job.job_id)
        user_key = bundle.profile.username or str(bundle.profile.telegram_user_id)
        job.local_archive_path = str(archive_path)
        job.status = "analyzing"
        self._save_job(job)
        try:
            drive_artifact = self.drive_client.archive_original_zip(archive_path, user_key, job.project_slug)
            if drive_artifact:
                job.drive_archive_file_id = drive_artifact.file_id
                job.drive_archive_url = drive_artifact.web_link
        except DriveClientError as exc:
            job.last_error = str(exc)

        try:
            self.workspace_manager.safe_extract_zip(archive_path, workspace)
            project_root = self.workspace_manager.detect_project_root(workspace)
            detection = self.detector.detect(project_root, job.project_slug)
            detection.ai_summary = self._build_ai_summary(detection, bundle)
            report_path = self._write_analysis_report(job, detection)
            job.analysis_report_path = str(report_path)
            job.framework = detection.framework
            job.package_manager = detection.package_manager
            job.project_type = detection.project_type
            job.vercel_compatibility = detection.vercel_compatibility
            job.required_env_vars = detection.required_env_vars
            job.missing_config_files = detection.missing_config_files
            job.analysis_summary = detection.ai_summary
            job.status = "analyzed"
            try:
                report_artifact = self.drive_client.upload_report(report_path, user_key, job.project_slug)
                if report_artifact:
                    job.analysis_report_drive_url = report_artifact.web_link
            except DriveClientError as exc:
                job.last_error = str(exc)
            self.memory_manager.record_project(
                f"user={job.user_id} project={job.project_slug} archive={job.local_archive_path} "
                f"framework={job.framework} repo={job.repo_url or 'none'} deploy={job.deployment_url or 'none'}"
            )
            self.memory_manager.update_summary(
                {
                    "recent_project": job.project_slug,
                    "recent_repo_url": job.repo_url or "none",
                    "recent_deployment_url": job.deployment_url or "none",
                    "recent_failure": job.last_error or "none",
                }
            )
        except (WorkspaceError, OSError, ValueError) as exc:
            job.status = "analysis_failed"
            job.last_error = str(exc)
            self.memory_manager.record_action("analysis_failed", f"job={job.job_id} detail={job.last_error}")
        finally:
            self.workspace_manager.cleanup_workspace(workspace)
            job.updated_at = utc_now()
            self._save_job(job)
        return job

    def deploy_latest_job(self, user_id: int, bundle: UserSettingsBundle) -> JobRecord:
        job = self.get_latest_job(user_id)
        if job is None:
            raise RuntimeError("No job found for this user.")
        archive_path = Path(job.local_archive_path)
        if not archive_path.exists():
            raise RuntimeError("Original archive is missing from the local job cache.")

        github_token = self._pick_secret(
            bundle.secrets.github_token,
            self.config.admin_github_token(),
        )
        if not github_token:
            job.status = "awaiting_github_token"
            job.last_error = "Missing GitHub token."
            self._save_job(job)
            return job

        vercel_token = self._pick_secret(
            bundle.secrets.vercel_token,
            self.config.admin_vercel_token(),
        )
        workspace = self.workspace_manager.create_workspace(f"{job.job_id}-deploy")
        job.status = "deploying"
        self._save_job(job)
        try:
            self.workspace_manager.safe_extract_zip(archive_path, workspace)
            project_root = self.workspace_manager.detect_project_root(workspace)
            repo_name = job.repo_name or job.project_slug
            repo = self.github_client.create_or_get_repo(
                github_token,
                repo_name,
                private=self.config.github.default_repo_private,
                description=f"Imported by {self.config.app.name}",
            )
            self.github_client.push_directory(project_root, github_token, repo["clone_url"])
            job.repo_name = repo_name
            job.repo_url = repo.get("html_url", repo["clone_url"])
            if vercel_token:
                deployment = self.vercel_client.create_deployment_from_repo(
                    vercel_token,
                    repo["clone_url"],
                    project_name=job.project_slug,
                    framework=job.framework,
                )
                job.deployment_id = deployment.get("id", "")
                final = self.vercel_client.wait_for_completion(
                    vercel_token,
                    job.deployment_id,
                    attempts=self.config.vercel.poll_attempts,
                    interval_seconds=self.config.vercel.poll_interval_seconds,
                )
                raw_url = final.get("url") or deployment.get("url") or ""
                job.deployment_url = f"https://{raw_url}" if raw_url and not raw_url.startswith("http") else raw_url
                state = final.get("readyState") or final.get("state") or "unknown"
                job.deployment_summary = f"Vercel state: {state}"
                if state == "ERROR":
                    job.status = "deployment_failed"
                    job.last_error = self._build_failure_summary(final, bundle)
                else:
                    job.status = "deployed"
            else:
                job.status = "repo_pushed"
                job.deployment_summary = "GitHub push complete. No Vercel token is configured."
            self._write_deploy_report(job)
            self.memory_manager.record_action(
                "deploy_complete",
                f"job={job.job_id} repo={job.repo_url or 'none'} deploy={job.deployment_url or 'none'}",
            )
            self.memory_manager.update_summary(
                {
                    "recent_project": job.project_slug,
                    "recent_repo_url": job.repo_url or "none",
                    "recent_deployment_url": job.deployment_url or "none",
                    "recent_failure": job.last_error or "none",
                }
            )
        except (WorkspaceError, GitHubClientError, VercelClientError, OSError, RuntimeError) as exc:
            job.status = "deployment_failed"
            job.last_error = str(exc)
            self.memory_manager.record_action("deployment_failed", f"job={job.job_id} detail={job.last_error}")
        finally:
            self.workspace_manager.cleanup_workspace(workspace)
            if bundle.profile.auto_cleanup and job.drive_archive_file_id:
                remove_path(Path(job.local_archive_path))
                job.local_archive_path = ""
            job.updated_at = utc_now()
            self._save_job(job)
        return job

    def cleanup_user_cache(self, user_id: int) -> int:
        removed = 0
        for job_file in self.config.jobs_root_path.glob("*/job.json"):
            payload = json.loads(job_file.read_text(encoding="utf-8"))
            if payload.get("user_id") != user_id:
                continue
            archive_path = payload.get("local_archive_path", "")
            if archive_path:
                remove_path(Path(archive_path))
                removed += 1
                payload["local_archive_path"] = ""
                job_file.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return removed

    def _pick_secret(self, user_value: str, admin_value: str) -> str:
        if user_value:
            return user_value
        if self.config.security.allow_admin_token_fallback:
            return admin_value
        return ""

    def _build_ai_summary(self, detection: DetectionReport, bundle: UserSettingsBundle) -> str:
        config = self._ai_client_config(bundle)
        client = build_ai_client(config)
        try:
            return asyncio.run(client.summarize_detection(detection.to_dict(), self.prompt_path))
        except (AIClientError, RuntimeError):
            return (
                f"{detection.framework} project, {detection.project_type}, "
                f"Vercel fit {detection.vercel_compatibility}."
            )

    def _build_failure_summary(self, failure_payload: dict[str, Any], bundle: UserSettingsBundle) -> str:
        config = self._ai_client_config(bundle)
        client = build_ai_client(config)
        raw = json.dumps(failure_payload, indent=2)[:4000]
        try:
            return asyncio.run(client.explain_failure(raw))
        except (AIClientError, RuntimeError):
            return raw

    def _ai_client_config(self, bundle: UserSettingsBundle) -> AIClientConfig | None:
        provider = bundle.profile.ai_provider or self.config.ai.default_provider
        api_key = self._pick_secret(bundle.secrets.ai_api_key, self.config.admin_ai_api_key())
        if not api_key:
            return None
        return AIClientConfig(
            provider=provider,
            api_key=api_key,
            default_model=bundle.profile.default_model or self.config.ai.default_model,
            fast_model=bundle.profile.fast_model or self.config.ai.fast_model,
            fallback_model=bundle.profile.fallback_model or self.config.ai.fallback_model,
        )

    def _write_analysis_report(self, job: JobRecord, detection: DetectionReport) -> Path:
        path = self._job_dir(job.job_id) / "analysis_report.txt"
        lines = [
            f"job_id: {job.job_id}",
            f"project_slug: {job.project_slug}",
            f"framework: {detection.framework}",
            f"package_manager: {detection.package_manager}",
            f"project_type: {detection.project_type}",
            f"vercel_compatibility: {detection.vercel_compatibility}",
            f"required_env_vars: {', '.join(detection.required_env_vars) or 'none'}",
            f"missing_config_files: {', '.join(detection.missing_config_files) or 'none'}",
            f"evidence: {', '.join(detection.evidence) or 'none'}",
            "",
            "summary:",
            detection.ai_summary or "No AI summary available.",
        ]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def _write_deploy_report(self, job: JobRecord) -> Path:
        path = self._job_dir(job.job_id) / "deploy_report.txt"
        lines = [
            f"job_id: {job.job_id}",
            f"status: {job.status}",
            f"repo_url: {job.repo_url or 'none'}",
            f"deployment_url: {job.deployment_url or 'none'}",
            f"summary: {job.deployment_summary or 'none'}",
            f"last_error: {job.last_error or 'none'}",
        ]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if self.drive_client.enabled():
            user_key = job.username or str(job.user_id)
            try:
                self.drive_client.upload_report(path, user_key, job.project_slug)
            except DriveClientError:
                pass
        return path

    def _save_job(self, job: JobRecord) -> None:
        job.updated_at = utc_now()
        path = self._job_json_path(job.job_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", delete=False, dir=str(path.parent), encoding="utf-8") as handle:
            json.dump(job.to_dict(), handle, indent=2, sort_keys=True)
            handle.write("\n")
            temp_path = Path(handle.name)
        temp_path.replace(path)

    def _job_dir(self, job_id: str) -> Path:
        return self.config.jobs_root_path / job_id

    def _job_json_path(self, job_id: str) -> Path:
        return self._job_dir(job_id) / "job.json"

    def _write_latest_pointer(self, user_id: int, job_id: str) -> None:
        pointer = self.config.jobs_root_path / f"latest-{user_id}.txt"
        pointer.write_text(job_id, encoding="utf-8")
