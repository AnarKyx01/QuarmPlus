import unittest
from unittest.mock import patch
from pathlib import Path
import subprocess
import build_windows


class WindowsBuildTests(unittest.TestCase):
    def test_rejects_non_windows(self):
        with patch.object(build_windows.sys, 'platform', 'linux'):
            with self.assertRaisesRegex(RuntimeError, 'Windows'):
                build_windows.build()

    def test_rejects_unsupported_version(self):
        with patch.object(build_windows.sys, 'platform', 'win32'), patch.object(build_windows.sys, 'version_info', (3, 13)):
            with self.assertRaisesRegex(RuntimeError, '3.12 or 3.14'):
                build_windows.build()

    def test_versions_select_correct_lock_and_isolated_environment(self):
        for version, lock, folder in [((3, 12), 'requirements-windows.lock', '.venv-windows-py312'),
                                       ((3, 14), 'requirements-windows-py314.lock', '.venv-windows-py314')]:
            with self.subTest(version=version), patch.object(build_windows.sys, 'platform', 'win32'), patch.object(build_windows.sys, 'version_info', version), patch.object(build_windows.struct, 'calcsize', return_value=8), patch.object(build_windows.venv, 'EnvBuilder') as builder, patch.object(build_windows.subprocess, 'run') as run, patch.object(Path, 'is_file', return_value=True), patch.object(build_windows, 'write_checksum') as checksum, patch('builtins.print'):
                build_windows.build()
                self.assertEqual(builder.return_value.create.call_args.args[0].name, folder)
                commands = [call.args[0] for call in run.call_args_list]
                self.assertEqual(commands[0][-1], 'requirements-bootstrap.lock')
                self.assertEqual(commands[1][-1], lock)
                for command in commands[:2]:
                    self.assertIn('--require-hashes', command)
                    self.assertIn('--isolated', command)
                    self.assertIn('--only-binary=:all:', command)
                self.assertEqual(commands[2][1:4], ['-m', 'unittest', 'discover'])
                self.assertEqual(commands[3][1:3], ['-m', 'PyInstaller'])
                for name in ('requests', 'py7zr'):
                    self.assertIn(['--recursive-copy-metadata', name], [commands[3][i:i+2] for i in range(len(commands[3])-1)])
                self.assertEqual(commands[4], [str(build_windows.ROOT / 'dist' / 'QuarmPlus.exe'), '--self-test'])
                self.assertEqual(run.call_args_list[4].kwargs['timeout'], 60)
                checksum.assert_called_once_with(build_windows.ROOT / 'dist' / 'QuarmPlus.exe')
                self.assertIn('quarmplus_art.png;.', commands[3])

    def test_failed_install_stops_before_tests_and_packaging(self):
        with patch.object(build_windows.sys, 'platform', 'win32'), patch.object(build_windows.sys, 'version_info', (3, 14)), patch.object(build_windows.struct, 'calcsize', return_value=8), patch.object(build_windows.venv, 'EnvBuilder'), patch.object(build_windows.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'pip')) as run, patch('builtins.print'):
            with self.assertRaises(subprocess.CalledProcessError):
                build_windows.build()
            self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
