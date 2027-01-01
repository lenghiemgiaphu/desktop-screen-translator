# Threat model

Scope: the Windows tray app (this repository). Method: assets -> trust boundaries -> STRIDE per boundary -> mitigations mapped to
the tests that enforce them -> residual risks. Status: a draft made from the code and documents; **the owner must
review it** (it is not a penetration test, and Windows-specific mitigations are unverified until `docs/MANUAL_QA.md` is run).

## 1. Assets
| Asset | Why it matters |
| :-- | :-- |
| Screen content and recognised text | may contain private data (messages, passwords, documents) |
| API keys (DeepL, Azure, Google Cloud, LLM) | cost and account abuse |
| Glossary, history, translation memory, corrections | derived from what the user read; plain local files |
| Telemetry anon key / device UUID | pseudonymous id; insert-only database |
| Backups / packs / import files | parsed from untrusted files |

## 2. Data flow - exactly what leaves the machine, per feature
```mermaid
flowchart LR
    S[Screen pixels] -->|in memory only| OCR[OCR: Tesseract / Windows / ONNX]
    OCR --> T[Recognised text]
    T --> G[Glossary / packs / database / cache / memory]
    G -->|no match only| E{Engine chain}
    E -->|Google default: text, https| GO[Google unofficial endpoint]
    E -->|your key: text, https| API[DeepL / Azure / Google Cloud / LLM / LibreTranslate]
    E -->|local| AR[Offline model / localhost LLM]
    T -.->|opt-in numbers and enums only| TEL[Telemetry - Supabase, insert-only]
    UPD[Update check, opt-in] -->|GET, version in User-Agent| GH[api.github.com]
    KEY[Keys] --> CM[Windows Credential Manager]
```
| Feature | Leaves the machine? | What |
| :-- | :-- | :-- |
| Capture + OCR | no | screenshots stay in memory (never written to disk) |
| Glossary / pack / memory lookup | no | - |
| Engine chain (Google default) | yes, per enabled engine | text of unresolved lines; AI engine also app name, domain, matched glossary terms; **never images** |
| Selected-text translation | as above | text only; refuses password fields, elevated windows, sensitive apps |
| Telemetry (opt-in, default off) | yes | validated numbers / enums, exception class + `file.py:line:function`; no text, titles, URLs, paths |
| Update check (opt-in, default off) | yes | one GET to GitHub |
| Clipboard fallback for selection | local | Ctrl+C sent to the foreground app; may enter Windows clipboard history (documented) |

## 3. Trust boundaries
Screen content (untrusted, may contain prompt-injection text for LLM engines) | user-configured endpoints | files the user imports (CSV, XLSX,
TMX / TBX, packs, backup zip) | the network (update check, engines, telemetry) | other processes (clipboard, UI Automation, hotkeys).

## 4. STRIDE
| Boundary | Threat (S/T/R/I/D/E) | Mitigation | Enforcing test / doc |
| :-- | :-- | :-- | :-- |
| Engine endpoints | I: key + text over plain http to a remote host | https always; http only for localhost; LAN behind an explicit toggle; URL parsed, not prefix-matched | `tests/test_netpolicy.py` |
| Telemetry endpoint | I/S: look-alike host `http://localhost.evil.com` | same policy | `tests/test_netpolicy.py::TelemetryEndpointTests` |
| Telemetry payload | I: text / paths / titles leak | allow-list sanitiser, schema contract, scrubbed tracebacks | `tests/test_telemetry.py`, `tests/test_schema_contract.py` |
| Sensitive apps | I: password-manager screen sent online | sensitive guard: no history / memory / online engine | `tests/test_v31_core.py` (sensitive tests) |
| Selected text | I/E: password field, elevated window | refused before anything is sent | `tests/test_v31_core.py` |
| Watch mode | I: a private window opens over the watched area and is sent online | windows checked before and after every grab; pauses on another, unknown or sensitive window; free engines only, unless the user allows engines with their own key | `tests/test_watch.py`, `tests/ui/test_qt_watch.py` (window lookup unverified on Windows) |
| On-screen guide | I: a private window lies in the chosen area | windows checked before every grab, nothing is read if one is sensitive; screen text is matched locally, only the pasted label is translated; nothing is stored |
| Backup zip | D: zip bomb | member / size / ratio caps, validate before write | `tests/test_restore_limits.py` |
| Backup zip | T: path traversal | flat archives only | `tests/test_sync_backup.py` |
| Import / packs | T/D: crafted files, formula injection | strict validation, size caps, CSV formula neutralisation, pack checksum | `tests/test_glossary_tools.py`, `tests/test_exporter.py`, `tests/test_v31_core.py` |
| Site rules | D: ReDoS | plain-text rules only, capped (decision #20) | `tests/test_v31_core.py` |
| LLM engine | T: instructions inside screen text | output validated as strict JSON, one string per line; text treated as data | `tests/test_engines.py` |
| Keys | I: keys in logs / config | Credential Manager; never in config / log / telemetry | `tests/test_engines.py`, `tests/test_telemetry.py` |
| Process | D/R: crash on Ctrl+C inside Qt callback | guarded native filter, SIGINT handler | `tests/test_shutdown.py` (Qt wiring unverified) |
| Release | T: tampered binary | SHA-256 of release files; unsigned build (antivirus false positives possible) | `docs/INSTALLER.md` |
| Repository | I: owner's runtime files committed | hygiene test forbids them | `tests/test_repo_hygiene.py` |

## 5. Residual risks (open)
* Google default engine receives text of unresolved lines; it is unofficial and can change or stop (decision #34).
* `history.json` and `tm.sqlite` are unencrypted local files.
* The keyboard-hook fallback can trigger antivirus heuristics; unsigned binaries.
* Watch mode samples 15 points of the area: a smaller window between them is not noticed. A private page inside the watched application itself is noticed only by its title.
* Windows-only mitigations (capture exclusion, clipboard marking, UI Automation refusals) are not verified here.
* CI runs `bandit` (medium severity and above, blocking), `pip-audit` and a CycloneDX SBOM (both informational: a finding does not fail the build).
  No manual penetration test or external security review has been done.
* Telemetry device UUID is pseudonymous, not anonymous.
