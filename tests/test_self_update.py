import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import quarmplus_self_update as u


def digest(data): return hashlib.sha256(data).hexdigest()

def release(tag, with_checksum=True, **kw):
    url = f'https://github.com/{u.REPO}/releases/download/{tag}/'
    asset = {'name':u.EXE, 'browser_download_url':url+u.EXE, 'size':20}
    if with_checksum: asset['digest'] = 'sha256:' + 'a'*64
    return {'tag_name':tag, 'assets':[asset], **kw}


class CatalogTests(unittest.TestCase):
    def test_sort_numeric_filter_prereleases_and_missing_checksum(self):
        rows = [release('v1.2'), release('v1.10'), release('v1.9'), release('v2.0', False), release('v3.0', prerelease=True), release('v4.0', draft=True), release('garbage')]
        http = Mock(); http.get.return_value = SimpleNamespace(status_code=200, json=lambda: rows)
        result = u.fetch_catalog(http)
        self.assertEqual([e['tag'] for e in result], ['v2.0','v1.10','v1.9','v1.2'])
        self.assertIsNone(result[0]['asset']); self.assertTrue(result[1]['asset'])
        self.assertEqual(u.version_key('v1.3'), u.version_key('1.3.0'))
    def test_refuses_wrong_repository_and_duplicate_assets(self):
        r = release('v1.4'); r['assets'][0]['browser_download_url'] = 'https://evil.invalid/QuarmPlus.exe'
        self.assertIsNone(u.release_entry(r)['asset'])
        r = release('v1.4'); r['assets'] *= 2
        self.assertIsNone(u.release_entry(r)['asset'])
    def test_valid_checksum_file_forms_and_invalid(self):
        for raw in [b'a'*64, b'a'*64+b'  QuarmPlus.exe\n', b'a'*64+b' *QuarmPlus.exe\n']:
            self.assertEqual(u.parse_checksum(raw),'a'*64)
        for raw in [b'a'*64+b'  Other.exe', b'a'*4097, b'a'*63, b'bad']:
            with self.assertRaises(ValueError): u.parse_checksum(raw)
    def test_digest_and_sidecar_must_match(self):
        r=release('v1.4'); r['assets'].append({'name': u.CHECKSUM, 'browser_download_url':f'https://github.com/{u.REPO}/releases/download/v1.4/{u.CHECKSUM}'})
        response=Mock(status_code=200,url='https://release-assets.githubusercontent.com/file');response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False);response.iter_content.return_value=[b'b'*64]
        with self.assertRaisesRegex(ValueError,'disagree'):u.expected_hash(Mock(get=Mock(return_value=response)),u.release_entry(r))


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.target=self.root/u.EXE;self.old=b'MZold';self.new=b'MZnew';self.target.write_bytes(self.old)
        self.stage=self.root/(u.STAGE_PREFIX+'test');self.stage.mkdir();self.worker=self.stage/'worker.exe';self.worker.write_bytes(self.old)
        (self.stage/'incoming.exe').write_bytes(self.new)
        (self.stage/'job.json').write_text(json.dumps(dict(pid=42,target=u.EXE,old=digest(self.old),new=digest(self.new),size=len(self.new),tag='v1.4',nonce='a'*32)))
        self.wait=Mock();self.smoke=Mock();self.launch=Mock();self.monitor=Mock();self.stop=Mock();self.relaunch=Mock()
    def apply(self): return u.apply_update(self.stage,self.worker,wait=self.wait,smoke=self.smoke,launch=self.launch,monitor=self.monitor,stop=self.stop,relaunch=self.relaunch)
    def test_update_backup_and_cleanup(self):
        self.assertEqual(self.apply(),self.target);self.assertEqual(self.target.read_bytes(),self.new)
        self.assertEqual((self.root/(u.EXE+'.bak')).read_bytes(),self.old);self.wait.assert_called_once_with(42);self.smoke.assert_called_once();self.assertEqual(self.launch.call_args.args[0],self.target)
        self.assertEqual(self.launch.call_args.args[1][u.HEALTH_TOKEN],'a'*32)
        self.monitor.assert_called_once_with(self.launch.return_value,self.stage,'a'*32,True)
        self.relaunch.assert_not_called()
        u.cleanup_completed(self.target);self.assertFalse(self.stage.exists())
    def test_hash_mismatch_preserves_installed(self):
        (self.stage/'incoming.exe').write_bytes(b'MZbad')
        with self.assertRaises(ValueError):self.apply()
        self.assertEqual(self.target.read_bytes(),self.old);self.launch.assert_not_called()
    def test_smoke_failure_preserves_installed(self):
        self.smoke.side_effect=RuntimeError('bad bundled startup')
        with self.assertRaises(RuntimeError):self.apply()
        self.assertEqual(self.target.read_bytes(),self.old);self.launch.assert_not_called()
    def test_launch_failure_rolls_back(self):
        self.launch.side_effect=OSError('launch failed')
        with self.assertRaisesRegex(RuntimeError,'restored and relaunched'):self.apply()
        self.assertEqual(self.target.read_bytes(),self.old);self.assertFalse((self.stage/'completed').exists())
    def test_timeout_restores_and_relaunches(self):
        self.monitor.side_effect=TimeoutError('startup timeout')
        with self.assertRaisesRegex(RuntimeError,'restored and relaunched'): self.apply()
        self.assertEqual(self.target.read_bytes(),self.old)
        self.stop.assert_called_once_with(self.launch.return_value,self.target)
        self.relaunch.assert_called_once_with(self.target)
        self.assertFalse((self.stage/'completed').exists())
        self.assertEqual((self.root/(u.EXE+'.bak')).read_bytes(),self.old)
    def test_early_exit_restores_and_relaunches(self):
        self.monitor.side_effect=RuntimeError('early exit')
        with self.assertRaisesRegex(RuntimeError,'restored and relaunched'): self.apply()
        self.assertEqual(self.target.read_bytes(),self.old)
        self.relaunch.assert_called_once_with(self.target)
    def test_failed_stop_preserves_backup_for_manual_recovery(self):
        self.monitor.side_effect=TimeoutError('startup timeout')
        self.stop.side_effect=OSError('cannot stop')
        with self.assertRaisesRegex(RuntimeError,'Automatic rollback failed'): self.apply()
        self.assertEqual((self.root/(u.EXE+'.bak')).read_bytes(),self.old)
        self.relaunch.assert_not_called()
    def test_legacy_downgrade_uses_survival_check(self):
        job=json.loads((self.stage/'job.json').read_text());job['tag']='v1.2'
        (self.stage/'job.json').write_text(json.dumps(job))
        self.apply()
        self.assertNotIn(u.HEALTH_TOKEN,self.launch.call_args.args[1])
        self.monitor.assert_called_once_with(self.launch.return_value,self.stage,'a'*32,False)
    def test_health_ack_validates_binary_and_nonce(self):
        with self.assertRaises(ValueError): u.acknowledge_startup(self.target,self.stage,'a'*32)
        self.target.write_bytes(self.new)
        with self.assertRaises(ValueError): u.acknowledge_startup(self.target,self.stage,'b'*32)
        u.acknowledge_startup(self.target,self.stage,'a'*32)
        self.assertEqual((self.stage/'health.ok').read_text(),'a'*32)
        p=Mock();p.poll.return_value=None
        u.wait_for_health(p,self.stage,'a'*32)
    def test_health_monitor_rejects_wrong_token_timeout_and_crash(self):
        p=Mock();p.poll.return_value=None
        (self.stage/'health.ok').write_text('b'*32)
        with self.assertRaises(TimeoutError): u.wait_for_health(p,self.stage,'a'*32,timeout=0)
        p.poll.return_value=1
        with self.assertRaisesRegex(RuntimeError,'exited'): u.wait_for_health(p,self.stage,'a'*32)
    def test_health_context_consumed_and_not_inherited(self):
        with patch.dict('os.environ',{u.HEALTH_DIR:str(self.stage),u.HEALTH_TOKEN:'a'*32}):
            self.assertNotIn(u.HEALTH_TOKEN,u.fresh_env())
            self.assertEqual(u.take_health_context(),(str(self.stage),'a'*32))
            self.assertIsNone(u.take_health_context())
    def test_changed_original_not_overwritten(self):
        self.target.write_bytes(b'MZchanged')
        with self.assertRaisesRegex(ValueError,'changed'):self.apply()
        self.assertEqual(self.target.read_bytes(),b'MZchanged')
    def test_worker_cannot_target_other_file(self):
        job=json.loads((self.stage/'job.json').read_text());job['target']='other.exe';(self.stage/'job.json').write_text(json.dumps(job))
        with self.assertRaises(ValueError):self.apply()
        self.assertEqual(self.target.read_bytes(),self.old)


