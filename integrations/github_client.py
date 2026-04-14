from __future__ import annotations

import os
import subprocess
from pathlib import Path
from urllib.parse import quote

import httpx


class GitHubClientError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, timeout_seconds: int = 30):
        self.timeout_seconds = timeout_seconds

    def _headers(self, token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def current_user(self, token: str) -> dict:
        response = httpx.get(
            "https://api.github.com/user",
            headers=self._headers(token),
            timeout=self.timeout_seconds,
        )
        if response.status_code >= 400:
            raise GitHubClientError(f"GitHub user lookup failed: {response.status_code} {response.text[:400]}")
        return response.json()

    def create_or_get_repo(self, token: str, repo_name: str, private: bool = True, description: str = "") -> dict:
        owner = self.current_user(token)["login"]
        existing = httpx.get(
            f"https://api.github.com/repos/{owner}/{repo_name}",
            headers=self._headers(token),
            timeout=self.timeout_seconds,
        )
        if existing.status_code == 200:
            return existing.json()
        payload = {"name": repo_name, "private": private, "description": description}
        response = httpx.post(
            "https://api.github.com/user/repos",
            headers=self._headers(token),
            json=payload,
            timeout=self.timeout_seconds,
        )
        if response.status_code >= 400:
            raise GitHubClientError(f"GitHub repo creation failed: {response.status_code} {response.text[:500]}")
        return response.json()

    def push_directory(
        self,
        directory: Path,
        token: str,
        clone_url: str,
        branch: str = "main",
        commit_message: str = "Import project via DriveClaw",
    ) -> None:
        auth_url = clone_url.replace("https://", f"https://x-access-token:{quote(token, safe='')}@")
        self._run_git(["git", "init", "--initial-branch", branch], directory)
        self._run_git(["git", "config", "user.name", "DriveClaw"], directory)
        self._run_git(["git", "config", "user.email", "noreply@driveclaw.local"], directory)
        self._run_git(["git", "add", "."], directory)
        status = self._run_git(["git", "status", "--porcelain"], directory, capture_output=True)
        if status.strip():
            self._run_git(["git", "commit", "-m", commit_message], directory)
        remotes = self._run_git(["git", "remote"], directory, capture_output=True)
        if "origin" in remotes.splitlines():
            self._run_git(["git", "remote", "remove", "origin"], directory)
        self._run_git(["git", "remote", "add", "origin", auth_url], directory)
        self._run_git(["git", "push", "-u", "origin", branch], directory)

    def _run_git(self, command: list[str], directory: Path, capture_output: bool = False) -> str:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        result = subprocess.run(
            command,
            cwd=directory,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise GitHubClientError(result.stderr.strip() or result.stdout.strip() or "git command failed")
        return result.stdout.strip()
