from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services.memory_manager import MemoryManager


class MemoryManagerTests(unittest.TestCase):
    def test_summary_and_append(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "memory.txt"
            manager = MemoryManager(path)
            manager.ensure_file()
            manager.update_summary({"app_name": "DriveClaw Test", "recent_project": "demo"})
            manager.record_action("test", "memory updated")
            text = path.read_text(encoding="utf-8")
            self.assertIn("DriveClaw Test", text)
            self.assertIn("recent_project: demo", text)
            self.assertIn("memory updated", text)


if __name__ == "__main__":
    unittest.main()