# The real UI methods can be exercised without Tk, dependency packages or a display.
class ButtonTests(unittest.TestCase):
    def setUp(self):
        import ast
        tree = ast.parse((Path(__file__).resolve().parents[1] / 'QuarmPlus.py').read_text(encoding='utf-8'))
        app = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ModernLoadingScreen')
        methods = [n for n in app.body if isinstance(n, ast.FunctionDef) and n.name in {'refresh_quarmplus_versions', 'update_quarmplus_button', 'status_palette',
                                                                                                       'status_button_style', 'set_status_button'}]
        ns = dict(self_update=u, APP_VERSION='v1.3', requests=Mock())
        exec(compile(ast.Module(body=methods, type_ignores=[]), 'button-test', 'exec'), ns)
        self.refresh, self.update = ns['refresh_quarmplus_versions'], ns['update_quarmplus_button']
        class Value:
            def __init__(self,v): self.v=v
            def get(self): return self.v
            def set(self,v): self.v=v
        self.app = SimpleNamespace(quarmplus_update_button=Mock(), selected_quarmplus_version=Value('v1.3'), quarmplus_version_var=Value('Unknown'))
        self.app.status_palette = ns['status_palette']
        self.app.status_button_style = lambda state: ns['status_button_style'](self.app, state)
        self.app.set_status_button = lambda button, text, state: ns['set_status_button'](self.app, button, text, state)
    def test_newer_yellow_current_blue_older_orange(self):
        for tag,color in [('v1.4','#FFFF00'), ('v1.3','#0078D4'), ('v1.2','#FF9913')]:
            self.app.selected_quarmplus_version.set(tag);self.update(self.app)
            self.assertEqual(self.app.quarmplus_update_button.config.call_args.kwargs['bg'],color)
    def test_new_version_auto_selected_but_unverified_not_selected(self):
        with patch.object(u,'fetch_catalog',return_value=[u.release_entry(release('v1.4'))]):self.refresh(self.app)
        self.assertEqual(self.app.selected_quarmplus_version.get(),'v1.4')
        with patch.object(u,'fetch_catalog',return_value=[u.release_entry(release('v1.5', False))]):self.refresh(self.app)
        self.assertEqual(self.app.selected_quarmplus_version.get(),'v1.3')
    def test_failed_refresh_clears_stale_selection(self):
        self.app.selected_quarmplus_version.set('v1.4')
        with patch.object(u,'fetch_catalog',side_effect=RuntimeError('offline')):
            with self.assertRaises(RuntimeError):self.refresh(self.app)
        self.assertEqual(self.app.selected_quarmplus_version.get(),'v1.3')
        self.assertEqual(self.app.quarmplus_releases,[])

