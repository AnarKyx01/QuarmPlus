"""Windows session-wide single-instance guard; no third-party dependencies."""
import atexit
import ctypes
from ctypes import wintypes
import sys

# Retain the v1.0 internal mutex identity for cross-version locking.
MUTEX_NAME = r'Local\QuarmPlus.Unofficial.SingleInstance'
ERROR_ALREADY_EXISTS = 183
_lock_handle = None


def _kernel32():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    return kernel


def acquire_instance_lock():
    """Return False for another running copy; retain a handle until process exit."""
    global _lock_handle
    if sys.platform != 'win32' or _lock_handle is not None:
        return True
    kernel = _kernel32()
    ctypes.set_last_error(0)
    handle = kernel.CreateMutexW(None, False, MUTEX_NAME)
    error = ctypes.get_last_error()
    if not handle:
        raise OSError(error, 'Cannot create the QuarmPlus single-instance lock')
    if error == ERROR_ALREADY_EXISTS:
        kernel.CloseHandle(handle)
        return False
    _lock_handle = handle
    # Windows also closes this handle after a crash or forced termination.
    atexit.register(kernel.CloseHandle, handle)
    return True


def _show_message(text, error=False):
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    user.MessageBoxW.restype = ctypes.c_int
    user.MessageBoxW(None, text, 'QuarmPlus', 0x10 if error else 0x40)


def enforce_single_instance():
    try:
        acquired = acquire_instance_lock()
    except OSError as error:
        _show_message('QuarmPlus cannot start because its single-instance lock could not be created.\n\n' + str(error), error=True)
        raise SystemExit(1)
    if not acquired:
        _show_message('QuarmPlus is already running. Use the existing window.')
        raise SystemExit(0)
