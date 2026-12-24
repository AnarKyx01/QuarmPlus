import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import quarmplus_support as support


class SettingsPathTests(unittest.TestCase):
    def test_frozen_settings_beside_exe_not_extraction_or_working_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            application = root / 'portable'
            extraction = root / 'temp' / 'extracted'
            with patch.object(support.sys, 'frozen', True, create=True), patch.object(support.sys, 'executable', str(application / 'QuarmPlus.exe')), patch.object(support.sys, '_MEIPASS', str(extraction), create=True):
                current, legacy = support.settings_paths(extraction / 'QuarmPlus.py')
            self.assertEqual(current, application / 'qp_settings.json')
            self.assertEqual(legacy[:2], [application / 'qp_settins.json', application / 'settings.json'])

    def test_source_settings_beside_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary).resolve() / 'source'
            with patch.object(support.sys, 'frozen', False, create=True):
                current, _ = support.settings_paths(source / 'QuarmPlus.py')
            self.assertEqual(current, source / 'qp_settings.json')

    def test_legacy_import_is_portable_and_preserves_original(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            application = root / 'app'; application.mkdir()
            old_user = root / 'user'; old_user.mkdir()
            original = '{"version":"v0.3.3.1","zeal_dir":"D:/Example/Game"}'
            (old_user / 'settings.json').write_text(original)
            with patch.object(support.sys, 'frozen', True, create=True), patch.object(support.sys, 'executable', str(application / 'QuarmPlus.exe')), patch.object(support, 'data_directory', return_value=old_user):
                current, legacy = support.settings_paths('ignored.py')
                result, notice = support.load_settings(current, {'version':'v1.0', 'zeal_dir':''}, legacy)
            self.assertEqual(result['zeal_dir'], 'D:/Example/Game')
            self.assertEqual(json.loads(current.read_text()), result)
            self.assertEqual((old_user / 'settings.json').read_text(), original)
            self.assertIn('Imported', notice)
            current.write_text('{"version":"v1.0","zeal_dir":"E:/New"}')
            result, notice = support.load_settings(current, {'version':'v1.0', 'zeal_dir':''}, legacy)
            self.assertEqual(result['zeal_dir'], 'E:/New')
            self.assertIsNone(notice)
