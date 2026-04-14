from __future__ import annotations


class GoogleDocsClient:
    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def status(self) -> str:
        return "enabled" if self.enabled else "disabled"

    def create_doc(self, *args, **kwargs) -> None:
        raise NotImplementedError("Docs integration is a stub in v1.")
