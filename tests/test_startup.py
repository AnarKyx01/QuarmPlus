"""Guard against missing distribution metadata in a frozen executable."""
import ast
import importlib.metadata
import io
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'QuarmPlus.py').read_text(encoding='utf-8'))
FUNCTION = next(node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name == '_ensure_dependencies')


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.stderr = io.StringIO()
        namespace = {'sys': SimpleNamespace(frozen=True, argv=['QuarmPlus.exe', '--self-test'], stderr=self.stderr)}
        exec(compile(ast.Module(body=[FUNCTION], type_ignores=[]), 'startup-test', 'exec'), namespace)
        self.check = namespace['_ensure_dependencies']

    def test_valid_metadata(self):
        with patch('importlib.metadata.version', side_effect=lambda name: {'requests': '2.34.2', 'py7zr': '1.1.4'}[name]):
            self.check()

    def test_missing_metadata_is_controlled_failure(self):
        with patch('importlib.metadata.version', side_effect=importlib.metadata.PackageNotFoundError('requests')):
            with self.assertRaises(SystemExit) as error:
                self.check()
        self.assertEqual(error.exception.code, 1)
        self.assertIn('missing or invalid package metadata', self.stderr.getvalue())
        self.assertIn('Rebuild this executable', self.stderr.getvalue())

    def test_old_dependency_is_rejected(self):
        with patch('importlib.metadata.version', return_value='1.0'):
            with self.assertRaises(SystemExit):
                self.check()
        self.assertIn('requests>=2.33.0', self.stderr.getvalue())

    def test_self_test_exits_without_creating_settings(self):
        # Use an empty isolated home to ensure the early self-test does not write settings.
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as temporary:
            env = dict(os.environ, LOCALAPPDATA=temporary, XDG_DATA_HOME=temporary, HOME=temporary)
            subprocess.run([sys.executable, str(ROOT / 'QuarmPlus.py'), '--self-test'], env=env, cwd=temporary, check=True, timeout=30)
            self.assertEqual(list(Path(temporary).iterdir()), [])
