"""Regression tests run without a display, real installs, or network access."""
import ast
import configparser
from datetime import datetime
import io
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlparse, parse_qs
import zipfile
import requests
from packaging import version
import quarmplus_support as support
import quarmplus_beta as beta
import quarmplus_self_update as self_update

ROOT = Path(__file__).parents[1]
TREE = ast.parse((ROOT / 'QuarmPlus.py').read_text(encoding='utf-8'))
CLASS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'ModernLoadingScreen')
CLASS.bases = [ast.Name(id='object', ctx=ast.Load())]
NS = dict(vars(support), psutil=SimpleNamespace(process_iter=lambda attrs: []), self_update=self_update, fetch_beta_catalog=beta.fetch_beta_catalog, newest_catalog=beta.newest_catalog, read_beta_json=beta.read_json, validate_manifest=beta.validate_manifest, read_release_manifest=beta.read_release_manifest, exact_beta_asset=beta.exact_asset, beta_tag_key=beta.beta_tag_key, BETA_MANIFEST=beta.MANIFEST_NAME, BETA_CACHE=beta.CACHE_NAME, MAX_MANIFEST=beta.MAX_MANIFEST, MAX_CACHE=beta.MAX_CACHE, ANARKY_PRIVATE_PREFIX='Anarky Beta (Private): ', os=os, sys=sys, shutil=shutil, json=json, requests=requests,
          time=time, re=__import__('re'), datetime=datetime, version=version,
          urlparse=urlparse, parse_qs=parse_qs, tempfile=tempfile,
          APP_VERSION=next(n.value.value for n in TREE.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'APP_VERSION' for t in n.targets)), QUARMPLUS_REPO='AnarKyx01/QuarmPlus', ANARKY_ZEAL_REPO='AnarKyx01/Zeal', ANARKY_BETA_PREFIX='Anarky Beta: ', CACHE_DURATION=3600, settings_file='settings.json')
exec(compile(ast.fix_missing_locations(ast.Module(body=[CLASS], type_ignores=[])), 'app-test', 'exec'), NS)
App = NS['ModernLoadingScreen']


class Var:
    def __init__(self, value): self.value = value
    def get(self): return self.value
    def set(self, value): self.value = value


