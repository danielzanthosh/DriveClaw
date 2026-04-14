from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.config import AppConfig

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"


class DriveClientError(RuntimeError):
    pass


@dataclass
class DriveArtifact:
    file_id: str
    web_link: str


class GoogleDriveClient:
    def __init__(self, config: AppConfig):
        self.config = config

    def enabled(self) -> bool:
        return "drive" in self.config.google.enabled_integrations

    def _build_service(self):
        try:
            from google.oauth2 import service_account
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise DriveClientError("Google Drive dependencies are not installed.") from exc

        credentials_path = self.config.google_credentials_path
        if not credentials_path.exists():
            raise DriveClientError(f"Google credentials file not found: {credentials_path}")

        raw = credentials_path.read_text(encoding="utf-8")
        if "\"type\": \"service_account\"" in raw:
            creds = service_account.Credentials.from_service_account_file(
                str(credentials_path),
                scopes=[DRIVE_SCOPE],
            )
        else:
            creds = Credentials.from_authorized_user_file(str(credentials_path), scopes=[DRIVE_SCOPE])
        return build("drive", "v3", credentials=creds, cache_discovery=False)

    def ensure_folder(self, name: str, parent_id: str | None = None) -> str:
        service = self._build_service()
        query = [
            "mimeType = 'application/vnd.google-apps.folder'",
            f"name = '{name.replace(\"'\", \"\\\\'\")}'",
            "trashed = false",
        ]
        if parent_id:
            query.append(f"'{parent_id}' in parents")
        result = service.files().list(
            q=" and ".join(query),
            spaces="drive",
            fields="files(id, name)",
            pageSize=1,
        ).execute()
        files = result.get("files", [])
        if files:
            return files[0]["id"]
        metadata: dict[str, Any] = {
            "name": name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        if parent_id:
            metadata["parents"] = [parent_id]
        created = service.files().create(body=metadata, fields="id").execute()
        return created["id"]

    def _ensure_project_folders(self, user_key: str, project_slug: str) -> dict[str, str]:
        root_id = self.ensure_folder(self.config.google.root_folder_name)
        users_id = self.ensure_folder("users", root_id)
        user_id = self.ensure_folder(user_key, users_id)
        project_id = self.ensure_folder(project_slug, user_id)
        return {
            "project": project_id,
            "original": self.ensure_folder("original", project_id),
            "processed": self.ensure_folder("processed", project_id),
            "reports": self.ensure_folder("reports", project_id),
        }

    def upload_file(self, local_path: Path, parent_id: str, content_type: str = "application/octet-stream") -> DriveArtifact:
        try:
            from googleapiclient.http import MediaFileUpload
        except ImportError as exc:
            raise DriveClientError("Google Drive dependencies are not installed.") from exc
        service = self._build_service()
        media = MediaFileUpload(str(local_path), mimetype=content_type, resumable=False)
        created = service.files().create(
            body={"name": local_path.name, "parents": [parent_id]},
            media_body=media,
            fields="id, webViewLink",
        ).execute()
        return DriveArtifact(file_id=created["id"], web_link=created.get("webViewLink", ""))

    def upload_text(self, name: str, content: str, parent_id: str) -> DriveArtifact:
        temp_path = self.config.reports_root_path / name
        temp_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path.write_text(content, encoding="utf-8")
        return self.upload_file(temp_path, parent_id, content_type="text/plain")

    def archive_original_zip(self, local_path: Path, user_key: str, project_slug: str) -> DriveArtifact | None:
        if not self.enabled():
            return None
        folders = self._ensure_project_folders(user_key, project_slug)
        return self.upload_file(local_path, folders["original"], content_type="application/zip")

    def upload_report(self, local_path: Path, user_key: str, project_slug: str) -> DriveArtifact | None:
        if not self.enabled():
            return None
        folders = self._ensure_project_folders(user_key, project_slug)
        return self.upload_file(local_path, folders["reports"], content_type="text/plain")
