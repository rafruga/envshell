# SPDX-License-Identifier: AGPL-3.0-only
import pathlib
import runpy
import sys
import tomllib
import types
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

ROOT=pathlib.Path(__file__).resolve().parents[1]

class FinishTests(unittest.TestCase):
    def test_gio_compat_alias_without_runtime_initialization(self):
        fake_gi=types.ModuleType("gi")
        fake_gi.require_version=lambda *args:None
        repository=types.ModuleType("gi.repository")
        token=object()
        repository.Gio=types.SimpleNamespace()
        repository.GioUnix=types.SimpleNamespace(DesktopAppInfo=token)
        with patch.dict(sys.modules,{"gi":fake_gi,"gi.repository":repository}):
            runpy.run_path(str(ROOT/"utils/gi_compat.py"))
        self.assertIs(repository.Gio.DesktopAppInfo,token)
        with patch.dict(sys.modules,{"gi":fake_gi,"gi.repository":repository}):
            runpy.run_path(str(ROOT/"utils/gi_compat.py"))
        self.assertIs(repository.Gio.DesktopAppInfo,token)

    def test_original_assets(self):
        directory=ROOT/"assets/svgs"
        paths=list(directory.rglob("*.svg"))
        self.assertEqual(len(paths),47)
        self.assertFalse((directory/"imac.png").exists())
        self.assertFalse((directory/"imac.svg").exists())
        for p in paths:
            content=p.read_bytes()
            self.assertIn(b"SPDX-License-Identifier: AGPL-3.0-only",content)
            self.assertEqual(ET.fromstring(content).tag,"{http://www.w3.org/2000/svg}svg")

    def test_cachyos_first_run_defaults(self):
        for n in ("default_config.toml","example_config.toml"):
            cfg=tomllib.loads((ROOT/"config"/n).read_text())
            self.assertEqual(cfg["Dock"]["position"],"bottom")
            self.assertEqual(cfg["Dock"]["pinned"],{"org.kde.dolphin":"dolphin","kitty":"kitty"})
            self.assertTrue(cfg["Panel"]["Widgets"]["system-tray"]["enable"])
