from __future__ import annotations


class GoogleSheetsClient:
    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def status(self) -> str:
        return "enabled" if self.enabled else "disabled"

    def create_sheet(self, *args, **kwargs) -> None:
        raise NotImplementedError("Sheets integration is a stub in v1.")
