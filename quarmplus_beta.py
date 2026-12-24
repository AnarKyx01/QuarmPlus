"""Zeal release fingerprint format, discovery and offline generator (stdlib only).

This file may also be copied to a Zeal checkout and run directly. The private
archive is read locally; its filename, ZIP digest and contents are never emitted.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from urllib.parse import urlparse
import zipfile

REPO = 'AnarKyx01/Zeal'
MANIFEST_NAME = 'zeal-builds.json'
CACHE_NAME = 'zeal-beta-cache.json'
MAX_MANIFEST = 64 * 1024
MAX_CACHE = 8 * 1024 * 1024
MAX_BINARY = 64 * 1024 * 1024
TAG_RE = re.compile(r'v?(\d+(?:\.\d+){1,3})[-_.]?beta[-_.]?(\d+)', re.I)
SHA_RE = re.compile(r'[a-f0-9]{64}')


def beta_tag_key(tag):
    match = TAG_RE.fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        raise ValueError('Expected a beta tag such as v1.5.2-beta27.')
    version = tuple(int(n) for n in match.group(1).split('.'))
    return version + (0,) * (4 - len(version)) + (int(match.group(2)),)


def standard_asset_name(name):
    if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,180}beta[-_.]?\d+(?:[-_.](?:standard|shareable))?\.zip', name, re.I)
            or any(word in name.lower() for word in ('private', 'source', 'debug', 'symbols'))):
        raise ValueError('Expected a standard ZIP named like Zeal_1.5.2_Beta27.zip.')
    return name


def sha(value):
    if not isinstance(value, str) or not SHA_RE.fullmatch(value):
        raise ValueError('Invalid SHA-256 fingerprint.')
    return value


def validate_manifest(value, expected_tag=None):
    if not isinstance(value, dict) or set(value) != {'schema_version', 'repository', 'tag', 'builds'}:
        raise ValueError('Invalid Zeal build manifest fields.')
    if type(value['schema_version']) is not int or value['schema_version'] != 1 or value['repository'] != REPO:
        raise ValueError('Unsupported Zeal manifest schema or repository.')
    tag = value['tag']
    beta_tag_key(tag)
    if expected_tag is not None and tag != expected_tag:
        raise ValueError('Manifest tag does not match the GitHub release.')
    builds = value['builds']
    if not isinstance(builds, dict) or set(builds) not in ({'standard'}, {'standard', 'private'}):
        raise ValueError('Manifest must identify a standard build and optionally a private build.')
    standard = builds['standard']
    if not isinstance(standard, dict) or set(standard) != {'asset', 'zip_sha256', 'zeal_sha256'}:
        raise ValueError('Invalid standard build metadata.')
    clean = {'standard': {'asset': standard_asset_name(standard['asset']),
                          'zip_sha256': sha(standard['zip_sha256']),
                          'zeal_sha256': sha(standard['zeal_sha256'])}}
    if 'private' in builds:
        private = builds['private']
        if not isinstance(private, dict) or set(private) != {'zeal_sha256', 'distribution'} or private['distribution'] != 'private':
            raise ValueError('Private entries must contain only a private binary fingerprint; no asset or URL.')
        clean['private'] = {'zeal_sha256': sha(private['zeal_sha256']), 'distribution': 'private'}
        if clean['private']['zeal_sha256'] == clean['standard']['zeal_sha256']:
            raise ValueError('Standard and private binaries are identical; cannot identify the variant.')
    return {'schema_version': 1, 'repository': REPO, 'tag': tag, 'builds': clean}


def file_digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def binary_digest(path):
    """Hash the single zeal.asi inside a ZIP without extracting or executing it."""
    with zipfile.ZipFile(path) as archive:
        matches = [entry for entry in archive.infolist() if not entry.is_dir()
                   and PurePosixPath(entry.filename.replace('\\', '/')).name.lower() == 'zeal.asi']
        if len(matches) != 1:
            raise ValueError('Expected exactly one zeal.asi in each compiled ZIP.')
        entry = matches[0]
        if not 0 < entry.file_size <= MAX_BINARY:
            raise ValueError('Unexpected Zeal binary size.')
        h = hashlib.sha256()
        total = 0
        with archive.open(entry) as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                total += len(chunk)
                if total > MAX_BINARY:
                    raise ValueError('Zeal binary exceeded limit.')
                h.update(chunk)
        return h.hexdigest()


def generate_manifest(tag, standard_zip, private_zip=None):
    standard_zip = Path(standard_zip)
    builds = {'standard': {'asset': standard_asset_name(standard_zip.name),
                          'zip_sha256': file_digest(standard_zip), 'zeal_sha256': binary_digest(standard_zip)}}
    if private_zip is not None:
        private_zip = Path(private_zip)
        if private_zip.suffix.lower() != '.zip' or 'private' not in private_zip.name.lower():
            raise ValueError('Expected a ZIP with Private in its filename.')
        builds['private'] = {'zeal_sha256': binary_digest(private_zip), 'distribution': 'private'}
    return validate_manifest({'schema_version': 1, 'repository': REPO, 'tag': tag, 'builds': builds})


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream, indent=2)
            stream.write('\n')
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def read_json(path, limit):
    path = Path(path)
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Zeal fingerprint file exceeds size limit.')
    return json.loads(data)


def newest_catalog(*catalogs):
    # Later catalog entries take precedence for the same immutable tag.
    by_tag = {}
    for catalog in catalogs:
        for manifest in catalog:
            manifest = validate_manifest(manifest)
            by_tag[manifest['tag']] = manifest
    return sorted(by_tag.values(), key=lambda m: beta_tag_key(m['tag']), reverse=True)


def match_beta_hash(catalog, digest):
    matches = [(m['tag'], variant) for m in catalog for variant, build in m['builds'].items()
               if build['zeal_sha256'] == digest]
    matches = set(matches)
    # A rebuilt or republished identical binary is not proof of a particular tag.
    if len(matches) != 1:
        return None
    tag, variant = matches.pop()
    return {'raw': tag, 'repo': REPO, 'variant': variant, 'binary_sha256': digest, 'detection': 'binary_sha256'}


def exact_asset(release, name):
    candidates = [asset for asset in release.get('assets', []) if isinstance(asset, dict) and asset.get('name') == name]
    if len(candidates) != 1:
        raise ValueError(f'Expected exactly one release asset named {name}.')
    asset = candidates[0]
    url = urlparse(asset.get('browser_download_url', ''))
    if (url.scheme != 'https' or url.netloc.lower() != 'github.com'
            or not url.path.lower().startswith('/anarkyx01/zeal/releases/download/')):
        raise ValueError('Unexpected Anarky release asset URL.')
    return asset


def read_release_manifest(requests, release):
    asset = exact_asset(release, MANIFEST_NAME)
    with requests.get(asset['browser_download_url'], timeout=(10, 30), stream=True) as response:
        if response.status_code != 200 or urlparse(response.url).scheme != 'https':
            raise ValueError('Could not securely download Zeal build manifest.')
        content = bytearray()
        for chunk in response.iter_content(8192):
            content.extend(chunk)
            if len(content) > MAX_MANIFEST:
                raise ValueError('Zeal build manifest exceeded size limit.')
    manifest = validate_manifest(json.loads(content), release.get('tag_name'))
    exact_asset(release, manifest['builds']['standard']['asset'])
    return manifest


def fetch_beta_catalog(requests):
    manifests, issues = [], []
    for page in range(1, 101):
        response = requests.get(f'https://api.github.com/repos/{REPO}/releases',
                                params={'per_page': 100, 'page': page}, timeout=(10, 30))
        if response.status_code != 200:
            raise RuntimeError(f'Anarky Beta release check failed: HTTP {response.status_code}')
        releases = response.json()
        if not isinstance(releases, list):
            raise ValueError('Invalid Anarky Beta release list.')
        for release in releases:
            if not isinstance(release, dict) or release.get('draft'):
                continue
            tag = release.get('tag_name')
            if not isinstance(tag, str) or not TAG_RE.fullmatch(tag):
                continue
            try:
                manifests.append(read_release_manifest(requests, release))
            except Exception:
                # Avoid including arbitrary server-provided strings or URLs in UI logs.
                issues.append(f'Anarky {tag}: missing or invalid build manifest/standard asset.')
        if len(releases) < 100:
            return newest_catalog(manifests), issues
    raise RuntimeError('Too many Zeal release pages to verify safely.')


def main():
    parser = argparse.ArgumentParser(description='Generate public Zeal release fingerprints; Private ZIP is never uploaded.')
    parser.add_argument('--tag', required=True)
    parser.add_argument('--standard', required=True, type=Path)
    parser.add_argument('--private', dest='private_zip', type=Path)
    parser.add_argument('--output', type=Path, default=Path(MANIFEST_NAME))
    args = parser.parse_args()
    if args.output.resolve() in {p.resolve() for p in (args.standard, args.private_zip) if p is not None}:
        parser.error('Output must not overwrite a compiled ZIP.')
    try:
        manifest = generate_manifest(args.tag, args.standard, args.private_zip)
        write_json(args.output, manifest)
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Could not generate manifest: {error}\n')
    print(f'Generated {args.output.name}: {args.tag}')
    for variant, build in manifest['builds'].items():
        print(f'  {variant}: {build["zeal_sha256"]}')
    print('Public release assets: standard ZIP + JSON only. Never upload the Private ZIP.')


if __name__ == '__main__':
    main()
