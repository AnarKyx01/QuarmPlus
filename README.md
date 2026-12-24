# QuarmPlus v1.2

QuarmPlus is an independent fork maintained by [AnarKyx01](https://github.com/AnarKyx01), based on the original [Quarm+](https://github.com/blastlaster/QuarmPlus) by [blastlaster](https://github.com/blastlaster). Credit for the original application and icon belongs to blastlaster.

- **QuarmPlus:** https://github.com/AnarKyx01/QuarmPlus
- **Original Quarm+ project:** https://github.com/blastlaster/QuarmPlus
- **Anarky Zeal beta:** https://github.com/AnarKyx01/Zeal
- **Official Zeal releases:** https://github.com/CoastalRedwood/Zeal

## New in v1.2

- Verify manually installed Anarky standard and internal private binaries against published SHA-256 fingerprints, including older beta releases.
- Discover published beta manifests and cache public fingerprints offline. Optional local `zeal-builds.json` beside the EXE recognizes an unpublished build.
- Keep the installed private build selected; a newer internal build is reported but never downloaded or replaced by the standard release automatically.
- Verify both the standard ZIP and its contained Zeal binary before installing.
- Generate release fingerprints with `quarmplus_beta.py`; automate Linux publication with `tools/publish_zeal_beta.sh`.
- Test temporary archive cleanup on successful, failed and verification-only official Zeal downloads.

See [Zeal beta publication instructions](ZEAL_BETA_RELEASE.md). Publish only the standard
ZIP and `zeal-builds.json` to GitHub. The manifest may contain the private
binary SHA-256 for identification, but never its archive name, download link,
or contents. Private builds are installed manually through your internal workflow.
Official Zeal remains the default for new users.

## Earlier improvements (v1.1)

- Updated branding and project/release URLs to QuarmPlus.
- Added Anarky Beta above official Zeal versions.
- Renamed Quarm Server GIT and Quarm Database GIT links.
- Preserved original project attribution.

**This ZIP contains source and build tools, not a compiled Windows executable.**
Windows compilation, packaged-GUI startup, and native Windows file-lock behavior
have not been tested in this Linux workspace.

## Earlier improvements (v1.0)

- Fixed exact Zeal and QuarmTool release tags and four-component comparisons.
- Preserved useful errors; added a rotating, persistent log.
- Validated/staged archives before changing installed files.
- Added exception rollback for Zeal, QuarmTool, Patcher, UI and effect files.
- Preserved custom UIs and existing Zeal UI textures without relocating them.
- Fixed multi-folder UI archives, old extraction leftovers, and early version
  bookkeeping. Custom UI folder edits are validated and honored on reinstall.
- Made JSON and INI writes atomic; retained recovery copies and original INI
  comments, unrelated settings, mixed model preferences and legacy encoding.
- Keep portable settings beside the EXE as `qp_settings.json`, with legacy import/recovery.
- Invalidated version records when their selected installation folder changes.
- Prevented reentrant mutations; removed application-event pumping during writes.
- Stopped failed checks from claiming everything is current or caching failures.
- Preserved external map labels, raid visibility and other Zeal preferences when
  applying the video/FPS optimization preset.
- Pinned dependencies and Windows build hashes; removed runtime pip bootstrapping.
- Compact Addons bars with globe buttons opening their GitHub repositories.

See `AUDIT_FIXES.md` for every original finding and its remediation status.

## Run from source on Windows

1. Install **64-bit Python 3.14 or 3.12**, including Tcl/Tk. The Python Launcher is optional.
2. Extract the ZIP to a writable folder.
3. Before first launch, optionally copy your existing Quarm+ `settings.json`
   beside `QuarmPlus.py`. The original is preserved during import.
4. In a terminal in this folder:

   ```bat
   python -m venv .venv-source
   .venv-source\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-windows-py314.lock
   .venv-source\Scripts\python.exe QuarmPlus.py
   ```

The example uses Python 3.14. For Python 3.12, use `requirements-windows.lock`
instead. Both Windows lockfiles include build dependencies, so source setup also prepares
the optional EXE build. For non-Windows development use `requirements.txt`;
actually launching/patching the game is intended for Windows.

Keep `QuarmPlus.py`, `quarmplus_support.py`, `quarmplus_instance.py` and `quarmplus_beta.py` together.

## Build a Windows EXE

On Windows with Python 3.14 or 3.12 x64 installed, double-click `BUILD_WINDOWS.cmd`.
The script tries the Python Launcher first, then `python` on PATH. It selects the
matching lockfile and creates a separate environment for each Python version.
If you see the Python `>>>` prompt, type `exit()` before running Windows commands.
You can also run `python build_windows.py` from Command Prompt in this folder.
It installs pinned, hash-checked wheels, runs the regression tests, and invokes
PyInstaller with dependency metadata included. It then runs the generated EXE
with `--self-test` to verify bundled imports and metadata without opening the GUI
or changing settings or game files. A successful build produces:

```text
dist\QuarmPlus.exe
```

The Windows build has not been executed here. A Linux one-file build passed the
startup self-test (using explicit Linux Tcl shared libraries); this does not
validate the Windows GUI. Windows wheel compatibility was checked
against PyPI metadata; that is not a substitute for compiling and smoke-testing.

## Settings, backups and logs

Windows settings: `qp_settings.json` beside `QuarmPlus.exe` (beside `QuarmPlus.py`
when running from source). The EXE folder must be writable.

Windows log: `%LOCALAPPDATA%\QuarmPlus\quarmplus-update.log`

Logs rotate at 1 MiB, retaining three old files. Settings and configuration
writes retain a `.bak` recovery copy (`qp_settings.json.bak` for settings). Invalid settings are copied to a timestamped
`.invalid-*` file before recovery. If `qp_settings.json` is absent, import `qp_settins.json` or `settings.json`
from beside the EXE/source, then `%LOCALAPPDATA%\QuarmPlus`, then the launch
working directory. Original files are preserved. An existing `qp_settings.json`
always takes precedence. The first field is `"QuarmPlus Version": "v1.2"`;
legacy `version` fields are accepted during import.

Zeal detection checks the actual `zeal.asi` SHA-256 fingerprint first. The official
v1.5.2 fingerprint is included, so that build can be identified offline even when
imported settings are stale. Previously verified fingerprints are saved in the
Zeal record. For unrecognized files, a successful online check can download the
latest official archive solely to compare its binary fingerprint; it does not
install or execute the download. A verified match updates the saved version.
If the binary cannot be identified, the saved JSON version is an explicitly
unverified fallback. A changed file cannot reuse a previous verified fingerprint.
The standard Zeal Windows file-version resource is not used because the v1.5.2
release source still sets that resource to 1.0.0.1. This check identifies the
Zeal binary; it does not verify every associated UI file.

The launcher selects the latest stable version by default after a successful check. Use
the dropdown to deliberately install an older version or the Anarky Beta. Installed betas retain their beta channel. An installed version is
stored exactly as GitHub names its tag. The public beta catalog is cached in
`zeal-beta-cache.json` beside the EXE. Identical fingerprints across tags are ambiguous
without a prior verified record; missing or invalid manifests are not guessed. Existing UI folders with no trusted
version record remain unknown; presence alone never labels them current.

Archive installs overlay downloaded files, retaining unrelated existing files.
Successful updates can therefore leave obsolete upstream files in place. This
is deliberate to avoid deleting user customizations without an explicit manifest.
Ambiguous custom UI packages are rejected rather than guessing their layout.
Downloads and version-verification archives use temporary directories and are
removed on ordinary success or failure. Existing ZIPs in game folders are not
automatically removed; abrupt termination can leave an OS temporary directory.

An ordinary exception during installation triggers rollback. If rollback itself
fails, the error/log names the retained transaction directory containing backups.
Abrupt process termination or power loss is not an automatic recovery scenario.

Prior `temp_ui_*` / `temp_tga_*` backups from the original Quarm+ are neither
deleted nor automatically restored. Preserve and inspect them if the original
updater already displaced your UI. Cleanup of incompatible UIs now moves the
folders to a timestamped recovery directory instead of permanently deleting them.

Close EverQuest and other launchers before changing game files. This version
uses a Windows named mutex to allow only one launcher in the same Windows
session, including copies started from different folders. A second launch shows
“QuarmPlus is already running” and exits. Windows releases the lock when the process
ends, including after a crash. Older launcher versions do not honor this lock,
and other Windows sessions are independent. Startup self-test mode exits without
opening the launcher and does not take the lock.

## Validation and remaining limits

- The v1.0 baseline passed 71 tests on Linux with Python 3.12 and Python 3.14.6.
  These are historical results in `test-results-v1.0.txt` and `test-results-python314.txt`.
  The v1.1 baseline passed 79 tests (historical validation).
  All 92 v1.2 regression tests passed on Python 3.12 including source startup, with an additional mocked Linux publishing check.
  See `test-results.txt`. Native Windows verification and live beta release testing are pending.
- Source imports and Python syntax were checked.
- Genuine 7z extraction was tested using the pinned py7zr package.
- Real current Zeal, Nillipuss 1080p and KaichoFX ZIP layouts were inspected.
- Windows runtime/build dependency versions and wheel compatibility were checked;
  `windows-dependency-audit.json` records the advisory lookup. No matches were
  returned on November 26, 2026. This does not establish future vulnerability status.
- No live game files, real user settings, or native Windows GUI were exercised.
- Network operations are still synchronous and can pause the window during
  timeouts/retries. A background worker/cancellation implementation is deferred.
- Patcher repair uses the original known QuarmPatcher 0.2 download, not an
  independently discovered newer patcher release.
- Download authenticity relies on HTTPS and the selected upstream host; there
  is no independent release-signature verification.
- Compatible Windows wheels and exact package hashes are locked, but build
  byte-for-byte reproducibility and code signing are not claimed.

## Upstream attribution

Original project and icon: https://github.com/blastlaster/QuarmPlus

Base source: `Quarm+ (0.3.3.1)` retrieved November 26, 2026. `upstream.patch`
contains historical v1.0 main application changes; `quarmplus_support.py` contains the
new support layer. Original author attribution is retained; no upstream
endorsement or new upstream license is asserted.
