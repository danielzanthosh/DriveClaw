from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from services.project_detector import ProjectDetector


class ProjectDetectorTests(unittest.TestCase):
    def test_detects_vite_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "package.json").write_text(
                json.dumps(
                    {
                        "dependencies": {"react": "^18.0.0", "vite": "^5.0.0"},
                        "scripts": {"dev": "vite"},
                    }
                ),
                encoding="utf-8",
            )
            (root / "package-lock.json").write_text("{}", encoding="utf-8")
            report = ProjectDetector().detect(root, "demo")
            self.assertEqual(report.framework, "vite")
            self.assertEqual(report.package_manager, "npm")
            self.assertEqual(report.vercel_compatibility, "high")


if __name__ == "__main__":
    unittest.main()
