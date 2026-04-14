from __future__ import annotations


class GoogleCalendarClient:
    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def status(self) -> str:
        return "enabled" if self.enabled else "disabled"

    def create_event(self, *args, **kwargs) -> None:
        raise NotImplementedError("Calendar integration is a stub in v1.")
