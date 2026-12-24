# Changelog

## v1.2 — December 23, 2026

- Discover, validate and cache published Zeal fingerprint manifests for standard and internal private variants.
- Recognize manually installed published builds, including older betas and offline cached hashes.
- Preserve internal private builds and report newer private fingerprints without offering a public download.
- Verify standard beta archive and binary hashes before file installation.
- Add a standalone JSON generator and Linux publication helper that never uploads the private ZIP.
- Add download cleanup regression tests for official and beta updates; do not delete existing game-folder ZIPs.
- Bump application, settings and Windows executable metadata to 1.2.

## v1.1 — December 23, 2026

- Add an opt-in Anarky Beta entry above official Zeal versions, using published compiled beta releases from the AnarKyx01/Zeal fork.

- Rebrand the application as QuarmPlus and remove the former designation from user-facing branding.
- Point project links and release lookups to AnarKyx01/QuarmPlus.
- Preserve original project attribution in README and CREDITS.md.
- Bump application, settings header and Windows EXE version metadata to 1.1.
- Rename the Links buttons to Quarm Server GIT and Quarm Database GIT.

## v1.0 — November 26, 2026

First unofficial maintenance version, based on blastlaster’s Quarm+ v0.3.3.1.
This changelog covers changes made since we began maintaining this version.
Upstream ownership and attribution remain unchanged; this is a separate version line.

### Updater fixes

- Detect the installed Zeal binary by SHA-256 against official release content and previously verified records, with a clearly identified JSON fallback.
- Update stale saved versions after a verified binary match, without reinstalling.
- Retain version fingerprints after successful Zeal installs; reject stale verified records when the binary changes.
- Verify unknown binaries against the latest official archive during online checks without extracting into the game folder or executing addon code.
- Compare addon button states using the full saved release tag, avoiding false update warnings from legacy truncated normalized versions.
- Fixed Zeal and QuarmTool release-tag handling, including `v` prefixes and four-part version numbers.
- Improved release-asset selection and comparisons for nonstandard version tags.
- Record installed versions only after a successful installation.
- Stop failed update checks from reporting everything as current or caching failures.
- Select the latest stable release after a successful check while retaining manual version selection.
- Clear affected version records when installation directories change.
- Preserve detailed errors and add rotating diagnostic logs.

### Installation and recovery

- Download, extract and validate archives before changing installed files.
- Add rollback for handled installation errors across addons, UIs and spell effects.
- Preserve custom UIs, texture paths and supported multi-folder UI packages.
- Prevent failed downloads or extraction from changing working files or UI settings.
- Validate archive paths, destination names, entry counts and unpacked sizes.
- Use separate temporary staging directories for each operation.
- Make incompatible-UI removal recoverable and allow Quarm Patcher repairs.
- Correct archive detection for download URLs containing query parameters.

### Settings and configuration

- Save settings as `qp_settings.json` beside `QuarmPlus.exe`.
- Import existing `qp_settins.json` or `settings.json` when the new file is absent, preserving the original.
- Identify the settings file with `"QuarmPlus Version": "v1.0"` as its first field and persist the current application version during migration.
- Retain installation paths, addon versions, section preferences and custom UIs.
- Validate settings and preserve invalid files for recovery.
- Write JSON and INI changes atomically and retain backup copies.
- Preserve unrelated INI settings, comments, legacy encoding and mixed model preferences.
- Apply only edited Advanced Configurator fields and validate display/FPS values.
- Preserve Zeal map labels, raid visibility and other preferences during optimization.

### Interface

- Add Quarm Database under Links, opening https://github.com/SecretsOTheP/quests (December 6, 2026).
- Add a collapsible Links section below Utilities, with a Quarm Server button opening https://github.com/SecretsOTheP/EQMacEmu.
- Show directory-selection buttons in yellow until a valid folder is selected, then blue with a checkmark. The Zeal folder must contain eqgame.exe; addon destinations may be selected before installation.
- Shorten Addons action bars and add a globe button beside each one.
- Open each addon’s GitHub repository in the default browser.
- Retain Zeal and QuarmTool version dropdowns.
- Support keyboard activation of globe buttons and draw icons without requiring emoji fonts.
- Guard against overlapping operations within one launcher instance.
- Allow only one launcher in a Windows session using a named mutex, including copies started from different folders. A second launch shows a message and exits.
- Release the instance lock when the process exits; Windows also cleans it up after a crash.

### Windows build

- Produce `QuarmPlus.exe`; keep v1.0 in the application and EXE version properties.
- Support 64-bit Python 3.12 and 3.14, including Python 3.14.6.
- Use version-specific environments and hash-locked build dependencies.
- Fall back to `python` when the Python Launcher is unavailable.
- Include dependency metadata to fix the packaged “No package metadata was found for requests” startup error.
- Run a startup self-test on the generated EXE before reporting build success.
- Remove runtime dependency installation and correct bundled icon lookup.

### Validation and remaining work

- 71 regression tests pass on Python 3.12 and 3.14.6 on Linux.
- A Linux packaged startup check passed before the latest interface changes.
- User screenshots confirm an earlier v1.0 Windows build starts; the latest settings, globe-button and single-instance changes await Windows verification.
- 26 original audit findings have targeted fixes; overlapping-operation risks are mitigated rather than fully resolved.
- Network operations remain synchronous. The single-instance guard is scoped to one Windows session and updated launcher copies; automatic recovery after power loss or forced termination remains unfinished.
- Installation overlays preserve unrelated customizations and can retain obsolete files.