class VersionButtonTests(unittest.TestCase):
    def test_legacy_truncated_normalization_does_not_show_false_update(self):
        from unittest.mock import Mock
        for addon, method in [('QuarmTool', 'update_quarmtool_button'), ('Zeal', 'update_zeal_button')]:
            with self.subTest(addon=addon):
                app = App.__new__(App)
                app.ui_versions = {addon: {'raw': '1.1.8.1', 'normalized': '1.1.8'}}
                app.selected_quarmtool_version = Var('v1.1.8.1')
                app.selected_zeal_version = Var('v1.1.8.1')
                app.quarmtool_versions = ['v1.1.8.1']
                app.get_cached_version = lambda *args: {'full': ['v1.1.8.1']}
                app.is_quarmtool_installed = lambda: True
                app.is_zeal_installed = lambda: True
                app.quarmtool_update_button = Mock()
                app.zeal_update_button = Mock()
                getattr(app, method)()
                button = app.quarmtool_update_button if addon == 'QuarmTool' else app.zeal_update_button
                self.assertEqual(button.config.call_args.kwargs['bg'], '#0078D4')
                self.assertIn('☑', button.config.call_args.kwargs['text'])


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.game = self.root / 'game'
        self.game.mkdir()
        (self.game / 'eqgame.exe').write_bytes(b'game')
        (self.game / 'zeal.asi').write_bytes(b'old')
        self.app = App.__new__(App)
        self.messages = []
        self.app.log_message = lambda message, *args: self.messages.append(message)
        self.app.update_progress = lambda n: None
        self.app.zeal_dir = Var(str(self.game))
        self.app.quarmtool_dir = Var(str(self.root / 'tool'))
        self.app.pqcompanion_dir = Var('')
        self.app.selected_zeal_version = Var('1.5.2')
        self.app.selected_quarmtool_version = Var('1.1.8.1')
        self.app.quarmplus_version_var = Var('Unknown')
        self.app.ui_versions = {}
        self.app.section_states = {}
        self.app.custom_uis = {}
        self.app.version_cache = {}
        self.app.check_errors = []
        self.app._operation_busy = False
        self.app.save_settings = lambda: True
        for name in ['update_ui_selection', 'update_zeal_button', 'update_quarmtool_button',
            'update_quarmplus_button', 'update_patcher_button', 'update_kaichofx_button',
            'update_pqcompanion_button', 'update_dir_buttons']:
            setattr(self.app, name, lambda: None)
        self.originals = {k: NS.get(k) for k in ['requests','filedialog','EditUIPathDialog','settings_file']}
        self.addCleanup(lambda: NS.update(self.originals))

    def archive(self, entries, filename='archive.zip'):
        path = self.root / filename
        with zipfile.ZipFile(path, 'w') as z:
            for name, data in entries.items(): z.writestr(name, data)
        return path

    def release(self, tag='v2.0', names=('package.zip',)):
        return {'tag_name': tag, 'assets': [{'name': name,
            'browser_download_url': 'https://example.invalid/' + name} for name in names]}

    def remote(self, release, archive=None, fail=False):
        NS['requests'] = SimpleNamespace(get=lambda *a, **kw: SimpleNamespace(status_code=200, json=lambda: release))
        def download(asset, directory):
            if fail: raise RuntimeError('test download failure')
            target = Path(directory) / ('download.7z' if str(archive).endswith('.7z') else 'download.zip')
            shutil.copy2(archive, target)
            return target
        self.app._download_asset = download

    def test_version_prefix_both_apps_and_four_component_comparisons(self):
        self.assertEqual(support.canonical_release_tag('CoastalRedwood/Zeal', '1.5.2'), 'v1.5.2')
        self.assertEqual(support.canonical_release_tag('EJWellman/QuarmTool', '1.1.8.1'), 'v1.1.8.1')
        self.assertTrue(support.release_is_newer('v1.1.8.2', {'raw':'v1.1.8.1'}))
        self.assertFalse(support.release_is_newer('v1.1.8.1', {'raw':'1.1.8.1'}))

    def test_opaque_release_tags_use_exact_identity(self):
        self.assertTrue(support.release_is_newer('version_4b_May2026', {'raw':'version_4a_May2026'}))
        self.assertFalse(support.release_is_newer('version_4a_May2026', {'raw':'version_4a_May2026'}))

    def test_404_can_resolve_alternate_tag(self):
        urls = []
        def get(url, **kwargs):
            urls.append(url)
            return SimpleNamespace(status_code=404 if '/tags/v' in url else 200,
                json=lambda: {'tag_name':'1.2'})
        result = support.fetch_release(SimpleNamespace(get=get), 'Other/App', '1.2')
        self.assertEqual(result['tag_name'], '1.2')
        self.assertEqual(len(urls), 1)

    def test_asset_selection_skips_checksum_and_rejects_ambiguity(self):
        release = self.release(names=('SHA256SUMS.txt','zeal.zip'))
        self.assertEqual(support.select_asset(release)['name'], 'zeal.zip')
        with self.assertRaises(ValueError): support.select_asset(self.release(names=('a.zip','b.zip')))

    def test_bad_zip_does_not_move_custom_ui(self):
        custom = self.game / 'uifiles/Custom/EQUI.xml'
        custom.parent.mkdir(parents=True)
        custom.write_bytes(b'custom')
        archive = self.root / 'bad.zip'
        archive.write_bytes(b'not a zip')
        with self.assertRaises(zipfile.BadZipFile): support.install_release_zip(archive, self.game, 'Zeal')
        self.assertEqual(custom.read_bytes(), b'custom')
        self.assertEqual((self.game / 'zeal.asi').read_bytes(), b'old')

    def test_texture_paths_are_preserved_without_flattened_backups(self):
        for name in ['a_b.tga', 'a/b.tga']:
            p = self.game / 'uifiles/zeal' / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(name)
        archive = self.archive({'zeal.asi':b'new','uifiles/zeal/a_b.tga':b'updated','uifiles/zeal/a/b.tga':b'updated'})
        support.install_release_zip(archive, self.game, 'Zeal')
        for name in ['a_b.tga','a/b.tga']:
            self.assertEqual((self.game / 'uifiles/zeal' / name).read_text(), name)

    def test_mid_install_failure_rolls_back(self):
        (self.game / 'first.txt').write_bytes(b'old first')
        a = self.root / 'a'; a.write_bytes(b'new first')
        b = self.root / 'b'; b.write_bytes(b'new zeal')
        replace = os.replace
        def locked(src,dst):
            if Path(src).name == 'write-1': raise PermissionError('simulated locked file')
            return replace(src,dst)
        with patch.object(support.os,'replace',side_effect=locked):
            with self.assertRaises(PermissionError):
                support.install_files(self.game, {Path('first.txt'):a, Path('zeal.asi'):b})
        self.assertEqual((self.game / 'first.txt').read_bytes(), b'old first')
        self.assertEqual((self.game / 'zeal.asi').read_bytes(), b'old')

    def test_missing_expected_executable_is_rejected(self):
        archive = self.archive({'README.txt':b'not a release'})
        for app in ['Zeal','QuarmTool','Patcher']:
            with self.subTest(app=app), self.assertRaises(ValueError):
                support.install_release_zip(archive,self.game,app)

    def test_zip_parent_and_windows_device_paths_rejected(self):
        for name in ['../escape','/absolute','C:/escape','a/NUL.txt','a/../escape']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                support.install_release_zip(self.archive({name:b'x','zeal.asi':b'new'}),self.game,'Zeal')

    def test_duplicate_case_paths_rejected(self):
        with self.assertRaises(ValueError):
            support.install_release_zip(self.archive({'zeal.asi':b'new','ZEAL.ASI':b'other'}),self.game,'Zeal')

    def test_archive_size_budget(self):
        with patch.object(support,'MAX_UNPACKED',4), self.assertRaises(ValueError):
            support.install_release_zip(self.archive({'zeal.asi':b'too long'}),self.game,'Zeal')

    def test_atomic_settings_failure_keeps_original(self):
        path = self.root / 'settings.json';path.write_text('old')
        replace = os.replace
        def fail(src,dst):
            if Path(dst) == path: raise OSError('simulated disk failure')
            return replace(src,dst)
        with patch.object(support.os,'replace',side_effect=fail), self.assertRaises(OSError):
            support.atomic_write(path,'new')
        self.assertEqual(path.read_text(),'old')

    def test_settings_migrate_to_stable_path_and_keep_original(self):
        old = self.root / 'settings.json';new=self.root / 'stable/settings.json'
        old.write_text('{"version":"old","zeal_dir":"game"}')
        defaults={'version':'v1.0','zeal_dir':'','ui_versions':{},'custom_uis':{},'section_states':{}}
        value, notice = support.load_settings(new,defaults,[old])
        self.assertEqual(value['zeal_dir'],'game')
        self.assertTrue(new.exists());self.assertTrue(old.exists());self.assertIn('Imported',notice)

    def test_invalid_settings_are_backed_up(self):
        path=self.root/'settings.json';path.write_text('{"ui_versions": null}')
        value,notice=support.load_settings(path,{'ui_versions':{},'custom_uis':{},'section_states':{}})
        self.assertEqual(value['ui_versions'],{})
        self.assertIn('recovery',notice)
        self.assertEqual(len(list(self.root.glob('settings.json.invalid-*'))),1)

    def test_failed_check_is_reported_and_not_cached(self):
        NS['requests']=SimpleNamespace(get=lambda *a,**kw:SimpleNamespace(status_code=403))
        self.app.get_cached_version('zeal_versions', lambda:self.app.fetch_versions('CoastalRedwood/Zeal'))
        self.assertNotIn('zeal_versions',self.app.version_cache)
        self.assertTrue(self.app.check_errors)
        called=[]
        result=self.app.get_cached_version('zeal_versions',lambda:called.append(True) or {'full':['v1.5.2']})
        self.assertTrue(called);self.assertEqual(result['full'],['v1.5.2'])

    def test_failed_full_update_check_never_claims_current(self):
        NS['requests']=SimpleNamespace(get=lambda *a,**kw:SimpleNamespace(status_code=403,json=lambda:{'message':'limit'}))
        self.app.check_and_install_updates()
        self.assertTrue(any('checks failed' in message for message in self.messages))
        self.assertFalse(any('All up to date' in message for message in self.messages))

    def test_specific_install_error_remains_visible(self):
        self.remote(self.release(),fail=True)
        self.app.update_zeal()
        self.assertIn('test download failure', self.messages[-1])

    def test_successful_zeal_install_saves_actual_tag(self):
        self.remote(self.release(tag='v1.5.2'),self.archive({'zeal.asi':b'new'}))
        self.app.update_zeal()
        self.assertEqual(self.app.ui_versions['Zeal']['raw'],'v1.5.2')
        self.assertEqual((self.game/'zeal.asi').read_bytes(),b'new')

    def test_quarmtool_install_saves_actual_four_part_tag(self):
        self.remote(self.release(tag='v1.1.8.1'),self.archive({'QuarmTool.exe':b'new'}))
        self.app.update_quarmtool()
        self.assertEqual(self.app.ui_versions['QuarmTool']['raw'],'v1.1.8.1')

    def test_builtin_ui_keeps_all_archive_roots(self):
        self.remote(self.release(),self.archive({'folderA/a.xml':b'A','folderB/b.xml':b'B'}))
        self.app.install_ui_files_for_update('NillipussUI_1080p')
        self.assertTrue((self.game/'uifiles/folderA/a.xml').exists())
        self.assertTrue((self.game/'uifiles/folderB/b.xml').exists())

    def test_builtin_ui_wrapper_and_readme_keep_correct_layout(self):
        self.remote(self.release(),self.archive({'MyUI/EQUI.xml':b'UI','README.txt':b'docs'}))
        self.app.install_ui_files_for_update('NillipussUI_1080p')
        self.assertTrue((self.game/'uifiles/MyUI/EQUI.xml').exists())
        self.assertEqual(self.app.ui_versions['NillipussUI_1080p']['folders'],['MyUI'])

    def test_custom_ui_ambiguous_layout_is_rejected_without_changes(self):
        self.app.custom_uis['Custom']={'type':'github','repo':'Owner/UI','folder':'Custom','url':'https://example.invalid'}
        self.remote(self.release(),self.archive({'UI1/EQUI.xml':b'one','UI2/EQUI.xml':b'two'}))
        self.app.install_custom_ui('Custom')
        self.assertFalse((self.game/'uifiles/Custom').exists())
        self.assertNotIn('Custom',self.app.ui_versions)

    def test_failed_ui_download_does_not_modify_options(self):
        path=self.game/'eqclient.ini';path.write_text('[Options]\nEQOptionsWindow=custom.xml\n')
        self.remote(self.release(),fail=True)
        self.app.install_ui_files_for_update('NillipussUI_1080p')
        self.assertIn('EQOptionsWindow',path.read_text())
        self.assertNotIn('NillipussUI_1080p',self.app.ui_versions)

    def test_failed_custom_ui_keeps_old_version(self):
        self.app.custom_uis['Custom']={'type':'github','repo':'Owner/UI','folder':'Custom','url':'https://example.invalid'}
        self.app.ui_versions['Custom']={'raw':'v1.0'}
        self.remote(self.release(tag='v2.0'),fail=True)
        self.app.install_custom_ui('Custom')
        self.assertEqual(self.app.ui_versions['Custom']['raw'],'v1.0')

    def test_custom_ui_honors_edited_folder(self):
        self.app.custom_uis['Custom']={'type':'github','repo':'Owner/UI','folder':'MyRenamedUI','url':'https://example.invalid'}
        self.remote(self.release(),self.archive({'OriginalUI/EQUI.xml':b'UI'}))
        self.app.install_custom_ui('Custom')
        self.assertTrue((self.game/'uifiles/MyRenamedUI/EQUI.xml').exists())

    def test_folder_edit_rejects_escape_and_existing_target(self):
        source=self.game/'uifiles/Custom';source.mkdir(parents=True)
        (source/'a.xml').write_text('old')
        self.app.custom_uis['Custom']={'folder':'Custom'}
        self.app.wait_window=lambda dialog:None
        for value in ['../outside','Other']:
            if value=='Other':(self.game/'uifiles/Other').mkdir()
            NS['EditUIPathDialog']=lambda *a,value=value:SimpleNamespace(result=value)
            self.app.edit_custom_ui_path('Custom')
            self.assertEqual(self.app.custom_uis['Custom']['folder'],'Custom')
            self.assertTrue(source.exists())

    def test_failed_effects_extraction_keeps_active_files(self):
        path=self.game/'SpellEffects/old.tga';path.parent.mkdir();path.write_bytes(b'old')
        bad=self.root/'bad.zip';bad.write_bytes(b'bad')
        self.remote(self.release(),bad)
        self.app.install_kaichofx()
        self.assertEqual(path.read_bytes(),b'old')
        self.assertNotIn('KaichoFX',self.app.ui_versions)

    def test_successful_effects_install_and_ini_edits(self):
        ini=self.game/'Zeal.ini';ini.write_text('[Zeal]\nMapDataMode=1\n')
        self.remote(self.release(tag='version_4a'),self.archive({'SpellEffects/a.tga':b'effect'}))
        self.app.install_kaichofx()
        self.assertEqual((self.game/'SpellEffects/a.tga').read_bytes(),b'effect')
        self.assertIn('MapDataMode=1',ini.read_text())
        self.assertIn('DisableSprites=TRUE',ini.read_text())

    def test_7z_query_extension(self):
        self.assertEqual(self.app._ext_from_filename('UI.7z?download=1'),'7z')

    def test_actual_7z_round_trip(self):
        import py7zr
        source=self.root/'source';source.mkdir();(source/'EQUI.xml').write_text('<ui/>')
        archive=self.root/'archive.7z'
        with py7zr.SevenZipFile(archive,'w') as z:z.writeall(source,'UI')
        destination=support.extract_archive(archive,self.root/'extracted')
        self.assertEqual((destination/'UI/EQUI.xml').read_text(),'<ui/>')

    @staticmethod
    def processes(*names):
        return [SimpleNamespace(info={'name': name}) for name in names]

    def test_running_warning_lists_only_actual_blockers(self):
        warning = Mock()
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=Mock(return_value=self.processes('EQGAME.EXE', 'eqgame.exe', 'explorer.exe'))),
                        messagebox=SimpleNamespace(showwarning=warning)):
            with self.assertRaises(RuntimeError):
                self.app._require_game_files_idle()
        title, text = warning.call_args.args
        self.assertEqual(title, 'Operation blocked')
        self.assertEqual(text.count('EverQuest (eqgame.exe)'), 1)
        self.assertNotIn('Quarm Patcher', text)
        self.assertNotIn('explorer.exe', text)
        self.assertIn('No installation changes were made', text)

    def test_pq_companion_download_opens_release_page_without_copying(self):
        browser = Mock(return_value=True)
        self.app.clipboard_clear = Mock()
        self.app.clipboard_append = Mock()
        with patch.dict(NS, webbrowser=SimpleNamespace(open_new_tab=browser)):
            self.app.install_pqcompanion()
        browser.assert_called_once_with('https://github.com/jasonsoprovich/pq-companion/releases/latest')
        self.app.clipboard_clear.assert_not_called()
        self.app.clipboard_append.assert_not_called()

    def test_running_game_blocks_all_game_installers_before_download(self):
        a = self.app
        a.custom_uis['Custom'] = {'type': 'direct_zip', 'url': 'https://example.invalid/ui.zip', 'folder': 'Custom'}
        operations = [(a.update_zeal, ()), (a.install_quarm_patcher, ()),
                      (a.install_kaichofx, ()), (a.install_ui_files_for_update, ('NillipussUI_1080p',)),
                      (a.install_custom_ui, ('Custom',))]
        warning, fetch, download = Mock(), Mock(), Mock()
        a._download_asset = download
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=Mock(return_value=self.processes('EQGAME.EXE', 'eqgame.exe', None))),
                        messagebox=SimpleNamespace(showwarning=warning), fetch_release=fetch):
            for operation, args in operations:
                with self.subTest(operation=operation.__name__):
                    operation(*args)
                    self.assertIn('eqgame.exe', warning.call_args.args[1])
                    self.assertFalse(a._operation_busy)
        self.assertEqual(warning.call_count, len(operations))
        fetch.assert_not_called()
        download.assert_not_called()
        self.assertEqual((self.game/'zeal.asi').read_bytes(), b'old')
        self.assertEqual(a.ui_versions, {})

    def test_running_game_during_download_cancels_before_files_are_replaced(self):
        self.remote(self.release(tag='v1.5.2'), self.archive({'zeal.asi': b'new'}))
        scan = Mock(side_effect=[self.processes('explorer.exe'), self.processes('eqgame.exe')])
        warning = Mock()
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=scan), messagebox=SimpleNamespace(showwarning=warning)):
            self.app.update_zeal()
        self.assertEqual(scan.call_count, 2)
        warning.assert_called_once()
        self.assertEqual((self.game/'zeal.asi').read_bytes(), b'old')
        self.assertNotIn('Zeal', self.app.ui_versions)
        self.assertFalse(list(self.game.glob('quarmplus-transaction-*')))

    def test_game_can_be_closed_and_install_retried(self):
        self.remote(self.release(tag='v1.5.2'), self.archive({'zeal.asi': b'new'}))
        scan = Mock(side_effect=[self.processes('eqgame.exe'), self.processes('explorer.exe'), []])
        warning = Mock()
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=scan), messagebox=SimpleNamespace(showwarning=warning)):
            self.app.update_zeal()
            self.app.update_zeal()
        warning.assert_called_once()
        self.assertEqual((self.game/'zeal.asi').read_bytes(), b'new')
        self.assertEqual(self.app.ui_versions['Zeal']['raw'], 'v1.5.2')

    def test_patcher_and_wrapper_are_game_file_blockers(self):
        for name in ('EQW.exe', 'EverQuest.exe', 'EQEmuPatcher.exe'):
            with self.subTest(name=name):
                with patch.dict(NS, psutil=SimpleNamespace(process_iter=Mock(return_value=self.processes(name))),
                                messagebox=SimpleNamespace(showwarning=Mock())):
                    with self.assertRaisesRegex(RuntimeError, name.casefold().replace('.', r'\.')):
                        self.app._require_game_files_idle()

    def test_quarmtool_has_its_own_process_guard(self):
        warning, fetch = Mock(), Mock()
        scan = Mock(return_value=self.processes('QuarmTool.EXE'))
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=scan), messagebox=SimpleNamespace(showwarning=warning), fetch_release=fetch):
            self.app.update_quarmtool()
            fetch.assert_not_called()
            warning.assert_called_once()
        self.assertNotIn('QuarmTool', self.app.ui_versions)
        self.remote(self.release(tag='v1.1.8.1'), self.archive({'QuarmTool.exe': b'new'}))
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=Mock(return_value=self.processes('eqgame.exe')))):
            self.app.update_quarmtool()
        self.assertEqual(self.app.ui_versions['QuarmTool']['raw'], 'v1.1.8.1')

    def test_process_enumeration_failure_cancels_without_download(self):
        warning, fetch = Mock(), Mock()
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=Mock(side_effect=OSError('scan failed'))),
                        messagebox=SimpleNamespace(showwarning=warning), fetch_release=fetch):
            self.app.update_zeal()
        warning.assert_called_once()
        self.assertIn('Unable to verify', warning.call_args.args[1])
        fetch.assert_not_called()
        self.assertEqual((self.game/'zeal.asi').read_bytes(), b'old')

    def test_game_running_blocks_config_and_patcher_launch(self):
        a = self.app
        ini = self.game/'eqclient.ini'
        ini.write_text('[Defaults]\nLog=FALSE\n')
        (self.game/'eqemupatcher.exe').touch()
        popen, warning = Mock(), Mock()
        with patch.dict(NS, psutil=SimpleNamespace(process_iter=Mock(return_value=self.processes('eqgame.exe'))),
                        messagebox=SimpleNamespace(showwarning=warning), subprocess=SimpleNamespace(Popen=popen)):
            a.apply_wasd_shortcuts()
            a.run_quarm_patcher()
        self.assertEqual(warning.call_count, 2)
        popen.assert_not_called()
        self.assertEqual(ini.read_text(), '[Defaults]\nLog=FALSE\n')

    def test_busy_guard_rejects_second_operation(self):
        self.app._operation_busy=True
        self.app.update_zeal()
        self.assertTrue(any('Another operation' in message for message in self.messages))
        self.assertEqual((self.game/'zeal.asi').read_bytes(),b'old')

    def test_progress_does_not_pump_application_callbacks(self):
        self.app.progress_var=Var(0)
        self.app.update=lambda:self.fail('Reentrant update() was called')
        self.app.update_idletasks=lambda:None
        App.update_progress(self.app,25)
        self.assertEqual(self.app.progress_var.get(),25)

    def test_switching_game_directory_invalidates_local_versions(self):
        other=self.root/'other';other.mkdir();(other/'eqgame.exe').write_bytes(b'game')
        self.app.ui_versions={'Zeal':{'raw':'v1.0'},'KaichoFX':{'raw':'old'},'QuarmTool':{'raw':'v1.1'}}
        NS['filedialog']=SimpleNamespace(askdirectory=lambda **kw:str(other))
        self.app.initial_version_check=lambda:None
        self.app.select_zeal_dir()
        self.assertEqual(list(self.app.ui_versions),['QuarmTool'])

    def test_ini_changes_preserve_comments_percent_and_external_values(self):
        path=self.root/'eqclient.ini'
        path.write_text('; keep comment\n[Defaults]\nPath=100%real\nExternal=keep\n[Options]\nMaxFPS=60\n')
        support.update_ini(path,{('Options','MaxFPS'):'144'})
        text=path.read_text()
        self.assertIn('; keep comment',text);self.assertIn('Path=100%real',text);self.assertIn('External=keep',text)
        self.assertEqual(path.with_name('eqclient.ini.bak').read_text().count('MaxFPS=60'),1)

    def test_ini_new_sections_and_duplicates(self):
        path=self.root/'test.ini'
        path.write_text('[Options]\nMaxFPS=60\nMaxFPS=80\n')
        support.update_ini(path,{('Options','MaxFPS'):'144',('Defaults','Log'):'TRUE',('VideoMode','Width'):'1920',('Defaults','NewUI'):'TRUE'})
        cfg=support.SafeConfigParser();cfg.read(path)
        self.assertEqual(cfg.get('Options','MaxFPS'),'144')
        self.assertEqual(cfg.get('Defaults','NewUI'),'TRUE')
        self.assertEqual(cfg.get('VideoMode','Width'),'1920')
        self.assertEqual(path.read_text().count('MaxFPS='),1)

    def test_legacy_ini_encoding_is_retained(self):
        path=self.root/'old.ini'
        path.write_bytes(b'; caf\xe9\r\n[Options]\r\nMaxFPS=60\r\n')
        support.update_ini(path,{('Options','MaxFPS'):'144'})
        self.assertIn(b'caf\xe9',path.read_bytes())
        self.assertNotIn(b'caf\xc3\xa9',path.read_bytes())
        parser=support.SafeConfigParser();parser.read(path)
        self.assertEqual(parser.get('Options','MaxFPS'),'144')

    def test_utf8_bom_is_retained(self):
        path=self.root/'bom.ini';path.write_bytes(b'\xef\xbb\xbf[Options]\nMaxFPS=60\n')
        support.update_ini(path,{('Options','MaxFPS'):'144'})
        self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))

    def test_optimize_preserves_map_preferences(self):
        path=self.game/'Zeal.ini';path.write_text('[Zeal]\nMapDataMode=1\nMapLabelsMode=2\nMapShowRaid=FALSE\n')
        self.app.winfo_screenwidth=lambda:1920;self.app.winfo_screenheight=lambda:1080
        self.app.optimize_settings()
        self.assertEqual(path.read_text(),'[Zeal]\nMapDataMode=1\nMapLabelsMode=2\nMapShowRaid=FALSE\n')

    def test_configurator_changes_only_edited_fields(self):
        cls=next(n for n in TREE.body if isinstance(n,ast.ClassDef) and n.name=='AdvancedConfiguratorWindow')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='save_config')
        env=dict(NS);exec(compile(ast.Module(body=[method],type_ignores=[]),'config-test','exec'),env)
        path=self.game/'eqclient.ini'
        path.write_text('[Defaults]\nUseLuclinHumanMale=FALSE\nUseLuclinDarkElfMale=TRUE\nExternal=keep\n[Options]\nMaxFPS=60\n')
        values={'windowed':False,'gamma_ramp':False,'resolution':'1920x1080','bpp':'32','refresh':'60',
                'maxfps':'60','maxbgfps':'30','maxmouselookfps':'60','no_fps_limit':False,'texture':'High',
                'useumbra':'TRUE','models':'Classic','newui':True,'oldui':False,'log':True,
                'attackassist':False,'combatmusic':True,'nameplatedistance':True}
        fake=SimpleNamespace(eqclient_path=str(path),parent=self.app,destroy=lambda:None)
        for name,value in values.items():setattr(fake,name+'_var',Var(value))
        fake._initial_fields={name+'_var':value for name,value in values.items()}
        fake.maxfps_var.set('144')
        env['save_config'](fake)
        text=path.read_text()
        self.assertIn('External=keep',text);self.assertIn('UseLuclinDarkElfMale=TRUE',text)
        self.assertIn('MaxFPS=144',text)
        fake.maxfps_var.set('invalid')
        env['save_config'](fake)
        self.assertEqual(path.read_text(),text)

    def test_configuration_and_process_entrypoints_use_busy_guard(self):
        for method in ['update_zeal','update_quarmtool','install_custom_ui','install_kaichofx',
                       'install_ui_files_for_update','select_zeal_dir','select_version','open_advanced_configurator']:
            self.assertTrue(hasattr(getattr(App,method),'__wrapped__'),method)

    def test_untracked_ui_is_not_assigned_latest_version(self):
        self.app.is_ui_installed=lambda *a:True
        self.app.initialize_ui_versions()
        self.assertNotIn('NillipussUI_1080p',self.app.ui_versions)

    def test_unique_stage_ignores_old_upstream_leftovers(self):
        stale=self.game/'uifiles_temp/stale/old.xml';stale.parent.mkdir(parents=True);stale.write_text('old')
        self.remote(self.release(),self.archive({'newui/new.xml':b'new'}))
        self.app.install_ui_files_for_update('NillipussUI_1080p')
        self.assertTrue((self.game/'uifiles/newui/new.xml').exists())
        self.assertFalse((self.game/'uifiles/stale/old.xml').exists())
        self.assertTrue(stale.exists())

    def test_logging_is_bounded_and_persistent(self):
        logger=logging.getLogger('quarmplus.file')
        for handler in list(logger.handlers):handler.close();logger.removeHandler(handler)
        try:
            with patch.object(support,'data_directory',return_value=self.root/'logs'):
                support.write_log('specific update error','red')
            self.assertIn('specific update error',(self.root/'logs/quarmplus-update.log').read_text())
            self.assertEqual(logger.handlers[0].backupCount,3)
            self.assertEqual(logger.handlers[0].maxBytes,1024**2)
        finally:
            for handler in list(logger.handlers):handler.close();logger.removeHandler(handler)


if __name__=='__main__':unittest.main()
