import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile
import quarmplus_support as support
from test_regressions import App, NS, Var


class ZealDetectionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.binary = self.root / 'zeal.asi'
        self.binary.write_bytes(b'new Zeal binary')
        self.digest = support.file_sha256(self.binary)
        self.old = {'raw':'1.4.8', 'normalized':'1.4.8'}

    def test_recognized_binary_overrides_stale_json(self):
        with patch.dict(support.ZEAL_RELEASE_HASHES, {self.digest:'v1.5.2'}):
            record = support.zeal_binary_record(self.binary, self.old)
        self.assertEqual(record['raw'], 'v1.5.2')
        self.assertEqual(record['binary_sha256'], self.digest)
        self.assertEqual(record['detection'], 'binary_sha256')
        self.assertEqual(self.old['raw'], '1.4.8')

    def test_matching_saved_fingerprint_works_offline(self):
        saved = dict(self.old, binary_sha256=self.digest)
        record = support.zeal_binary_record(self.binary, saved)
        self.assertEqual(record['raw'], '1.4.8')
        self.assertEqual(record['detection'], 'binary_sha256')

    def test_legacy_json_is_explicit_unverified_fallback(self):
        record = support.zeal_binary_record(self.binary, self.old)
        self.assertEqual(record['raw'], '1.4.8')
        self.assertEqual(record['detection'], 'settings_json')
        self.assertNotIn('binary_sha256', record)

    def test_changed_file_invalidates_previous_verified_version(self):
        record = support.zeal_binary_record(self.binary, dict(self.old, binary_sha256='0'*64))
        self.assertEqual(record['detection'], 'unknown')
        self.assertEqual(record['raw'], 'Unknown')

    def test_archive_hash_does_not_extract_files(self):
        archive = self.root / 'release.zip'
        with zipfile.ZipFile(archive, 'w') as package:
            package.writestr('wrapper/zeal.asi', self.binary.read_bytes())
        self.assertEqual(support.zeal_archive_sha256(archive), self.digest)
        self.assertFalse((self.root / 'wrapper').exists())
        with zipfile.ZipFile(archive, 'a') as package:
            package.writestr('another/zeal.asi', b'other')
        with self.assertRaises(ValueError):support.zeal_archive_sha256(archive)

    def app(self):
        app = App.__new__(App)
        app.zeal_dir = Var(str(self.root))
        app.ui_versions = {'Zeal':dict(self.old)}
        app.save_settings = Mock(return_value=True)
        app.log_message = Mock()
        return app

    def test_official_download_match_updates_record_without_installing(self):
        app = self.app()
        archive = self.root / 'release.zip'
        with zipfile.ZipFile(archive, 'w') as package:package.writestr('zeal.asi', self.binary.read_bytes())
        app._download_asset = Mock(return_value=archive)
        release = {'tag_name':'v1.5.2', 'assets':[]}
        with patch.dict(NS, fetch_release=Mock(return_value=release), select_zip_asset=Mock(return_value={})):
            app.refresh_zeal_binary_version('v1.5.2')
            app.refresh_zeal_binary_version('v1.5.2')
        self.assertEqual(app.ui_versions['Zeal']['raw'], 'v1.5.2')
        self.assertEqual(app.ui_versions['Zeal']['detection'], 'binary_sha256')
        app._download_asset.assert_called_once()
        self.assertEqual(self.binary.read_bytes(), b'new Zeal binary')
        app.save_settings.assert_called_once()

    def test_network_failure_does_not_restore_stale_verified_tag(self):
        app = self.app()
        app.ui_versions['Zeal']['binary_sha256'] = '0'*64
        with patch.dict(NS, fetch_release=Mock(side_effect=OSError('offline'))):
            app.refresh_zeal_binary_version('v1.5.2')
        self.assertEqual(app.ui_versions['Zeal']['raw'], 'Unknown')
        self.assertEqual(app.ui_versions['Zeal']['detection'], 'unknown')

    def test_archive_mismatch_never_claims_latest_installed(self):
        app = self.app()
        archive = self.root / 'release.zip'
        with zipfile.ZipFile(archive, 'w') as package:package.writestr('zeal.asi', b'different official binary')
        app._download_asset = Mock(return_value=archive)
        with patch.dict(NS, fetch_release=Mock(return_value={'tag_name':'v1.5.2'}), select_zip_asset=Mock(return_value={})):
            app.refresh_zeal_binary_version('v1.5.2')
        self.assertEqual(app.ui_versions['Zeal']['raw'], '1.4.8')
        self.assertEqual(app.ui_versions['Zeal']['detection'], 'settings_json')
        self.assertNotIn('binary_sha256', app.ui_versions['Zeal'])

    def test_saved_opaque_beta_tag_retains_verified_provenance(self):
        saved = {'raw':'Zeal_1.5.2_Beta27', 'repo':'AnarKyx01/Zeal', 'binary_sha256':self.digest}
        record = support.zeal_binary_record(self.binary, saved)
        self.assertEqual(record['raw'], saved['raw'])
        self.assertEqual(record['repo'], 'AnarKyx01/Zeal')
        self.assertEqual(record['detection'], 'binary_sha256')

    def test_known_official_hash_overrides_beta_provenance(self):
        saved = {'raw':'v1.5.2-beta27', 'repo':'AnarKyx01/Zeal', 'binary_sha256':self.digest}
        with patch.dict(support.ZEAL_RELEASE_HASHES, {self.digest:'v1.5.2'}):
            record = support.zeal_binary_record(self.binary, saved)
        self.assertEqual(record['raw'], 'v1.5.2')
        self.assertNotIn('repo', record)
