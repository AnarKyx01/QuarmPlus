"""Testable state, release, archive and file-transaction support for QuarmPlus."""
from contextlib import contextmanager
from datetime import datetime
from functools import wraps
import configparser
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import zipfile
from packaging.version import Version, InvalidVersion
from quarmplus_beta import match_beta_hash

MAX_UNPACKED = 2 * 1024**3
MAX_MEMBERS = 50000


def data_directory():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home() / '.local' / 'share') / 'QuarmPlus'



def settings_paths(source_file):
    """Keep portable settings by the EXE, never in PyInstaller's temp directory."""
    directory = Path(sys.executable if getattr(sys, 'frozen', False) else source_file).resolve().parent
    current = directory / 'qp_settings.json'
    legacy = [directory / 'qp_settins.json', directory / 'settings.json',
              data_directory() / 'qp_settins.json', data_directory() / 'settings.json',
              Path.cwd() / 'qp_settins.json', Path.cwd() / 'settings.json']
    return current, legacy


def write_log(message, color='white'):
    logger = logging.getLogger('quarmplus.file')
    if not logger.handlers:
        folder = data_directory()
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / 'quarmplus-update.log', maxBytes=1024**2,
                                      backupCount=3, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    logger.info('[%s] %s', color, message)


def atomic_write(path, data, backup=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode('utf-8')
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if backup and path.is_file():
            atomic_write(path.with_name(path.name + '.bak'), path.read_bytes(), backup=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def valid_folder(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError('A nonempty UI folder name is required.')
    name = name.strip()
    if (name in ('.', '..') or any(c in name for c in '/\\:<>"|?*')
            or name.endswith(('.', ' ')) or any(ord(c) < 32 for c in name)
            or re.match(r'(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)', name)):
        raise ValueError('Use one valid folder name, without slashes or parent paths.')
    return name


def contained_path(root, relative):
    root = Path(root).resolve()
    target = root / relative
    if os.path.commonpath([str(root), str(target.resolve())]) != str(root):
        raise ValueError('Path escapes its installation folder: ' + str(relative))
    return target


def load_settings(path, defaults, legacy_paths=()):
    path = Path(path)
    migrated = False
    source = path
    if not source.exists():
        source = next((Path(p) for p in legacy_paths if Path(p).is_file()), path)
        migrated = source != path
    if not source.exists():
        return defaults.copy(), None
    try:
        raw = json.loads(source.read_text(encoding='utf-8-sig'))
        if not isinstance(raw, dict):
            raise ValueError('settings root must be an object')
        # Accept the old generic header while writing the explicit application header.
        if 'QuarmPlus Version' in defaults and 'QuarmPlus Version' not in raw and 'version' in raw:
            raw['QuarmPlus Version'] = raw['version']
        result = defaults.copy()
        for key, value in defaults.items():
            item = raw.get(key, value)
            if not isinstance(item, type(value)):
                raise ValueError('invalid settings field: ' + key)
            result[key] = item
        for name, entry in result.get('ui_versions', {}).items():
            if not isinstance(entry, dict):
                raise ValueError('invalid version record: ' + name)
            if any(k in entry and not isinstance(entry[k], str) for k in ('raw', 'normalized', 'folder')):
                raise ValueError('invalid version field: ' + name)
            if 'folders' in entry and (not isinstance(entry['folders'], list)
                                      or not all(isinstance(v, str) for v in entry['folders'])):
                raise ValueError('invalid UI folders: ' + name)
        if not all(isinstance(v, bool) for v in result.get('section_states', {}).values()):
            raise ValueError('invalid section state')
        for name, entry in result.get('custom_uis', {}).items():
            valid_folder(name)
            if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in ('url', 'type')):
                raise ValueError('invalid custom UI record: ' + name)
            valid_folder(entry.get('folder', name))
        if migrated:
            atomic_write(path, json.dumps(result, indent=4), backup=False)
        return result, ('Imported existing settings from ' + str(source) if migrated else None)
    except (ValueError, TypeError, OSError) as error:
        # Preserve invalid input before a later save can replace it.
        if source.exists():
            rescue = source.with_name(source.name + '.invalid-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            try:
                shutil.copy2(source, rescue)
            except OSError as backup_error:
                raise RuntimeError('Invalid settings could not be backed up; refusing to overwrite: '
                                   + str(backup_error)) from error
            return defaults.copy(), 'Settings recovery: ' + str(error) + '. Original saved at ' + str(rescue)
        raise


def canonical_release_tag(repo, selected):
    selected = str(selected).strip()
    if selected.lower() == 'latest':
        return 'Latest'
    if repo in ('CoastalRedwood/Zeal', 'EJWellman/QuarmTool'):
        return 'v' + selected.lstrip('vV')
    return selected


def normalized_version(text):
    text = str(text).strip().lstrip('vV')
    try:
        return str(Version(text))
    except InvalidVersion:
        return '0.0.0'



# SHA-256 of zeal.asi from the official v1.5.2 release ZIP, verified 2026-11-26:
# https://github.com/CoastalRedwood/Zeal/releases/tag/v1.5.2
ZEAL_RELEASE_HASHES = {
    '35f18128209c08f1c85ba5856717c303d981518da718c3b451867d091a3128a8': 'v1.5.2',
}


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def zeal_archive_sha256(archive):
    """Hash the one Zeal binary without extracting or executing archive contents."""
    with zipfile.ZipFile(archive) as package:
        entries = [info for info in package.infolist() if not info.is_dir()
                   and PurePosixPath(info.filename.replace('\\', '/')).name.lower() == 'zeal.asi']
        if len(entries) != 1:
            raise ValueError('Expected exactly one zeal.asi in the official release archive.')
        entry = entries[0]
        if entry.file_size <= 0 or entry.file_size > 64 * 1024 * 1024:
            raise ValueError('Unexpected Zeal binary size.')
        digest = hashlib.sha256(); total = 0
        with package.open(entry) as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                total += len(block)
                if total > 64 * 1024 * 1024:
                    raise ValueError('Zeal binary exceeds the verification limit.')
                digest.update(block)
        return digest.hexdigest()


def zeal_binary_record(path, saved, beta_catalog=()):
    """Prefer recognized binary hashes; never learn a version from mere presence."""
    digest = file_sha256(path)
    record = dict(saved) if isinstance(saved, dict) else {}
    tag = ZEAL_RELEASE_HASHES.get(digest)
    if tag:
        if record.get('repo') == 'AnarKyx01/Zeal':
            record.pop('repo', None)
        record.pop('variant', None)
    else:
        beta = match_beta_hash(beta_catalog, digest)
        if beta:
            beta['normalized'] = normalized_version(beta['raw'])
            return beta
    if not tag and record.get('binary_sha256') == digest:
        candidate = record.get('raw', '')
        if normalized_version(candidate) != '0.0.0' or (record.get('repo') == 'AnarKyx01/Zeal' and 'beta' in candidate.lower()):
            tag = candidate
            if record.get('repo') == 'AnarKyx01/Zeal':
                record.setdefault('variant', 'standard')  # v1.1 only installed standard builds.
    if tag:
        record.update(raw=tag, normalized=normalized_version(tag), binary_sha256=digest,
                      detection='binary_sha256')
    elif record.get('binary_sha256') or normalized_version(record.get('raw', '')) == '0.0.0':
        # A verified record for a different file must not identify this binary.
        record = {'raw': 'Unknown', 'normalized': '0.0.0', 'detection': 'unknown'}
    else:
        record['normalized'] = normalized_version(record['raw'])
        record['detection'] = 'settings_json'
    return record


def release_version_key(tag):
    """Return an ordered release key, or None for missing/unrecognized tags."""
    if not isinstance(tag, str) or not tag.strip():
        return None
    try:
        value = Version(tag.strip().lstrip('vV'))
        # 0.0.0 was historically persisted as an unknown-version sentinel.
        return value if value != Version('0.0.0') else None
    except InvalidVersion:
        # KaichoFX publishes numbered/lettered packs, e.g. version_4b_May2026.
        # Compare revisions; arbitrary differing opaque tags are not evidence
        # of a newer release. Dates are descriptive, not revision numbers.
        match = re.fullmatch(r'version_(\d+)([a-z]?)(?:_[a-z]+\d{4})?', tag.strip(), re.I)
        if match:
            return (int(match.group(1)), match.group(2).lower())
        return None


def release_is_newer(tag, record):
    if not isinstance(record, dict) or record.get('detection') == 'unknown':
        return False
    current = release_version_key(record.get('raw'))
    latest = release_version_key(tag)
    return (current is not None and latest is not None
            and type(current) is type(latest) and latest > current)


def select_asset(release, extensions=('.zip',), exact_name=None):
    assets = release.get('assets', [])
    candidates = [a for a in assets if isinstance(a, dict)
                  and a.get('name', '').lower().endswith(extensions)
                  and str(a.get('browser_download_url', '')).startswith('https://')]
    if exact_name:
        candidates = [a for a in candidates if a['name'].lower() == exact_name.lower()]
    if not candidates:
        raise ValueError('Release contains no matching archive download.')
    if len(candidates) != 1:
        raise ValueError('Release has multiple matching archives; refusing to guess which to install.')
    return candidates[0]


def select_zip_asset(release):
    return select_asset(release)


def fetch_release(requests, repo, selected='Latest'):
    tag = canonical_release_tag(repo, selected)
    candidates = ['latest'] if tag == 'Latest' else ['tags/' + tag]
    if tag != 'Latest':
        alternate = tag[1:] if tag.startswith('v') else 'v' + tag
        candidates.append('tags/' + alternate)
    for endpoint in candidates:
        response = requests.get('https://api.github.com/repos/' + repo + '/releases/' + endpoint,
                                timeout=(10, 30))
        if response.status_code == 404 and endpoint != candidates[-1]:
            continue
        if response.status_code != 200:
            try:
                message = response.json().get('message', '')
            except (ValueError, AttributeError):
                message = ''
            raise RuntimeError(f'GitHub HTTP {response.status_code}: {message}')
        release = response.json()
        if not isinstance(release, dict) or not release.get('tag_name'):
            raise ValueError('GitHub returned invalid release metadata.')
        return release
    raise RuntimeError('Release lookup failed.')


def _member_name(name):
    name = name.replace('\\', '/')
    parts = PurePosixPath(name)
    if parts.is_absolute() or '..' in parts.parts or ':' in name:
        raise ValueError('Invalid archive path: ' + name)
    for part in parts.parts:
        valid_folder(part)
    return parts.as_posix().rstrip('/')


def extract_archive(archive, destination):
    """Extract into an empty private stage. Reject links and oversized archives."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    seen = set()
    total = 0
    if str(archive).lower().endswith('.7z'):
        import py7zr
        if Version(py7zr.__version__) < Version('1.1.3'):
            raise RuntimeError('7z extraction requires py7zr 1.1.3 or newer.')
        with py7zr.SevenZipFile(archive) as z:
            entries = z.list()
            if len(entries) > MAX_MEMBERS:
                raise ValueError('Archive contains too many entries.')
            for entry in entries:
                name = _member_name(entry.filename)
                total += entry.uncompressed or 0
                if total > MAX_UNPACKED or getattr(entry, 'is_symlink', False):
                    raise ValueError('Archive is too large or contains a link.')
                if not entry.is_directory:
                    if name.casefold() in seen:
                        raise ValueError('Duplicate archive filename: ' + name)
                    seen.add(name.casefold())
            z.extractall(destination)
    else:
        with zipfile.ZipFile(archive) as z:
            entries = z.infolist()
            if len(entries) > MAX_MEMBERS:
                raise ValueError('Archive contains too many entries.')
            for entry in entries:
                name = _member_name(entry.filename)
                total += entry.file_size
                if total > MAX_UNPACKED or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError('Archive is too large or contains a link.')
                if not entry.is_dir():
                    if name.casefold() in seen:
                        raise ValueError('Duplicate archive filename: ' + name)
                    seen.add(name.casefold())
            # Stream into validated names rather than platform-specific ZIP paths.
            for entry in entries:
                target = contained_path(destination, _member_name(entry.filename))
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(entry) as src, target.open('wb') as dst:
                        shutil.copyfileobj(src, dst)
    for p in destination.rglob('*'):
        if p.is_symlink():
            raise ValueError('Archive contains a symbolic link.')
    if not any(p.is_file() for p in destination.rglob('*')):
        raise ValueError('Archive contains no files.')
    return destination


def unwrap_single_directory(root):
    root = Path(root)
    entries = list(root.iterdir())
    return entries[0] if len(entries) == 1 and entries[0].is_dir() else root


def file_map(root, prefix=Path()):
    root = Path(root)
    return {Path(prefix) / p.relative_to(root): p for p in root.rglob('*') if p.is_file()}


def install_files(destination, files, preserve_textures=False, before_write=None):
    """Overlay files transactionally; never delete complete live UI folders."""
    destination = Path(destination).resolve()
    if before_write is not None: before_write()
    destination.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='quarmplus-transaction-', dir=destination))
    touched = []
    retain = False
    try:
        # Preflight the whole plan before the first live write.
        plan = []
        for relative, source in files.items():
            relative = Path(_member_name(Path(relative).as_posix()))
            target = contained_path(destination, relative)
            if target.is_dir():
                raise ValueError('A directory blocks update file: ' + str(relative))
            if target.exists() and preserve_textures and target.suffix.lower() == '.tga':
                continue
            plan.append((relative, Path(source), target))
        for index, (relative, source, target) in enumerate(plan):
            backup = work / 'backup' / relative if target.exists() else None
            if backup:
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup)
            staged = work / ('write-' + str(index))
            shutil.copy2(source, staged)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staged, target)
            touched.append((target, backup))
    except Exception as original:
        failures = []
        for target, backup in reversed(touched):
            try:
                if backup:
                    os.replace(backup, target)
                else:
                    target.unlink(missing_ok=True)
            except OSError as error:
                failures.append(str(error))
        if failures:
            retain = True
            raise RuntimeError(f'{original}; rollback incomplete. Backups: {work}. '
                               + '; '.join(failures)) from original
        raise
    finally:
        if not retain:
            shutil.rmtree(work, ignore_errors=True)


def install_release_zip(archive, destination, app, before_write=None):
    destination = Path(destination)
    expected = {'Zeal': 'zeal.asi', 'QuarmTool': 'quarmtool.exe', 'Patcher': 'eqemupatcher.exe'}
    if app == 'Zeal' and not (destination / 'eqgame.exe').is_file():
        raise ValueError('Selected Zeal folder does not contain eqgame.exe.')
    with tempfile.TemporaryDirectory(prefix='quarmplus-stage-') as temp:
        root = unwrap_single_directory(extract_archive(archive, Path(temp) / 'stage'))
        if app in expected and not any(p.is_file() and p.name.lower() == expected[app] for p in root.iterdir()):
            raise ValueError('Archive is missing required file: ' + expected[app])
        install_files(destination, file_map(root), preserve_textures=(app == 'Zeal'), before_write=before_write)


class SafeConfigParser(configparser.ConfigParser):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('interpolation', None)
        kwargs.setdefault('strict', False)
        super().__init__(*args, **kwargs)
    def getboolean(self, section, option, *, raw=False, vars=None, fallback=False):
        try:
            return super().getboolean(section, option, raw=raw, vars=vars, fallback=fallback)
        except ValueError:
            return fallback
    def read(self, filenames, encoding=None):
        filenames = [filenames] if isinstance(filenames, (str, os.PathLike)) else filenames
        loaded = []
        for filename in filenames:
            path = Path(filename)
            if path.is_file():
                self.read_string(path.read_text(encoding=encoding) if encoding else _read_ini(path)[0], source=str(path))
                loaded.append(str(path))
        return loaded


def _read_ini(path):
    raw = Path(path).read_bytes() if Path(path).exists() else b''
    if raw.startswith(b'\xef\xbb\xbf'):
        return raw.decode('utf-8-sig'), 'utf-8-sig'
    try:
        return raw.decode('utf-8'), 'utf-8'
    except UnicodeDecodeError:
        return raw.decode('cp1252'), 'cp1252'


def ini_text(path, changes, removals=()):
    """Modify only selected keys, retaining other text and external changes."""
    path = Path(path)
    text = _read_ini(path)[0]
    parser = SafeConfigParser()
    if text.strip():
        parser.read_string(text)  # Reject broken section structure before writing.
    pending = {(s.casefold(), k.casefold()): (s, k, str(v)) for (s, k), v in changes.items()}
    remove = {(s.casefold(), k.casefold()) for s, k in removals}
    lines = text.splitlines(keepends=True)
    output = []
    section = None
    sections = set()
    # Remove duplicates of touched keys, without normalizing unrelated settings.
    written = set()
    def flush(section):
        if section is None:
            return
        for key, (_, name, value) in list(pending.items()):
            if key[0] == section and key not in written:
                if output and not output[-1].endswith(('\n', '\r')):
                    output[-1] += '\n'
                output.append(f'{name}={value}\n')
                written.add(key)
    for line in lines:
        header = re.match(r'^\s*\[([^]]+)\]', line)
        if header:
            flush(section)
            section = header.group(1).casefold()
            sections.add(section)
        keymatch = re.match(r'^\s*([^;#\s][^=:]*?)\s*[=:]', line)
        key = (section, keymatch.group(1).strip().casefold()) if keymatch else None
        if key in remove:
            continue
        if key in pending:
            if key not in written:
                _, name, value = pending[key]
                output.append(f'{name}={value}\n')
                written.add(key)
            continue
        output.append(line)
    flush(section)
    missing_sections = {}
    for key, entry in pending.items():
        if key not in written:
            missing_sections.setdefault(key[0], []).append((key, entry))
    for entries in missing_sections.values():
        output.append(f'\n[{entries[0][1][0]}]\n')
        for key, (_, name, value) in entries:
            output.append(f'{name}={value}\n')
            written.add(key)
    return ''.join(output)


def update_ini(path, changes, removals=()):
    atomic_write(path, ini_bytes(path, changes, removals))


def ini_bytes(path, changes, removals=()):
    return ini_text(path, changes, removals).encode(_read_ini(path)[1])


def exclusive_operation(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        if getattr(self, '_operation_busy', False):
            self.log_message('Another operation is running; wait for it to finish.', 'yellow')
            return False
        self._operation_busy = True
        try:
            return method(self, *args, **kwargs)
        except Exception as error:
            self.log_message(f'{method.__name__} failed: {error}', 'red')
            return False
        finally:
            self._operation_busy = False
    return wrapped
