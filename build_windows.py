"""Build the QuarmPlus Windows release using Python 3.12 or 3.14 x64."""
from pathlib import Path
import os
import struct
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent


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
    commands = [
        [python, '-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:', '-r', lock],
        [python, '-m', 'unittest', 'discover', '-s', 'tests', '-v'],
        [python, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
         '--name', 'QuarmPlus', '--icon', 'quarmplus.ico', '--version-file',
         'windows_version_info.txt', '--add-data', 'quarmplus.ico;.',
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
    print('\nBuilt and passed startup self-test: %s' % output)
    print('Close EverQuest before updating files.')


if __name__ == '__main__':
    os.environ['PYTHONUTF8'] = '1'
    try:
        build()
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print('\nBuild failed: %s\nNo successful EXE build is claimed.' % error, file=sys.stderr)
        sys.exit(1)
