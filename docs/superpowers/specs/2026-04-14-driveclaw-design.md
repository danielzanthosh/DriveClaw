# DriveClaw MVP Design

## A. Architecture Overview

DriveClaw is a Telegram-only orchestration bot built for a very small server. The runtime separates owner bootstrap configuration from per-user credentials, keeps Google Drive as the archive system of record, treats GitHub as the long-term code home, and uses short-lived local workspaces only for safe extraction, inspection, Git preparation, and deployment packaging.

The core flow is:

1. Admin runs terminal bootstrap and saves shared runtime config plus optional shared service credentials.
2. A Telegram user runs `/connect` and stores their own provider tokens and preferences in an isolated per-user directory.
3. The user uploads a `.zip`.
4. DriveClaw downloads the archive, uploads the original to Google Drive, safely extracts to a temp workspace, analyzes structure without executing code, writes a compact report, cleans the temp workspace, and waits for explicit deploy approval.
5. On `/deploy`, DriveClaw rehydrates a fresh temp workspace from the saved archive, creates or updates a GitHub repo, pushes code, optionally deploys to Vercel, stores report artifacts, updates memory, and cleans the temp workspace again.

## B. Folder Tree

```text
bot/
core/
integrations/
jobs/
memory/
prompts/
services/
temp/
tests/
data/
docs/superpowers/specs/
main.py
README.md
.env.example
pyproject.toml
```

## C. Config Design

- `config.toml`: non-secret owner settings, enabled Google integrations, runtime paths, model defaults, and behavior flags.
- `.env`: owner/shared secret values only.
- `data/users/{telegram_user_id}/profile.json`: non-secret per-user configuration.
- `data/users/{telegram_user_id}/secrets.json`: per-user API tokens, separated from profile data.

This keeps admin config and user config isolated and makes the secret backend swappable later.

## D. Bootstrap Flow Design

Owner bootstrap runs in the terminal through `driveclaw bootstrap` or `python main.py --bootstrap`. It asks for app naming, Telegram token, default AI provider and models, Google integration toggles, Google credential paths, GitHub and Vercel tokens, storage roots, and cleanup defaults. It prints a summary, writes config files, and ensures the memory file exists.

Telegram user onboarding runs through `/connect` and captures only that user’s credentials and preferences.

## E. Memory File Design

`memory/project_memory.txt` keeps one compact live summary at the top and append-only operational sections below it:

- `CURRENT SUMMARY`
- `RECENT DECISIONS`
- `PROJECT RECORDS`
- `ACTION LOG`

Entries stay short and timestamped. The summary gets refreshed in place, while logs are appended and lightly pruned.

## F. Implementation Plan

1. Build config, bootstrap, and memory primitives first.
2. Add isolated per-user profile and secret storage.
3. Add safe archive handling and heuristic project detection.
4. Add Telegram command and onboarding scaffolds.
5. Add Google Drive, GitHub, Vercel, and AI integration clients with bounded interfaces.
6. Add the job pipeline that glues upload, analysis, deploy, reporting, and cleanup together.
7. Finish with docs, examples, and light tests.
