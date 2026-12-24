# Audit remediation status — v1.0

Status describes source changes and isolated regression coverage, not Windows
production certification. Original full audit was against upstream 0.3.3.1.

| ID | Finding | v1.0 status |
|---|---|---|
| A01 | Zeal loses `v` prefix | Fixed: canonical lookup and exact returned-tag storage. |
| A02 | Useful error overwritten | Fixed: detailed final errors and rotating persistent log. |
| A03 | UI moved before archive validation | Fixed: stage before live writes; no custom UI relocation. |
| A04 | First asset assumed to be ZIP | Fixed: select expected archive; reject ambiguity. |
| A05 | Partial install with no rollback | Fixed for handled exceptions across app/UI/effect installs; abrupt termination excluded. |
| A06 | Working-directory settings | Fixed: settings path anchored beside EXE/source as qp_settings.json, independent of working directory, plus legacy import. |
| A07 | Truncated settings on write failure | Fixed: staged atomic writes and last-good backups. |
| A08 | Invalid settings types crash startup | Fixed: schema checks, invalid-file preservation and recovery notice. |
| A09 | Failed checks claim current | Fixed: failed checks retained separately and visibly reported. |
| A10 | Four-part versions truncated | Fixed: complete version comparison. |
| A11 | Existing unknown UI labeled latest | Fixed: no optimistic initialization; UI install can explicitly repair existing files. Historic wrong records cannot be identified retroactively. |
| A12 | Extra UI archive roots discarded | Fixed: all supported built-in roots retained; ambiguous custom layouts rejected. |
| A13 | Failed UI download changes INI | Fixed: INI change is committed with a successful file transaction. |
| A14 | UI metadata advances before install | Fixed: metadata committed after install success. |
| A15 | Folder edit escapes uifiles | Fixed: single-name validation and resolved containment. |
| A16 | Rename collision silently repoints | Fixed: reject collisions; roll back rename on settings-save failure. |
| A17 | Failed effect extraction empties effects | Fixed: validate/stage first and transactionally overlay files/config. |
| A18 | Query makes 7z look like ZIP | Fixed: extension from URL path. |
| A19 | Nested UI operations/races | Mitigated: busy guards and idle-only progress repaint prevent reentrant callbacks. Windows named mutex now blocks a second updated launcher in the same session. Background I/O/cancellation remains deferred; older launchers and other sessions do not honor this guard. |
| A20 | Global version state survives folder changes | Fixed: invalidate affected component versions when selecting another installation. |
| A21 | Stale extraction content installed | Fixed: unique per-operation stages; old temp folders are ignored. |
| A22 | Flattened texture paths collide | Fixed: no flattened texture movement. |
| A23 | QuarmTool loses `v` prefix | Fixed alongside Zeal; exact actual tag saved. |
| A24 | API failures cached an hour | Fixed: failed lookups are not cached as results. |
| A25 | Update notice leaves older selection | Fixed: successful checks select latest stable; explicit dropdown selection can override afterward. |
| A26 | Stale configurator snapshot loses edits | Fixed: only changed fields are applied to the current file; mixed model preferences retained unless explicitly changed. |
| A27 | Frozen EXE runs itself as pip | Fixed: clear startup error; source/build installation is explicit. |

Additional changes cover bounded logs, explicit archive limits, pinned and
hash-checked Windows dependency resolution, safe process argument lists,
recoverable incompatible-UI removal, icon resource lookup, and preservation
of the user's map configuration during optimization.

26 audit items have targeted fixes; A19 is explicitly classed as mitigated.
No executable or native Windows GUI test is included in this validation claim.