class ApprovalTests(unittest.TestCase):
    def test_declining_upgrade_or_downgrade_does_not_download(self):
        import ast
        tree=ast.parse((Path(__file__).resolve().parents[1]/'QuarmPlus.py').read_text(encoding='utf-8'))
        app=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ModernLoadingScreen')
        method=next(n for n in app.body if isinstance(n,ast.FunctionDef) and n.name=='update_quarmplus')
        method.decorator_list=[]
        dialog=Mock();dialog.askyesno.return_value=False
        ns={'self_update':u,'APP_VERSION':'v1.3','sys':SimpleNamespace(platform='win32',frozen=True,executable='QuarmPlus.exe'),'messagebox':dialog}
        exec(compile(ast.Module(body=[method],type_ignores=[]),'approval-test','exec'),ns)
        for tag in ['v1.4','v1.2']:
            instance=Mock();instance.selected_quarmplus_version.get.return_value=tag
            instance.quarmplus_releases=[u.release_entry(release(tag))]
            ns['update_quarmplus'](instance)
            instance.download_with_retry.assert_not_called()
            instance.destroy.assert_not_called()
        self.assertEqual(dialog.askyesno.call_count,2)
        self.assertIn('Older releases',dialog.askyesno.call_args.args[1])

if __name__=='__main__': unittest.main()
