from __future__ import annotations

import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path


class WorkspaceError(RuntimeError):
    pass


@dataclass
class WorkspacePolicy:
    max_files: int = 2000
    max_uncompressed_bytes: int = 256 * 1024 * 1024


class WorkspaceManager:
    def __init__(self, temp_root: Path, policy: WorkspacePolicy | None = None):
        self.temp_root = temp_root
        self.temp_root.mkdir(parents=True, exist_ok=True)
        self.policy = policy or WorkspacePolicy()

    def create_workspace(self, job_id: str) -> Path:
        path = self.temp_root / job_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def cleanup_workspace(self, workspace_path: Path) -> None:
        if workspace_path.exists():
            shutil.rmtree(workspace_path, ignore_errors=True)

    def safe_extract_zip(self, archive_path: Path, workspace_path: Path) -> list[Path]:
        extracted: list[Path] = []
        total_uncompressed = 0
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            if len(members) > self.policy.max_files:
                raise WorkspaceError("Archive contains too many files for this MVP.")
            for member in members:
                target_path = (workspace_path / member.filename).resolve()
                if not str(target_path).startswith(str(workspace_path.resolve())):
                    raise WorkspaceError("Archive contains unsafe paths and was rejected.")
                total_uncompressed += member.file_size
                if total_uncompressed > self.policy.max_uncompressed_bytes:
                    raise WorkspaceError("Archive exceeds the safe extraction size limit.")
            archive.extractall(workspace_path)
            for member in members:
                extracted.append(workspace_path / member.filename)
        return extracted

    def list_files(self, workspace_path: Path, limit: int = 300) -> list[Path]:
        files = [path for path in workspace_path.rglob("*") if path.is_file()]
        files.sort()
        return files[:limit]

    def detect_project_root(self, workspace_path: Path) -> Path:
        entries = [path for path in workspace_path.iterdir()]
        directories = [path for path in entries if path.is_dir()]
        files = [path for path in entries if path.is_file()]
        if len(directories) == 1 and not files:
            return directories[0]
        return workspace_path
