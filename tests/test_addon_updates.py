"""Offline regression coverage for clean, unknown, current and outdated addons."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_regressions import App, NS, Var
from quarmplus_support import release_is_newer
import quarmplus_self_update as self_update

class AddonUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.game = self.root / 'game'
        self.tool = self.root / 'tool'
        self.companion = self.root / 'companion'
        for path in (self.game, self.tool, self.companion):
            path.mkdir()
        self.app = App.__new__(App)
        a = self.app
        a.zeal_dir = Var('')
        a.quarmtool_dir = Var('')
        a.pqcompanion_dir = Var('')
        a.ui_versions = {}
        a.version_cache = {}
        a.selected_zeal_version = Var('Latest')
        a.selected_quarmtool_version = Var('Latest')
        a.selected_quarmplus_version = Var(NS['APP_VERSION'])
        a.quarmplus_version_var = Var('Unknown')
        a.anarky_beta_tag = 'v1.5.2-beta28'
        a.anarky_private_tag = 'v1.5.2-beta28'
        a.refresh_anarky_beta = Mock()
        a.refresh_zeal_binary_version = Mock()
        a.refresh_quarmplus_versions = lambda: setattr(a, 'quarmplus_releases', [])
        a.log_message = Mock()
        a.update_progress = Mock()
        a._operation_busy = False
        a.update_dir_buttons = Mock()
        a.update_ui_selection = Mock()
        for attr in ('zeal_update_button', 'quarmtool_update_button',
                     'quarmplus_update_button', 'kaichofx_button', 'patcher_button', 'pqcompanion_button'):
            setattr(a, attr, Mock())
        self.zeal_tags = ['v1.5.2']
        self.tool_tags = ['v1.1.8.1']
        def cached(key, fetch):
            return {'full': self.zeal_tags} if key == 'zeal_versions' else self.tool_tags
        a.get_cached_version = cached
        self.effects_release = Mock(return_value={'tag_name': 'version_4b_May2026'})
        patches = patch.dict(NS, fetch_release=self.effects_release, ANARKY_PRIVATE_PREFIX='Anarky Beta (Private): ')
        patches.start()
        self.addCleanup(patches.stop)

    def configured(self):
        self.app.zeal_dir.set(str(self.game))
        self.app.quarmtool_dir.set(str(self.tool))
        self.app.pqcompanion_dir.set(str(self.companion))
        (self.game / 'eqgame.exe').touch()

    def installed(self):
        self.configured()
        (self.game / 'zeal.asi').touch()
        (self.tool / 'QuarmTool.exe').touch()

    def effects(self, tag):
        self.configured()
        folder = self.game / 'SpellEffects'
        folder.mkdir(exist_ok=True)
        (folder / 'effect.tga').touch()
        self.app.ui_versions['KaichoFX'] = {'raw': tag}

    def test_clean_qa_lists_no_updates_but_offers_install(self):
        a = self.app
        a.check_and_install_updates()
        self.assertIn('No addon updates available.', [c.args[0] for c in a.log_message.call_args_list])
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['text'], 'Install Zeal (v1.5.2)')
        self.assertEqual(a.quarmtool_update_button.config.call_args.kwargs['text'], 'Install QuarmTool (v1.1.8.1)')
        self.assertEqual(a.kaichofx_button.config.call_args.kwargs['text'], 'Install KaichoFX')
        self.assertEqual(a.patcher_button.config.call_args.kwargs['text'], 'Install Quarm Patcher')
        self.assertEqual(a.pqcompanion_button.config.call_args.kwargs['text'], 'Download PQ Companion')
        for button in (a.zeal_update_button, a.quarmtool_update_button, a.kaichofx_button,
                       a.patcher_button, a.pqcompanion_button):
            self.assertEqual(button.config.call_args.kwargs['bg'], '#FF4040')
        self.assertEqual(a.quarmplus_update_button.config.call_args.kwargs['bg'], '#0078D4')
        self.effects_release.assert_not_called()

    def test_configured_but_missing_addons_ignore_stale_records(self):
        self.configured()
        a = self.app
        a.ui_versions = {'Zeal': {'raw': 'v1.5.2-beta27', 'repo': NS['ANARKY_ZEAL_REPO'], 'variant': 'private'},
                         'QuarmTool': {'raw': 'v1.0'}, 'KaichoFX': {'raw': 'version_4a'}}
        a.version_cache['kaichofx'] = ({'tag_name': 'version_4b'}, 0)
        self.assertEqual(a._check_all_updates(), [])
        self.assertEqual(a.selected_zeal_version.get(), 'v1.5.2')
        self.assertNotIn('kaichofx', a.version_cache)
        a.update_kaichofx_button()
        self.assertEqual(a.kaichofx_button.config.call_args.kwargs['text'], 'Install KaichoFX')
        self.effects_release.assert_not_called()

    def test_same_named_directories_are_not_binaries(self):
        self.configured()
        for path in (self.game / 'zeal.asi', self.game / 'eqemupatcher.exe',
                     self.tool / 'QuarmTool.exe', self.companion / 'PQ Companion.exe'):
            path.mkdir()
        a = self.app
        self.assertFalse(a.is_zeal_installed())
        self.assertFalse(a.is_quarmtool_installed())
        self.assertFalse(a.is_quarm_patcher_installed())
        self.assertFalse(a.is_pqcompanion_installed())
        self.assertEqual(a._check_all_updates(), [])

    def test_offline_empty_catalog_never_marks_missing_addons_as_updates(self):
        self.zeal_tags.clear()
        self.tool_tags.clear()
        self.assertEqual(self.app._check_all_updates(), [])

    def test_unknown_installed_versions_are_not_updates(self):
        self.installed()
        a = self.app
        for raw in (None, '', 'Unknown', '0.0.0', 'not-a-version'):
            with self.subTest(raw=raw):
                a.ui_versions = {'Zeal': {'raw': raw}, 'QuarmTool': {'raw': raw}}
                self.assertEqual(a._check_all_updates(), [])
                a.update_zeal_button()
                a.update_quarmtool_button()
                self.assertEqual(a.zeal_update_button.config.call_args.kwargs['text'], 'Zeal (version unknown)')
                self.assertEqual(a.quarmtool_update_button.config.call_args.kwargs['text'], 'QuarmTool (version unknown)')
                self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#666666')
                self.assertEqual(a.quarmtool_update_button.config.call_args.kwargs['bg'], '#666666')

    def test_valid_outdated_current_and_ahead_versions(self):
        self.installed()
        a = self.app
        for z, q, expected in [('v1.5.1', 'v1.1.8', ['Zeal', 'QuarmTool']),
                               ('v1.5.2', '1.1.8.1', []),
                               ('v1.5.3', 'v1.1.8.2', [])]:
            with self.subTest(z=z, q=q):
                a.ui_versions = {'Zeal': {'raw': z}, 'QuarmTool': {'raw': q}}
                self.assertEqual(a._check_all_updates(), expected)
                a.update_zeal_button()
                a.update_quarmtool_button()
                for name, b in [('Zeal', a.zeal_update_button), ('QuarmTool', a.quarmtool_update_button)]:
                    self.assertEqual(b.config.call_args.kwargs['text'].startswith('Update '), name in expected)
                    color = '#FFFF00' if name in expected else ('#FF9913' if z == 'v1.5.3' else '#0078D4')
                    self.assertEqual(b.config.call_args.kwargs['bg'], color)

    def test_beta_invalid_or_unverified_unknown_not_updates(self):
        self.installed()
        a = self.app
        for raw, detection in [('broken', 'binary_sha256'), (None, 'unknown'), ('v1.5.2-beta27', 'unknown')]:
            a.ui_versions = {'Zeal': {'raw': raw, 'detection': detection, 'repo': NS['ANARKY_ZEAL_REPO']}}
            self.assertEqual(a._check_all_updates(), [])

    def test_beta_standard_channel_update(self):
        self.installed()
        a = self.app
        a.ui_versions = {'Zeal': {'raw': 'v1.5.2-beta27', 'repo': NS['ANARKY_ZEAL_REPO'],
                                  'variant': 'standard', 'detection': 'binary_sha256'}}
        self.assertEqual(a._check_all_updates(), ['Anarky Beta'])
        a.update_zeal_button()
        self.assertTrue(a.zeal_update_button.config.call_args.kwargs['text'].startswith('Update Beta:'))
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#FFFF00')

    def test_kaichofx_unknown_older_same_and_newer(self):
        a = self.app
        for raw, expected in [('Unknown', []), ('version_4a_May2026', ['KaichoFX']),
                              ('version_4b_May2026', []), ('version_4c_May2026', [])]:
            with self.subTest(raw=raw):
                self.effects(raw)
                self.assertEqual(a._check_all_updates(), expected)
                a.update_kaichofx_button()
                self.assertEqual(a.kaichofx_button.config.call_args.kwargs['text'] == 'Update KaichoFX', bool(expected))
                self.assertEqual(a.kaichofx_button.config.call_args.kwargs['bg'],
                                 '#FFFF00' if expected else ('#666666' if raw == 'Unknown' else '#0078D4'))

    def test_kaichofx_failed_refresh_does_not_reuse_stale_update(self):
        self.effects('version_4a')
        self.assertEqual(self.app._check_all_updates(), ['KaichoFX'])
        self.effects_release.side_effect = OSError('offline')
        self.assertEqual(self.app._check_all_updates(), [])
        self.app.update_kaichofx_button()
        self.assertNotEqual(self.app.kaichofx_button.config.call_args.kwargs['text'], 'Update KaichoFX')
        self.assertEqual(self.app.kaichofx_button.config.call_args.kwargs['bg'], '#666666')

    def test_manual_addons_presence_does_not_claim_update(self):
        self.configured()
        (self.game / 'eqemupatcher.exe').touch()
        (self.companion / 'PQ Companion.exe').touch()
        a = self.app
        self.assertTrue(a.is_quarm_patcher_installed())
        self.assertTrue(a.is_pqcompanion_installed())
        self.assertEqual(a._check_all_updates(), [])
        a.update_patcher_button()
        a.update_pqcompanion_button()
        self.assertIn('☑', a.patcher_button.config.call_args.kwargs['text'])
        self.assertIn('☑', a.pqcompanion_button.config.call_args.kwargs['text'])
        self.assertEqual(a.patcher_button.config.call_args.kwargs['bg'], '#0078D4')
        self.assertEqual(a.pqcompanion_button.config.call_args.kwargs['bg'], '#0078D4')

    def test_self_update_is_independent_of_addon_directories(self):
        a = self.app
        def refresh():
            a.quarmplus_releases = [{'tag': 'v1.4', 'key': self_update.version_key('v1.4'), 'asset': {'name': 'QuarmPlus.exe'}}]
        a.refresh_quarmplus_versions = refresh
        self.assertEqual(a._check_all_updates(), ['QuarmPlus v1.4'])

    def test_unknown_and_unordered_release_tags_do_not_prove_updates(self):
        for record in ({}, None, {'raw': 'Unknown'}, {'raw': 'manual'}, {'raw': '0.0.0'},
                       {'raw': 'version_4c_May2026'}, {'raw': 'v1.0', 'detection': 'unknown'}):
            self.assertFalse(release_is_newer('version_4b_May2026', record))
        self.assertFalse(release_is_newer('different-opaque-tag', {'raw': 'old-opaque-tag'}))
        self.assertFalse(release_is_newer('Unknown', {'raw': 'v1.0'}))

    def test_beta_install_switch_and_downgrade_colors(self):
        a = self.app
        a.selected_zeal_version.set('Anarky Beta: v1.5.2-beta28')
        a.update_zeal_button()
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#FF4040')
        self.installed()
        a.ui_versions['Zeal'] = {'raw': 'v1.5.2'}
        a.update_zeal_button()
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#FF9913')
        a.ui_versions['Zeal'] = {'raw': 'v1.5.2-beta28', 'repo': NS['ANARKY_ZEAL_REPO'],
                                 'variant': 'standard', 'detection': 'binary_sha256'}
        a.update_zeal_button()
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#0078D4')
        a.selected_zeal_version.set('Anarky Beta: v1.5.2-beta27')
        a.update_zeal_button()
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#FF9913')

    def test_private_zeal_color_respects_manual_update(self):
        self.installed()
        a = self.app
        a.ui_versions['Zeal'] = {'raw': 'v1.5.2-beta27', 'repo': NS['ANARKY_ZEAL_REPO'],
                                 'variant': 'private', 'detection': 'binary_sha256'}
        self.assertEqual(a._check_all_updates(), ['Anarky Beta (Private) — newer internal build; install manually'])
        a.update_zeal_button()
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#FFFF00')
        a.anarky_private_tag = 'v1.5.2-beta27'
        a.update_zeal_button()
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#0078D4')

    def test_directory_selection_matches_red_and_blue_palette(self):
        a = self.app
        for attr in ('dir_zeal_button', 'dir_quarmtool_button', 'dir_pqcompanion_button'):
            setattr(a, attr, Mock())
        App.update_dir_buttons(a)
        for b in (a.dir_zeal_button, a.dir_quarmtool_button, a.dir_pqcompanion_button):
            self.assertEqual(b.config.call_args.kwargs['bg'], '#FF4040')
        self.configured()
        App.update_dir_buttons(a)
        for b in (a.dir_zeal_button, a.dir_quarmtool_button, a.dir_pqcompanion_button):
            self.assertEqual(b.config.call_args.kwargs['bg'], '#0078D4')

    def test_newer_official_notice_does_not_switch_beta_or_report_update(self):
        self.installed()
        a = self.app
        a.status_label = Mock()
        a.anarky_beta_tag = a.anarky_private_tag = 'v1.5.2-beta28'
        self.zeal_tags[:] = ['v1.6.0', 'v1.5.2']
        for variant in ('standard', 'private'):
            with self.subTest(variant=variant):
                a.ui_versions = {'Zeal': {'raw': 'v1.5.2-beta28', 'repo': NS['ANARKY_ZEAL_REPO'],
                                          'variant': variant, 'detection': 'binary_sha256'},
                                 'QuarmTool': {'raw': 'v1.1.8.1'}}
                self.assertEqual(a._check_all_updates(), [])
                a.update_zeal_button()
                expected = 'Official Zeal v1.6.0 available.\nYou are on AnarKy Beta release 28' + (' (Private)' if variant == 'private' else '') + '.'
                a.status_label.config.assert_called_with(text=expected, fg='#ADD8E6')
                self.assertTrue(a.selected_zeal_version.get().endswith('v1.5.2-beta28'))
                self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#0078D4')
                # Selecting a stable version is still an explicit channel switch.
                a.selected_zeal_version.set('v1.6.0')
                a.update_zeal_button()
                self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#FF9913')
                self.assertEqual(a.official_zeal_notice, expected)

    def test_official_notice_uses_actual_installed_beta_not_selected_beta(self):
        self.installed()
        a = self.app
        a.status_label = Mock()
        a.ui_versions = {'Zeal': {'raw': 'v1.5.2-beta27', 'repo': NS['ANARKY_ZEAL_REPO'],
                                  'variant': 'standard', 'detection': 'binary_sha256'}}
        self.zeal_tags[:] = ['v1.6.0']
        self.assertEqual(a._check_all_updates(), ['Anarky Beta'])
        a.update_zeal_button()
        self.assertIn('Beta release 27.', a.official_zeal_notice)
        self.assertEqual(a.zeal_update_button.config.call_args.kwargs['bg'], '#FFFF00')

    def test_official_notice_clears_when_offline_same_base_or_on_stable(self):
        self.installed()
        a = self.app
        a.status_label = Mock()
        a.ui_versions = {'Zeal': {'raw': 'v1.5.2-beta28', 'repo': NS['ANARKY_ZEAL_REPO'],
                                  'variant': 'standard', 'detection': 'binary_sha256'}}
        for latest, shown in [('v1.6.0', True), ('v1.5.2', False), ('v1.5.1', False), ('Unknown', False), ('v1.6.0-beta1', False)]:
            with self.subTest(latest=latest):
                a.update_official_zeal_notice(latest)
                self.assertEqual(bool(a.official_zeal_notice), shown)
        a.ui_versions['Zeal'] = {'raw': 'v1.6.0', 'repo': 'CoastalRedwood/Zeal', 'detection': 'binary_sha256'}
        a.update_official_zeal_notice('v1.6.1')
        a.status_label.config.assert_called_with(text='', fg='#ADD8E6')
        a.ui_versions['Zeal'] = {'raw': 'v1.5.2-beta28', 'repo': NS['ANARKY_ZEAL_REPO'], 'detection': 'unknown'}
        a.update_official_zeal_notice('v1.6.0')
        self.assertEqual(a.official_zeal_notice, '')
