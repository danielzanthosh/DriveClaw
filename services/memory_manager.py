from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SUMMARY_HEADER = "CURRENT SUMMARY"
DECISIONS_HEADER = "RECENT DECISIONS"
PROJECTS_HEADER = "PROJECT RECORDS"
ACTIONS_HEADER = "ACTION LOG"
SECTION_HEADERS = (
    SUMMARY_HEADER,
    DECISIONS_HEADER,
    PROJECTS_HEADER,
    ACTIONS_HEADER,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class MemoryManager:
    path: Path

    def ensure_file(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            return
        sections = {
            SUMMARY_HEADER: [
                f"updated_at: {utc_now()}",
                "app_name: DriveClaw",
                "default_provider: stub",
                "default_models: stub-main | stub-fast | stub-fallback",
                "enabled_google_integrations: drive",
                "recent_project: none",
                "recent_repo_url: none",
                "recent_deployment_url: none",
                "recent_failure: none",
            ],
            DECISIONS_HEADER: [f"{utc_now()} | bootstrap | memory file initialized"],
            PROJECTS_HEADER: [f"{utc_now()} | system | no projects recorded yet"],
            ACTIONS_HEADER: [f"{utc_now()} | system | memory file created"],
        }
        self._write_sections(sections)

    def _read_sections(self) -> dict[str, list[str]]:
        self.ensure_file()
        sections = {header: [] for header in SECTION_HEADERS}
        current_header = SUMMARY_HEADER
        for raw_line in self.path.read_text(encoding="utf-8").splitlines():
            line = raw_line.rstrip()
            if line.startswith("=== ") and line.endswith(" ==="):
                header = line[4:-4].strip()
                if header in sections:
                    current_header = header
                continue
            if line:
                sections[current_header].append(line)
        return sections

    def _write_sections(self, sections: dict[str, list[str]]) -> None:
        lines: list[str] = []
        for header in SECTION_HEADERS:
            lines.append(f"=== {header} ===")
            lines.extend(sections.get(header, []))
            lines.append("")
        self.path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    def update_summary(self, summary: dict[str, str]) -> None:
        sections = self._read_sections()
        ordered_keys = [
            "updated_at",
            "app_name",
            "default_provider",
            "default_models",
            "enabled_google_integrations",
            "recent_project",
            "recent_repo_url",
            "recent_deployment_url",
            "recent_failure",
            "user_preferences",
        ]
        lines: list[str] = []
        payload = {"updated_at": utc_now(), **summary}
        for key in ordered_keys:
            if key in payload:
                lines.append(f"{key}: {payload[key]}")
        for key, value in payload.items():
            if key not in ordered_keys:
                lines.append(f"{key}: {value}")
        sections[SUMMARY_HEADER] = lines
        self._write_sections(sections)

    def append_decision(self, decision: str) -> None:
        sections = self._read_sections()
        sections[DECISIONS_HEADER].append(f"{utc_now()} | {decision}")
        self._write_sections(sections)

    def record_project(self, entry: str) -> None:
        sections = self._read_sections()
        sections[PROJECTS_HEADER].append(f"{utc_now()} | {entry}")
        self._write_sections(sections)

    def record_action(self, action: str, detail: str) -> None:
        sections = self._read_sections()
        sections[ACTIONS_HEADER].append(f"{utc_now()} | {action} | {detail}")
        self._write_sections(sections)

    def prune_action_log(self, max_entries: int = 200) -> None:
        sections = self._read_sections()
        if len(sections[ACTIONS_HEADER]) > max_entries:
            sections[ACTIONS_HEADER] = sections[ACTIONS_HEADER][-max_entries:]
            self._write_sections(sections)

    def summary_text(self) -> str:
        sections = self._read_sections()
        lines = [f"=== {SUMMARY_HEADER} ===", *sections[SUMMARY_HEADER]]
        return "\n".join(lines)
