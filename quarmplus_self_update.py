"""Opt-in Windows EXE updater. No game files or settings are replaced."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

REPO = 'AnarKyx01/QuarmPlus'
EXE = 'QuarmPlus.exe'
CHECKSUM = EXE + '.sha256'
STAGE_PREFIX = '.quarmplus-update-'
MAX_EXE = 256 * 1024 * 1024
HEALTH_DIR = 'QUARMPLUS_UPDATE_HEALTH_DIR'
HEALTH_TOKEN = 'QUARMPLUS_UPDATE_HEALTH_TOKEN'
HEALTH_TIMEOUT = 60
TOKEN = re.compile(r'[0-9a-f]{32}\Z')
SHA = re.compile(r'[0-9a-fA-F]{64}\Z')


def version_key(tag):
    if not isinstance(tag, str) or not re.fullmatch(r'[vV]?\d{1,5}(?:\.\d{1,5}){1,3}', tag):
        raise ValueError('Not a stable numeric QuarmPlus version.')
    parts = tuple(int(x) for x in tag.lstrip('vV').split('.'))
    return parts + (0,) * (4 - len(parts))


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def valid_asset(asset, tag, name):
    if not isinstance(asset, dict) or asset.get('name') != name:
        return False
    url = urlsplit(str(asset.get('browser_download_url', '')))
    return (url.scheme == 'https' and url.netloc.lower() == 'github.com'
            and url.path == f'/{REPO}/releases/download/{tag}/{name}'
            and not url.query and not url.fragment)


def release_entry(release):
    tag = release.get('tag_name')
    key = version_key(tag)
    if release.get('draft') or release.get('prerelease'):
        raise ValueError('Not a public stable release.')
    assets = release.get('assets', [])
    exe = [a for a in assets if valid_asset(a, tag, EXE)]
    side = [a for a in assets if valid_asset(a, tag, CHECKSUM)]
    entry = {'tag': tag, 'key': key, 'asset': None, 'checksum': None, 'digest': None, 'reason': ''}
    if len(exe) != 1 or len(side) > 1:
        entry['reason'] = 'missing or ambiguous EXE/checksum'; return entry
    asset = exe[0]
    size = asset.get('size')
    if type(size) is not int or not 0 < size <= MAX_EXE:
        entry['reason'] = 'invalid EXE size'; return entry
    digest = asset.get('digest')
    if digest is not None:
        if not isinstance(digest, str) or not re.fullmatch(r'sha256:[0-9a-fA-F]{64}', digest):
            entry['reason'] = 'invalid GitHub digest'; return entry
        digest = digest[7:].lower()
    if not digest and not side:
        entry['reason'] = 'no SHA-256 checksum'; return entry
    entry.update(asset=asset, checksum=side[0] if side else None, digest=digest)
    return entry


def fetch_catalog(requests):
    response = requests.get(f'https://api.github.com/repos/{REPO}/releases?per_page=100', timeout=(10, 30))
    if response.status_code != 200:
        raise RuntimeError(f'QuarmPlus releases HTTP {response.status_code}')
    data = response.json()
    if not isinstance(data, list):
        raise ValueError('Invalid QuarmPlus release list.')
    entries = {}
    for item in data:
        if not isinstance(item, dict): continue
        try: entry = release_entry(item)
        except (ValueError, TypeError): continue
        # Ambiguous equivalent tags are not offered for installation.
        if entry['key'] in entries:
            entries[entry['key']]['asset'] = None
            entries[entry['key']]['reason'] = 'ambiguous version tags'
        else: entries[entry['key']] = entry
    return sorted(entries.values(), key=lambda e: e['key'], reverse=True)


def parse_checksum(data):
    if len(data) > 4096: raise ValueError('Checksum asset too large.')
    text = data.decode('ascii').strip()
    match = re.fullmatch(r'([0-9a-fA-F]{64})(?:[ \t]+\*?QuarmPlus\.exe)?', text)
    if not match: raise ValueError('Invalid QuarmPlus.exe SHA-256 checksum file.')
    return match[1].lower()


def expected_hash(requests, entry):
    digest = entry['digest']
    if entry['checksum']:
        with requests.get(entry['checksum']['browser_download_url'], stream=True, timeout=(10, 30)) as response:
            if response.status_code != 200 or urlsplit(response.url).scheme != 'https':
                raise RuntimeError('QuarmPlus checksum download failed.')
            data = bytearray()
            for chunk in response.iter_content(4096):
                data.extend(chunk)
                if len(data) > 4096: raise ValueError('Checksum asset too large.')
        value = parse_checksum(bytes(data))
        if digest and digest != value: raise ValueError('GitHub digest and checksum disagree.')
        digest = value
    if not digest or not SHA.fullmatch(digest): raise ValueError('Missing verified release checksum.')
    return digest


def verified_exe(path, expected, size=None):
    path = Path(path)
    actual_size = path.stat().st_size
    if not 0 < actual_size <= MAX_EXE or (size is not None and actual_size != size):
        raise ValueError('Invalid or incomplete QuarmPlus EXE size.')
    with path.open('rb') as f:
        if f.read(2) != b'MZ': raise ValueError('Download is not a Windows EXE.')
    if not SHA.fullmatch(expected) or file_hash(path) != expected.lower():
        raise ValueError('QuarmPlus EXE SHA-256 mismatch.')


def fresh_env():
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
    env.pop(HEALTH_DIR, None)
    env.pop(HEALTH_TOKEN, None)
    return env


def take_health_context():
    directory = os.environ.pop(HEALTH_DIR, None)
    token = os.environ.pop(HEALTH_TOKEN, None)
    return (directory, token) if directory and token else None


def acknowledge_startup(target, directory, token):
    # Only the actual GUI startup callback calls this, never --self-test.
    target = Path(target).resolve(strict=True)
    stage = Path(directory).resolve(strict=True)
    if (target.name.lower() != EXE.lower() or stage.parent != target.parent
            or not stage.name.startswith(STAGE_PREFIX) or not TOKEN.fullmatch(token)):
        raise ValueError('Invalid startup health context.')
    job = json.loads((stage / 'job.json').read_text(encoding='utf-8'))
    if job.get('nonce') != token or job.get('target') != target.name or file_hash(target) != job.get('new'):
        raise ValueError('Startup health verification failed.')
    temporary = stage / 'health.tmp'
    temporary.write_text(token, encoding='ascii')
    os.replace(temporary, stage / 'health.ok')


def wait_for_health(process, stage, token, required=True, timeout=HEALTH_TIMEOUT):
    # Older releases never send an acknowledgement: use only a short,
    # explicitly documented process-survival check for those downgrades.
    deadline = time.monotonic() + (timeout if required else min(5, timeout))
    while True:
        if process.poll() is not None:
            raise RuntimeError('New QuarmPlus exited before startup confirmation.')
        if required:
            try:
                if (stage / 'health.ok').read_text(encoding='ascii') == token:
                    return
            except FileNotFoundError:
                pass
        if time.monotonic() >= deadline:
            if not required:
                return
            raise TimeoutError('New QuarmPlus did not confirm its GUI startup within 60 seconds.')
        time.sleep(0.2)


def stop_failed_launcher(process, target):
    # PyInstaller one-file uses a bootloader and an application child. Stop
    # only processes belonging to this launch whose executable is QuarmPlus.
    # Never terminate a game/addon or another unrelated process.
    import psutil
    children = []
    if process.poll() is None:
        try:
            parent = psutil.Process(process.pid)
            expected = os.path.normcase(str(Path(target).resolve()))
            for child in parent.children(recursive=True):
                try:
                    if os.path.normcase(str(Path(child.exe()).resolve())) == expected:
                        children.append(child)
                except psutil.NoSuchProcess:
                    pass
        except psutil.NoSuchProcess:
            pass
        for child in reversed(children):
            try: child.terminate()
            except psutil.NoSuchProcess: pass
        if process.poll() is None:
            process.terminate()
    _, alive = psutil.wait_procs(children, timeout=5)
    for child in alive:
        try: child.kill()
        except psutil.NoSuchProcess: pass
    _, alive = psutil.wait_procs(alive, timeout=5)
    if alive:
        raise RuntimeError('Could not stop the failed QuarmPlus child.')
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)



def make_stage(target):
    target = Path(target).resolve(strict=True)
    if target.name.lower() != EXE.lower(): raise ValueError('Self-update requires QuarmPlus.exe; renamed copies update manually.')
    return Path(tempfile.mkdtemp(prefix=STAGE_PREFIX, dir=target.parent))


def start_worker(stage, target, expected, size, tag):
    stage, target = Path(stage).resolve(strict=True), Path(target).resolve(strict=True)
    if stage.parent != target.parent or not stage.name.startswith(STAGE_PREFIX): raise ValueError('Invalid update staging folder.')
    verified_exe(stage / 'incoming.exe', expected, size)
    old_hash = file_hash(target)
    worker = stage / 'worker.exe'
    shutil.copy2(target, worker)
    if file_hash(worker) != old_hash: raise ValueError('Updater copy checksum mismatch.')
    version_key(tag)
    job = {'pid': os.getpid(), 'target': target.name, 'old': old_hash, 'new': expected.lower(), 'size': size,
           'tag': tag, 'nonce': secrets.token_hex(16)}
    (stage / 'job.json').write_text(json.dumps(job), encoding='utf-8')
    subprocess.Popen([str(worker), '--apply-self-update'], cwd=target.parent, env=fresh_env(),
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def wait_for_parent(pid):
    if type(pid) is not int or pid <= 0: raise ValueError('Invalid updater parent process.')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87: return  # exited before worker opened it
        raise OSError(ctypes.get_last_error(), 'Cannot wait for QuarmPlus to close.')
    try:
        if kernel.WaitForSingleObject(handle, 60000) != 0: raise TimeoutError('QuarmPlus did not exit.')
    finally: kernel.CloseHandle(handle)


def retry_replace(source, target):
    for attempt in range(40):
        try: os.replace(source, target); return
        except PermissionError:
            if attempt == 39: raise
            time.sleep(0.5)


def apply_update(stage, worker, wait=wait_for_parent, smoke=None, launch=None,
                 monitor=wait_for_health, stop=stop_failed_launcher, relaunch=None):
    """Called by the private copied worker; tests inject process operations."""
    stage = Path(stage).resolve(strict=True)
    worker = Path(worker).resolve(strict=True)
    if not stage.name.startswith(STAGE_PREFIX) or worker != stage / 'worker.exe':
        raise ValueError('Not a valid updater worker directory.')
    job = json.loads((stage / 'job.json').read_text(encoding='utf-8'))
    if set(job) != {'pid', 'target', 'old', 'new', 'size', 'tag', 'nonce'} or not isinstance(job['target'], str) or job['target'].lower() != EXE.lower():
        raise ValueError('Invalid update job.')
    if not isinstance(job['nonce'], str) or not TOKEN.fullmatch(job['nonce']):
        raise ValueError('Invalid startup health token.')
    health_required = version_key(job['tag']) >= version_key('v1.3')
    target = stage.parent / job['target']; incoming = stage / 'incoming.exe'; backup = target.with_name(target.name + '.bak')
    if target.is_symlink() or incoming.is_symlink() or not SHA.fullmatch(job['old']) or file_hash(worker) != job['old']:
        raise ValueError('Invalid update target or worker.')
    verified_exe(incoming, job['new'], job['size'])
    wait(job['pid'])
    if file_hash(target) != job['old']: raise ValueError('Installed EXE changed during update.')
    if smoke is None:
        smoke = lambda p: subprocess.run([str(p), '--self-test'], cwd=stage.parent, env=fresh_env(), check=True, timeout=90)
    if launch is None:
        launch = lambda p, env: subprocess.Popen([str(p)], cwd=stage.parent, env=env)
    if relaunch is None:
        relaunch = lambda p: launch(p, fresh_env())
    smoke(incoming)  # fail without replacing the old binary if the new build cannot start
    verified_exe(incoming, job['new'], job['size'])
    staged_backup = stage / 'previous.bak'; shutil.copy2(target, staged_backup)
    if file_hash(staged_backup) != job['old']: raise ValueError('Backup checksum mismatch.')
    os.replace(staged_backup, backup)
    retry_replace(incoming, target)
    process = None
    try:
        if file_hash(target) != job['new']: raise ValueError('Installed EXE verification failed.')
        env = fresh_env()
        if health_required:
            env.update({HEALTH_DIR: str(stage), HEALTH_TOKEN: job['nonce']})
        (stage / 'health.ok').unlink(missing_ok=True)
        process = launch(target, env)
        monitor(process, stage, job['nonce'], health_required)
        # Mark completed only after the new GUI confirms startup.
        (stage / 'completed').write_text('ok', encoding='ascii')
    except Exception as error:
        (stage / 'completed').unlink(missing_ok=True)
        try:
            if process is not None:
                stop(process, target)
            restore = stage / 'restore.exe'
            shutil.copy2(backup, restore)
            if file_hash(restore) != job['old']:
                raise ValueError('Rollback backup checksum mismatch.')
            retry_replace(restore, target)
            if file_hash(target) != job['old']:
                raise ValueError('Restored EXE checksum mismatch.')
        except Exception as rollback_error:
            raise RuntimeError(f'{error} Automatic rollback failed: {rollback_error}. Backup retained.') from error
        try:
            relaunch(target)
        except Exception as restart_error:
            raise RuntimeError(f'{error} Previous EXE restored; reopen it manually: {restart_error}.') from error
        raise RuntimeError(f'{error} Previous EXE restored and relaunched.') from error
    return target


def cleanup_completed(target):
    root = Path(target).resolve().parent
    for stage in root.glob(STAGE_PREFIX + '*'):
        if not stage.is_symlink() and stage.is_dir() and (stage / 'completed').is_file():
            try:
                job = json.loads((stage / 'job.json').read_text(encoding='utf-8'))
                if job.get('target', '').lower() != Path(target).name.lower() or file_hash(target) != job.get('new'):
                    continue
                # Remove only known staging files, marker last. Do not recursively
                # remove arbitrary directories or unrelated files. Worker may
                # still be locked briefly; leave marker for next cleanup attempt.
                for name in ('worker.exe', 'incoming.exe', 'previous.bak', 'restore.exe', 'health.tmp', 'health.ok', 'job.json', 'completed'):
                    (stage / name).unlink(missing_ok=True)
                stage.rmdir()
            except (OSError, ValueError, AttributeError): pass


def worker_main():
    try:
        if sys.platform != 'win32' or not getattr(sys, 'frozen', False): raise RuntimeError('Updater worker requires Windows EXE.')
        apply_update(Path(sys.executable).parent, Path(sys.executable))
        return 0
    except Exception as error:
        try:
            ctypes.windll.user32.MessageBoxW(None, 'QuarmPlus update failed: ' + str(error) + '\nIf automatic recovery failed, close QuarmPlus and restore QuarmPlus.exe.bak if needed.', 'QuarmPlus', 0x10)
        except Exception: pass
        return 1
