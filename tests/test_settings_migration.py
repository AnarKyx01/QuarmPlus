import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_regressions import App, NS
from quarmplus_support import load_settings as read_settings


class SettingsMigrationTests(unittest.TestCase):
    def test_import_both_old_names_updates_header_and_preserves_records(self):
        for filename in ('qp_settins.json', 'settings.json'):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                old = folder / filename
                content = {'version':'v0.3.3.1', 'zeal_dir':'D:/Example/Game',
                           'quarmtool_dir':'D:/Example/Game', 'pqcompanion_dir':'D:/Example/Companion',
                           'ui_versions':{'Zeal':{'raw':'1.4.8', 'normalized':'1.4.8'}},
                           'section_states':{'Install/Update':False}, 'custom_uis':{}}
                original = json.dumps(content)
                old.write_text(original)
                new = folder / 'qp_settings.json'
                app = App.__new__(App)
                with patch.dict(NS, settings_file=str(new), settings_paths=lambda _: (new, [old]), read_settings=read_settings):
                    result = app.load_settings()
                self.assertEqual(next(iter(result)), 'QuarmPlus Version')
                self.assertEqual(result['QuarmPlus Version'], 'v1.3')
                self.assertNotIn('version', result)
                self.assertEqual(result['zeal_dir'], content['zeal_dir'])
                self.assertEqual(result['ui_versions'], content['ui_versions'])
                self.assertEqual(result['section_states'], {'Addons':False})
                self.assertEqual(json.loads(new.read_text()), result)
                self.assertEqual(old.read_text(), original)

    def test_new_settings_take_precedence_over_legacy_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            new = folder / 'qp_settings.json'; old = folder / 'settings.json'
            current = {'QuarmPlus Version':'v1.0', 'zeal_dir':'E:/Current'}
            new.write_text(json.dumps(current)); old.write_text('{"version":"old","zeal_dir":"D:/Old"}')
            app = App.__new__(App)
            with patch.dict(NS, settings_file=str(new), settings_paths=lambda _: (new, [old]), read_settings=read_settings):
                result = app.load_settings()
            self.assertEqual(result['zeal_dir'], 'E:/Current')
            self.assertEqual(result['QuarmPlus Version'], 'v1.3')
