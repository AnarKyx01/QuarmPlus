"""End-to-end offline tests: generator, catalog discovery, detection and update routing."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, MagicMock, patch
import zipfile

import quarmplus_beta as beta
import quarmplus_support as support
from test_regressions import App, NS, Var

TAG = 'v1.5.2-beta27'
NEXT = 'v1.5.2-beta28'


class BetaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.game = self.root / 'game'
        self.game.mkdir()
        (self.game / 'eqgame.exe').write_bytes(b'game')
        self.standard = self.zip('Zeal_1.5.2_Beta27.zip', b'standard binary')
        self.private = self.zip('Zeal_1.5.2_Beta27_Private.zip', b'private binary')
        self.manifest = beta.generate_manifest(TAG, self.standard, self.private)
        self.release = self.make_release(self.manifest)

    def zip(self, name, contents):
        path = self.root / name
        with zipfile.ZipFile(path, 'w') as package:
            package.writestr('zeal.asi', contents)
        return path

    def make_release(self, manifest):
        tag = manifest['tag']
        return {'tag_name': tag, 'prerelease': True, 'assets': [
            {'name': name, 'browser_download_url': f'https://github.com/AnarKyx01/Zeal/releases/download/{tag}/{name}'}
            for name in [beta.MANIFEST_NAME, manifest['builds']['standard']['asset']]]}

    def response(self, manifest):
        response = MagicMock()
        response.status_code = 200
        response.url = 'https://release-assets.githubusercontent.com/example'
        response.iter_content.return_value = [json.dumps(manifest).encode()]
        response.__enter__.return_value = response
        return response

    def app(self):
        app = App.__new__(App)
        app.ui_versions = {}
        app.zeal_dir = Var(str(self.game))
        app.selected_zeal_version = Var('Latest')
        app.version_cache = {}
        app.check_errors = []
        app.latest_full = 'v1.5.3'
        app.anarky_beta_tag = TAG
        app.anarky_private_tag = TAG
        app.anarky_beta_fingerprints = [self.manifest]
        app.log_message = Mock()
        app.save_settings = Mock(return_value=True)
        app.update_progress = Mock()
        app.update_zeal_button = Mock()
        return app

    def test_generator_emits_fingerprints_not_private_archive_or_paths(self):
        builds = self.manifest['builds']
        self.assertEqual(builds['standard']['zeal_sha256'], beta.binary_digest(self.standard))
        self.assertEqual(builds['private']['zeal_sha256'], beta.binary_digest(self.private))
        self.assertEqual(set(builds['private']), {'zeal_sha256', 'distribution'})
        self.assertNotIn(self.private.name, json.dumps(self.manifest))
        self.assertNotIn(str(self.root), json.dumps(self.manifest))

    def test_generator_rejects_identical_blobs(self):
        path = self.zip('Same_Private.zip', b'standard binary')
        with self.assertRaisesRegex(ValueError, 'identical'):
            beta.generate_manifest(TAG, self.standard, path)

    def test_generator_rejects_source_zip_name(self):
        path = self.zip('Zeal_Source.zip', b'fake source')
        with self.assertRaises(ValueError):
            beta.generate_manifest(TAG, path, self.private)

    def test_generator_rejects_duplicate_binary_members(self):
        with zipfile.ZipFile(self.private, 'a') as package:
            package.writestr('nested/Zeal.asi', b'another')
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            beta.generate_manifest(TAG, self.standard, self.private)

    def test_manifest_rejects_private_asset_and_other_tag(self):
        tampered = json.loads(json.dumps(self.manifest))
        tampered['builds']['private']['asset'] = self.private.name
        with self.assertRaises(ValueError):
            beta.validate_manifest(tampered)
        with self.assertRaisesRegex(ValueError, 'does not match'):
            beta.validate_manifest(self.manifest, NEXT)

    def test_catalog_reads_small_json_not_zips_and_skips_drafts(self):
        request = Mock()
        request.get.side_effect = [
            SimpleNamespace(status_code=200, json=lambda: [{'tag_name': NEXT, 'draft': True}, self.release]),
            self.response(self.manifest),
        ]
        catalog, problems = beta.fetch_beta_catalog(request)
        self.assertEqual(catalog, [self.manifest])
        self.assertEqual(problems, [])
        self.assertEqual(len(request.get.call_args_list), 2)
        self.assertTrue(request.get.call_args_list[-1].args[0].endswith(beta.MANIFEST_NAME))

    def test_catalog_reports_release_missing_manifest(self):
        request = Mock()
        request.get.return_value = SimpleNamespace(
            status_code=200, json=lambda: [dict(self.release, assets=[])])
        catalog, issues = beta.fetch_beta_catalog(request)
        self.assertEqual(catalog, [])
        self.assertTrue(issues)

    def test_private_and_standard_are_distinct_and_detect_without_download(self):
        app = self.app()
        binary = self.game / 'zeal.asi'
        for variant, contents in [('standard', b'standard binary'), ('private', b'private binary')]:
            with self.subTest(variant=variant):
                binary.write_bytes(contents)
                with patch.dict(NS, fetch_release=Mock(side_effect=AssertionError('No ZIP download expected'))):
                    app.refresh_zeal_binary_version('v1.5.2')
                record = app.ui_versions['Zeal']
                self.assertEqual(record['raw'], TAG)
                self.assertEqual(record['variant'], variant)
                self.assertEqual(record['repo'], beta.REPO)
                self.assertEqual(record['detection'], 'binary_sha256')

    def test_offline_cache_and_local_sidecar_recognize_manual_private(self):
        app = self.app()
        (self.game / 'zeal.asi').write_bytes(b'private binary')
        beta.write_json(self.root / beta.CACHE_NAME, [self.manifest])
        app.fetch_anarky_beta = Mock(side_effect=OSError('offline'))
        with patch.dict(NS, settings_file=str(self.root / 'qp_settings.json')):
            app.refresh_anarky_beta(force=True)
        app.refresh_zeal_binary_version()
        self.assertEqual(app.ui_versions['Zeal']['variant'], 'private')
        (self.root / beta.CACHE_NAME).unlink()
        beta.write_json(self.root / beta.MANIFEST_NAME, self.manifest)
        app.ui_versions = {}
        with patch.dict(NS, settings_file=str(self.root / 'qp_settings.json')):
            app.refresh_anarky_beta(force=True)
        app.refresh_zeal_binary_version()
        self.assertEqual(app.ui_versions['Zeal']['raw'], TAG)

    def test_ambiguous_binary_does_not_guess_version(self):
        other = dict(self.manifest, tag=NEXT)
        match = beta.match_beta_hash([self.manifest, other], self.manifest['builds']['private']['zeal_sha256'])
        self.assertIsNone(match)

    def test_private_stays_on_installed_version_and_never_downloads(self):
        app = self.app()
        (self.game / 'zeal.asi').write_bytes(b'installed beta')
        app.ui_versions = {'Zeal': {'repo': beta.REPO, 'raw': TAG, 'variant': 'private'}}
        app.anarky_beta_tag = NEXT
        app.anarky_private_tag = NEXT
        app.select_default_zeal()
        self.assertEqual(app.selected_zeal_version.get(), 'Anarky Beta (Private): ' + TAG)
        app.check_and_update = Mock()
        app.update_zeal()
        app.check_and_update.assert_not_called()
        self.assertIn('internal', app.log_message.call_args.args[0])

    def test_standard_beta_follows_latest_and_stable_remains_default(self):
        app = self.app()
        (self.game / 'zeal.asi').write_bytes(b'installed beta')
        app.anarky_beta_tag = NEXT
        app.ui_versions = {'Zeal': {'repo': beta.REPO, 'raw': TAG, 'variant': 'standard'}}
        app.select_default_zeal()
        self.assertEqual(app.selected_zeal_version.get(), 'Anarky Beta: ' + NEXT)
        app.ui_versions = {}
        app.selected_zeal_version.set('Latest')
        app.select_default_zeal()
        self.assertEqual(app.selected_zeal_version.get(), 'v1.5.3')

    def test_beta_first_in_menu(self):
        app = self.app()
        app.refresh_anarky_beta = Mock()
        app.zeal_versions = ['v1.5.2']
        app.select_version = Mock()
        menu = Mock()
        tk = SimpleNamespace(Menu=lambda *a, **kw: menu, TclError=RuntimeError)
        with patch.dict(NS, tk=tk):
            app.show_version_dropdown('Zeal', MagicMock())
        first = menu.add_command.call_args_list[0].kwargs
        self.assertEqual(first['label'], 'Anarky Beta: ' + TAG)

    def test_standard_install_verifies_hashes_and_cleans_temporary_zip(self):
        app = self.app()
        temp_paths = []
        def download(asset, directory):
            self.assertEqual(asset['name'], self.standard.name)
            dest = Path(directory) / 'download.zip'
            dest.write_bytes(self.standard.read_bytes())
            temp_paths.append(dest)
            return dest
        app._download_asset = download
        app.selected_zeal_version.set('Anarky Beta: ' + TAG)
        with patch.dict(NS, fetch_release=Mock(return_value=self.release),
                        read_release_manifest=Mock(return_value=self.manifest)):
            app.update_zeal()
        self.assertEqual((self.game / 'zeal.asi').read_bytes(), b'standard binary')
        self.assertEqual(app.ui_versions['Zeal']['variant'], 'standard')
        self.assertTrue(temp_paths and not any(p.exists() for p in temp_paths))
        self.assertEqual(list(self.game.glob('*.zip')), [])

    def test_wrong_beta_zip_fails_before_install_and_cleans_temporary_zip(self):
        app = self.app()
        binary = self.game / 'zeal.asi'
        binary.write_bytes(b'old')
        temp_paths = []
        def download(asset, directory):
            dest = Path(directory) / 'download.zip'
            dest.write_bytes(self.private.read_bytes())
            temp_paths.append(dest)
            return dest
        app._download_asset = download
        with patch.dict(NS, fetch_release=Mock(return_value=self.release),
                        read_release_manifest=Mock(return_value=self.manifest)):
            self.assertFalse(app.check_and_update('Zeal', TAG, beta.REPO, str(self.game)))
        self.assertEqual(binary.read_bytes(), b'old')
        self.assertIn('hash', app.last_update_error)
        self.assertTrue(temp_paths and not any(p.exists() for p in temp_paths))
        self.assertEqual(list(self.game.glob('*.zip')), [])

    def test_official_success_and_failure_leave_no_download_zips(self):
        app = self.app()
        temp_paths = []
        def download(asset, directory):
            dest = Path(directory) / 'download.zip'
            dest.write_bytes(self.standard.read_bytes())
            temp_paths.append(dest)
            return dest
        app._download_asset = download
        release = {'tag_name': 'v1.5.2', 'assets': [{'name': 'Zeal.zip', 'browser_download_url': 'https://example.invalid/Zeal.zip'}]}
        with patch.dict(NS, fetch_release=Mock(return_value=release)):
            self.assertTrue(app.check_and_update('Zeal', 'v1.5.2', 'CoastalRedwood/Zeal', str(self.game)))
            with patch.dict(NS, install_release_zip=Mock(side_effect=OSError('simulated install failure'))):
                self.assertFalse(app.check_and_update('Zeal', 'v1.5.2', 'CoastalRedwood/Zeal', str(self.game)))
        self.assertEqual(len(temp_paths), 2)
        self.assertTrue(not any(p.exists() for p in temp_paths))
        self.assertEqual(list(self.game.glob('*.zip')), [])

    def test_standard_unpublished_newer_build_does_not_default_to_older_release(self):
        app = self.app()
        (self.game / 'zeal.asi').write_bytes(b'installed beta')
        app.ui_versions = {'Zeal': {'repo': beta.REPO, 'raw': NEXT, 'variant': 'standard'}}
        app.select_default_zeal()
        self.assertEqual(app.selected_zeal_version.get(), 'Anarky Beta: ' + NEXT)

    def test_private_update_notice_does_not_select_public_standard(self):
        app = self.app()
        app.ui_versions = {'Zeal': {'repo': beta.REPO, 'raw': TAG, 'variant': 'private', 'detection': 'binary_sha256'},
                           'QuarmTool': {'raw': 'v1.1.8.1'}}
        app.selected_quarmtool_version = Var('Latest')
        app.quarmplus_version_var = Var('Unknown')
        app.anarky_beta_tag = NEXT
        app.anarky_private_tag = NEXT
        app.refresh_anarky_beta = Mock()
        app.refresh_zeal_binary_version = Mock()
        app.is_zeal_installed = lambda: True
        app.is_quarmtool_installed = lambda: True
        app.is_kaichofx_installed = lambda: False
        app.get_cached_version = lambda key, callback: {'full': ['v1.5.2']} if key == 'zeal_versions' else ['v1.1.8.1']
        app.refresh_quarmplus_versions = lambda: setattr(app, 'quarmplus_releases', [])
        updates = app._check_all_updates()
        self.assertEqual(updates, ['Anarky Beta (Private) — newer internal build; install manually'])
        self.assertEqual(app.selected_zeal_version.get(), 'Anarky Beta (Private): ' + TAG)

    def test_official_verify_download_is_removed_after_check(self):
        app = self.app()
        binary = self.game / 'zeal.asi'
        binary.write_bytes(b'standard binary')
        app.anarky_beta_fingerprints = []
        temp_paths = []
        def download(asset, directory):
            dest = Path(directory) / 'download.zip'
            dest.write_bytes(self.standard.read_bytes())
            temp_paths.append(dest)
            return dest
        app._download_asset = download
        release = {'tag_name': 'v1.5.2', 'assets': [{'name': 'Zeal.zip', 'browser_download_url': 'https://example.invalid/Zeal.zip'}]}
        with patch.dict(NS, fetch_release=Mock(return_value=release)):
            app.refresh_zeal_binary_version('v1.5.2')
        self.assertEqual(app.ui_versions['Zeal']['detection'], 'binary_sha256')
        self.assertEqual(len(temp_paths), 1)
        self.assertFalse(temp_paths[0].exists())
        self.assertEqual(list(self.game.glob('*.zip')), [])
