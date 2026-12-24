"""Build the QuarmPlus Windows release using Python 3.12 or 3.14 x64."""
from pathlib import Path
import os
import hashlib
import struct
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent


def write_checksum(output):
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_name(output.name + '.sha256').write_text(digest + '  QuarmPlus.exe\n', encoding='ascii')


def build():
    version = sys.version_info[:2]
    if sys.platform != 'win32':
        raise RuntimeError('Run this builder on Windows.')
    if version not in ((3, 12), (3, 14)) or struct.calcsize('P') != 8:
        raise RuntimeError('Use 64-bit Python 3.12 or 3.14, including Tcl/Tk.')
    lock = 'requirements-windows-py314.lock' if version == (3, 14) else 'requirements-windows.lock'
    environment = ROOT / ('.venv-windows-py%d%d' % version)
    print('Building with Python %s (%d-bit)' % (sys.version.split()[0], struct.calcsize('P') * 8), flush=True)
    venv.EnvBuilder(with_pip=True).create(environment)
    python = str(environment / 'Scripts' / 'python.exe')
    pip_install = [python, '-m', 'pip', '--isolated', 'install', '--index-url',
                   'https://pypi.org/simple', '--require-hashes', '--only-binary=:all:']
    commands = [
        pip_install + ['--upgrade', '-r', 'requirements-bootstrap.lock'],
        pip_install + ['-r', lock],
        [python, '-m', 'unittest', 'discover', '-s', 'tests', '-v'],
        [python, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
         '--name', 'QuarmPlus', '--icon', 'quarmplus.ico', '--version-file',
         'windows_version_info.txt', '--add-data', 'quarmplus.ico;.', '--add-data', 'quarmplus_art.png;.',
         '--recursive-copy-metadata', 'requests', '--recursive-copy-metadata', 'py7zr',
         '--copy-metadata', 'packaging', '--copy-metadata', 'psutil', 'QuarmPlus.py'],
    ]
    for command in commands:
        subprocess.run(command, cwd=ROOT, check=True)
    output = ROOT / 'dist' / 'QuarmPlus.exe'
    if not output.is_file():
        raise RuntimeError('PyInstaller completed without the expected EXE.')
    # Run the actual bundled EXE; successful compilation alone cannot catch
    # missing package metadata or modules. This mode performs no game writes.
    subprocess.run([str(output), '--self-test'], cwd=ROOT, check=True, timeout=60)
    write_checksum(output)
    print('\nBuilt and passed startup self-test: %s' % output)
    print('Close EverQuest before updating files.')


if __name__ == '__main__':
    os.environ['PYTHONUTF8'] = '1'
    try:
        build()
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print('\nBuild failed: %s\nNo successful EXE build is claimed.' % error, file=sys.stderr)
        sys.exit(1)
