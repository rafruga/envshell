"""Regression coverage for the retained EnvSpace interface and frame pacing."""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from utils.graphics_runtime import FrameGate

ROOT = Path(__file__).resolve().parents[1]


class CleanupTests(unittest.TestCase):
    def test_removed_switcher_sources(self):
        for name in ("window_switcher.py", "window_carousel.py", "deck_gl.py"):
            self.assertFalse((ROOT / "modules/envlight" / name).exists())

    def test_envspace_contract(self):
        source = (ROOT / "modules/envlight/envlight.py").read_text()
        self.assertIn("self.window_switcher = EnvSpace()", source)
        tree = ast.parse((ROOT / "modules/envlight/envspace.py").read_text())
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "EnvSpace")
        methods = {node.name for node in cls.body if isinstance(node, ast.FunctionDef)}
        self.assertTrue({"toggle_manual", "cycle", "confirm", "cancel", "destroy"} <= methods)

    def test_frame_gate_retained(self):
        gate = FrameGate(120)
        self.assertTrue(gate.allow(0))
        self.assertFalse(gate.allow(4000))
        self.assertTrue(gate.allow(8333))
        gate.reset()
        self.assertTrue(gate.allow(10))

    def test_direct_session_cli_from_external_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-I", str(ROOT / "utils/session_actions.py"), "--help"],
                                    cwd=directory, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("lock", result.stdout)
