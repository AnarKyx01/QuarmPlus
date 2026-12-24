@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
py -3.14 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>nul
if not errorlevel 1 (
  py -3.14 build_windows.py
  goto finished
)
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>nul
if not errorlevel 1 (
  py -3.12 build_windows.py
  goto finished
)
python -c "import struct, sys; assert sys.version_info[:2] in ((3,12),(3,14)) and struct.calcsize('P') == 8" >nul 2>nul
if not errorlevel 1 (
  python build_windows.py
  goto finished
)
echo Install 64-bit Python 3.14 or 3.12, including Tcl/Tk, from:
echo https://www.python.org/downloads/windows/
pause
exit /b 1
:finished
set BUILD_RESULT=%errorlevel%
pause
exit /b %BUILD_RESULT%
