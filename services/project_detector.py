from __future__ import annotations

import json
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

ENV_PATTERNS = (
    re.compile(r"process\.env\.([A-Z0-9_]+)"),
    re.compile(r"import\.meta\.env\.([A-Z0-9_]+)"),
    re.compile(r"os\.getenv\([\"']([A-Z0-9_]+)[\"']\)"),
    re.compile(r"os\.environ\[[\"']([A-Z0-9_]+)[\"']\]"),
)


@dataclass
class DetectionReport:
    project_slug: str
    framework: str = "unknown"
    package_manager: str = "unknown"
    project_type: str = "unknown"
    vercel_compatibility: str = "unknown"
    required_env_vars: list[str] = field(default_factory=list)
    missing_config_files: list[str] = field(default_factory=list)
    detected_languages: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    ai_summary: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class ProjectDetector:
    def detect(self, workspace_path: Path, project_slug: str) -> DetectionReport:
        report = DetectionReport(project_slug=project_slug)
        package_json = workspace_path / "package.json"
        pyproject = workspace_path / "pyproject.toml"
        requirements = workspace_path / "requirements.txt"

        if package_json.exists():
            report.detected_languages.append("javascript")
            self._inspect_package_json(package_json, report)
        if requirements.exists() or pyproject.exists():
            report.detected_languages.append("python")
            self._inspect_python_files(workspace_path, report)

        if (workspace_path / "pnpm-lock.yaml").exists():
            report.package_manager = "pnpm"
            report.evidence.append("Found pnpm-lock.yaml")
        elif (workspace_path / "yarn.lock").exists():
            report.package_manager = "yarn"
            report.evidence.append("Found yarn.lock")
        elif (workspace_path / "package-lock.json").exists():
            report.package_manager = "npm"
            report.evidence.append("Found package-lock.json")
        elif (workspace_path / "bun.lockb").exists():
            report.package_manager = "bun"
            report.evidence.append("Found bun.lockb")

        if pyproject.exists() and report.package_manager == "unknown":
            report.package_manager = "pip"
            self._inspect_pyproject(pyproject, report)
        elif requirements.exists() and report.package_manager == "unknown":
            report.package_manager = "pip"
            report.evidence.append("Found requirements.txt")

        report.required_env_vars = sorted(self._scan_env_vars(workspace_path))
        report.missing_config_files = self._detect_missing_configs(workspace_path, report)
        if report.framework == "unknown" and package_json.exists():
            report.framework = "node"
        if report.framework == "unknown" and (requirements.exists() or pyproject.exists()):
            report.framework = "python"
        if report.project_type == "unknown":
            report.project_type = self._classify_project_type(report)
        if report.vercel_compatibility == "unknown":
            report.vercel_compatibility = self._classify_vercel_fit(report)
        return report

    def _inspect_package_json(self, package_json: Path, report: DetectionReport) -> None:
        data = json.loads(package_json.read_text(encoding="utf-8"))
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        scripts = data.get("scripts", {})
        names = workspace_file_names(package_json.parent)
        if "next" in deps:
            report.framework = "nextjs"
            report.project_type = "frontend"
            report.vercel_compatibility = "high"
            report.evidence.append("package.json depends on next")
        elif "vite" in deps:
            report.framework = "vite"
            report.project_type = "frontend"
            report.vercel_compatibility = "high"
            report.evidence.append("package.json depends on vite")
        elif "react" in deps:
            report.framework = "react"
            report.project_type = "frontend"
            report.vercel_compatibility = "high"
            report.evidence.append("package.json depends on react")
        elif "express" in deps:
            report.framework = "express"
            report.project_type = "backend"
            report.vercel_compatibility = "medium"
            report.evidence.append("package.json depends on express")
        if "dev" in scripts and "api" in names:
            report.project_type = "full-stack"

    def _inspect_python_files(self, workspace_path: Path, report: DetectionReport) -> None:
        if (workspace_path / "manage.py").exists():
            report.framework = "django"
            report.project_type = "backend"
            report.vercel_compatibility = "low"
            report.evidence.append("Found manage.py")
        elif (workspace_path / "app.py").exists() or (workspace_path / "main.py").exists():
            report.framework = "python"
            report.project_type = "backend"
            report.vercel_compatibility = "medium"
            report.evidence.append("Found a Python entrypoint")

    def _inspect_pyproject(self, pyproject_path: Path, report: DetectionReport) -> None:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        dependencies = " ".join(
            str(item) for item in data.get("project", {}).get("dependencies", [])
        ).lower()
        if "fastapi" in dependencies:
            report.framework = "fastapi"
            report.project_type = "backend"
            report.vercel_compatibility = "medium"
            report.evidence.append("pyproject.toml lists fastapi")

    def _scan_env_vars(self, workspace_path: Path) -> set[str]:
        found: set[str] = set()
        allowed = {".py", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs"}
        for file_path in workspace_path.rglob("*"):
            if not file_path.is_file() or file_path.suffix.lower() not in allowed:
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for pattern in ENV_PATTERNS:
                found.update(pattern.findall(content))
        return found

    def _detect_missing_configs(self, workspace_path: Path, report: DetectionReport) -> list[str]:
        missing: list[str] = []
        names = workspace_file_names(workspace_path)
        if "package.json" in names and not any(lock in names for lock in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb")):
            missing.append("No JavaScript lockfile detected")
        if report.framework in {"nextjs", "react", "vite"} and ".gitignore" not in names:
            missing.append("Missing .gitignore")
        if report.framework == "python" and "requirements.txt" not in names and "pyproject.toml" not in names:
            missing.append("Missing requirements.txt or pyproject.toml")
        return missing

    def _classify_project_type(self, report: DetectionReport) -> str:
        languages = set(report.detected_languages)
        if {"javascript", "python"} <= languages:
            return "full-stack"
        if "javascript" in languages:
            return "frontend"
        if "python" in languages:
            return "backend"
        return "unknown"

    def _classify_vercel_fit(self, report: DetectionReport) -> str:
        if report.framework in {"nextjs", "react", "vite"}:
            return "high"
        if report.framework in {"express", "fastapi", "python"}:
            return "medium"
        return "low"


def workspace_file_names(workspace_path: Path) -> set[str]:
    return {path.name for path in workspace_path.iterdir() if path.exists()}
