"""Local Windows QA only: exercise the real packaged updater without publishing.

Run with the Python environment created by build_windows.py. This never copies
into the original installation, changes an addon, or submits anything to GitHub.
Close all running QuarmPlus copies before using it (the mutex is session-wide).
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import quarmplus_self_update as updater


def build_failure_fixture(directory):
    """Create a local-only EXE that passes --self-test, then deliberately exits."""
    source = directory / 'intentional_startup_failure.py'
    source.write_text(
        "import sys\nraise SystemExit(0 if '--self-test' in sys.argv else 23)\n",
        encoding='utf-8',
    )
    dist = directory / 'fixture'
    subprocess.run([
        sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
        '--onefile', '--windowed', '--name', 'intentional_startup_failure',
        '--distpath', str(dist), '--workpath', str(directory / 'build'),
        '--specpath', str(directory), str(source),
    ], cwd=directory, check=True)
    return dist / 'intentional_startup_failure.exe'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installed', required=True, type=Path,
                        help='Path to a compiled v1.3 EXE with the update worker')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--candidate', type=Path, help='Another compiled v1.3 or later EXE')
    mode.add_argument('--rollback-test', action='store_true', help='Build an intentionally failing local fixture')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Run this on Windows.')
    import psutil
    for process in psutil.process_iter(['name']):
        if (process.info['name'] or '').lower() in ('quarmplus.exe', 'worker.exe', 'incoming.exe'):
            parser.error('Close all QuarmPlus applications and updater workers first.')
    installed = args.installed.resolve(strict=True)
    old_hash = updater.file_hash(installed)
    updater.verified_exe(installed, old_hash)
    candidate = args.candidate.resolve(strict=True) if args.candidate else None
    if candidate and updater.file_hash(candidate) == old_hash:
        parser.error('For a meaningful replacement test, choose two different compiled EXEs.')
    # Always use a new isolated directory; never target the supplied EXE.
    root = Path(tempfile.mkdtemp(prefix='QuarmPlus-QA-'))
    print('QA folder:', root, flush=True)
    if args.rollback_test:
        candidate = build_failure_fixture(root)
    target = root / updater.EXE
    shutil.copy2(installed, target)
    if updater.file_hash(target) != old_hash:
        raise ValueError('QA copy checksum mismatch.')
    # Suppress importing any real game settings from legacy paths.
    (root / 'qp_settings.json').write_text(json.dumps({
        'QuarmPlus Version': 'v1.3', 'zeal_dir': '', 'quarmtool_dir': '',
        'pqcompanion_dir': '', 'ui_versions': {}, 'section_states': {},
        'custom_uis': {},
    }), encoding='utf-8')
    stage = updater.make_stage(target)
    incoming = stage / 'incoming.exe'
    shutil.copy2(candidate, incoming)
    expected = updater.file_hash(candidate)
    updater.verified_exe(incoming, expected, candidate.stat().st_size)
    # Mark the candidate as health-capable, including the intentionally broken
    # fixture. This simulates a v1.3+ release; it never publishes a fake version.
    print('Original SHA-256: ', old_hash, flush=True)
    print('Candidate SHA-256:', expected, flush=True)
    print('Expected final SHA-256:', old_hash if args.rollback_test else expected, flush=True)
    print('Expected backup SHA-256:', old_hash, flush=True)
    print('The packaged worker will wait for this script to exit, then run the update.', flush=True)
    print('After the QA GUI opens, verify with:', flush=True)
    print(f'Get-FileHash -Algorithm SHA256 "{target}", "{target}.bak"', flush=True)
    if args.rollback_test:
        print('Expected: a failure dialog saying the previous EXE was restored and relaunched.', flush=True)
    else:
        print('Expected: candidate GUI opens; no failure dialog.', flush=True)
    print('Do not select any game folders or run addon installations in the QA copy.', flush=True)
    updater.start_worker(stage, target, expected, candidate.stat().st_size, 'v1.3')


if __name__ == '__main__':
    main()
