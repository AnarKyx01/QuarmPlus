import unittest
from unittest.mock import Mock, patch
import quarmplus_instance as instance


class InstanceTests(unittest.TestCase):
    def setUp(self):
        self.platform = patch.object(instance.sys, 'platform', 'win32')
        self.platform.start(); self.addCleanup(self.platform.stop)
        lock = patch.object(instance, '_lock_handle', None)
        lock.start(); self.addCleanup(lock.stop)
        self.kernel = Mock()
        self.kernel.CreateMutexW.return_value = 0x123456789
        self.patches = [patch.object(instance, '_kernel32', return_value=self.kernel),
                        patch.object(instance.ctypes, 'set_last_error', create=True),
                        patch.object(instance.ctypes, 'get_last_error', return_value=0, create=True),
                        patch.object(instance.atexit, 'register')]
        self.mocks = [item.start() for item in self.patches]
        for item in self.patches:self.addCleanup(item.stop)

    def test_first_instance_retains_full_handle_until_exit(self):
        self.assertTrue(instance.acquire_instance_lock())
        self.kernel.CreateMutexW.assert_called_once_with(None, False, instance.MUTEX_NAME)
        self.assertEqual(instance._lock_handle, 0x123456789)
        self.mocks[3].assert_called_once_with(self.kernel.CloseHandle, 0x123456789)
        self.kernel.CloseHandle.assert_not_called()
        self.assertTrue(instance.acquire_instance_lock())
        self.assertEqual(self.kernel.CreateMutexW.call_count, 1)

    def test_second_instance_closes_its_handle_and_is_rejected(self):
        self.mocks[2].return_value = instance.ERROR_ALREADY_EXISTS
        self.assertFalse(instance.acquire_instance_lock())
        self.kernel.CloseHandle.assert_called_once_with(0x123456789)
        self.mocks[3].assert_not_called()
        self.assertIsNone(instance._lock_handle)

    def test_creation_failure_refuses_unprotected_start(self):
        self.kernel.CreateMutexW.return_value = None
        self.mocks[2].return_value = 5
        with self.assertRaises(OSError):instance.acquire_instance_lock()
        self.kernel.CloseHandle.assert_not_called()

    def test_non_windows_does_not_load_windows_dll(self):
        with patch.object(instance.sys, 'platform', 'linux'):
            self.assertTrue(instance.acquire_instance_lock())
        self.mocks[0].assert_not_called()

    def test_duplicate_start_shows_message_and_exits(self):
        with patch.object(instance, 'acquire_instance_lock', return_value=False), patch.object(instance, '_show_message') as message:
            with self.assertRaises(SystemExit) as error:instance.enforce_single_instance()
        self.assertEqual(error.exception.code, 0)
        self.assertIn('already running', message.call_args.args[0])

    def test_lock_error_shows_error_and_exits(self):
        with patch.object(instance, 'acquire_instance_lock', side_effect=OSError(5, 'Access denied')), patch.object(instance, '_show_message') as message:
            with self.assertRaises(SystemExit) as error:instance.enforce_single_instance()
        self.assertEqual(error.exception.code, 1)
        self.assertTrue(message.call_args.kwargs['error'])
