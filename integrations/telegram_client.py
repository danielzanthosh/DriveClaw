from __future__ import annotations

from pathlib import Path

from telegram import Bot, Document


def is_supported_archive(document: Document | None) -> bool:
    if document is None or not document.file_name:
        return False
    return document.file_name.lower().endswith(".zip")


async def download_document(bot: Bot, document: Document, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    telegram_file = await bot.get_file(document.file_id)
    await telegram_file.download_to_drive(custom_path=str(destination))
    return destination
