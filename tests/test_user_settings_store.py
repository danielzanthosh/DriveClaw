from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from telegram import User

from services.user_settings_store import FileUserSettingsStore


class UserSettingsStoreTests(unittest.TestCase):
    def test_user_data_stays_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = FileUserSettingsStore(Path(temp_dir))
            alice = User(id=1, first_name="Alice", is_bot=False, username="alice")
            bob = User(id=2, first_name="Bob", is_bot=False, username="bob")
            alice_bundle = store.get_or_create_bundle(alice)
            bob_bundle = store.get_or_create_bundle(bob)
            alice_bundle.secrets.github_token = "alice-token"
            bob_bundle.secrets.github_token = "bob-token"
            store.save_bundle(alice_bundle)
            store.save_bundle(bob_bundle)
            self.assertEqual(store.load_bundle(1).secrets.github_token, "alice-token")
            self.assertEqual(store.load_bundle(2).secrets.github_token, "bob-token")


if __name__ == "__main__":
    unittest.main()
