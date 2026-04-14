from __future__ import annotations


class GoogleGmailClient:
    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def status(self) -> str:
        return "enabled" if self.enabled else "disabled"

    def send_email(self, *args, **kwargs) -> None:
        raise NotImplementedError("Gmail integration is a stub in v1.")
