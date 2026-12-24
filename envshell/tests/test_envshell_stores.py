"""Regression tests for settings storage; use python -B -m unittest discover -s tests."""
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from utils import appearance_store, personalization_store, settings_store
from utils.atomic_io import atomic_write


class SettingsStorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": temp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_settings_roundtrip(self):
        value = {"Dock.size": 1.25, "Panel.Widgets.system-tray.enable": False}
        settings_store.write(value, {})
        self.assertEqual(settings_store.read(), value)
        self.assertEqual(stat.S_IMODE(settings_store.path().stat().st_mode), 0o600)

    def test_appearance_roundtrip(self):
        default = appearance_store.read()
        updated = {**default, "accent": "cyan", "panel": 45}
        self.assertEqual(appearance_store.write(updated, default), updated)
        self.assertEqual(appearance_store.read(), updated)
        self.assertEqual(set(json.loads(appearance_store.path().read_text())), {"version", "values"})

    def test_personalization_roundtrip(self):
        default = personalization_store.read()
        updated = {**default, "downloads": True, "folder": "/tmp/fondos-á"}
        self.assertEqual(personalization_store.write(updated, default), updated)
        self.assertEqual(personalization_store.read(), updated)

    def test_stale_settings_do_not_write(self):
        settings_store.write({"Dock.size": 1.1}, {})
        before = settings_store.path().read_bytes()
        with self.assertRaises(ValueError):
            settings_store.write({"Dock.size": 1.2}, {})
        self.assertEqual(settings_store.path().read_bytes(), before)

    def test_atomic_precommit_failure(self):
        p = settings_store.directory() / "test"
        atomic_write(p, b"old")
        def reject():
            raise ValueError("conflict")
        with self.assertRaises(ValueError):
            atomic_write(p, b"new", before_replace=reject)
        self.assertEqual(p.read_bytes(), b"old")
        self.assertEqual(list(p.parent.iterdir()), [p])

    def test_compatibility_wrapper(self):
        p = settings_store.directory() / "shortcut"
        personalization_store.atomic(p, b"return true\n", 0o644)
        self.assertEqual(p.read_bytes(), b"return true\n")
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o644)


if __name__ == "__main__":
    unittest.main()
