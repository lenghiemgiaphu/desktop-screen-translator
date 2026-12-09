# Changelog
All notable changes. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Older history: `docs/CHANGES_v2.md`.

## [4.0.0] - "Evidence-grade release" (partial: see Not done; Windows behaviour unverified)
### Added (release engineering)
- `--version` flag, `CHANGELOG.md`, CONTRIBUTING, CODE_OF_CONDUCT (placeholder), issue / PR templates, `release.yml` (template, never run), Dockerfile (never run), `scripts/reproduce.*`, CITATION.cff, pre-commit config, CI job `research`.
### Security
- Endpoint policy `core/netpolicy.py`: https always; plain http only for localhost; LAN http behind `allow_lan_http` (AI engine, LibreTranslate, Azure, telemetry). Fixes `http://localhost.evil.com` passing a prefix check in telemetry.
- `core/sync.py restore_backup`: member-count, size, total-size and compression-ratio caps; validate-before-write.
### Fixed
- KeyboardInterrupt raised inside the native event filter (`core/shutdown.py`, SIGINT handler in `main.py`). Windows behaviour unverified.
### Added
- One-time hint about the unofficial default engine (`core/engine_hint.py`, config `engine_hint_shown`, EN/VI strings).
- Research harness `experiments/` (X1 context ablation, X2 translation memory, stats, provenance, `run_all`).
- UICT dataset draft (167 items, all `draft_ai`) and `scripts/uict_tools.py`; user-study toolkit `study/`; `scripts/build_report.py`.
- Documents: research questions, datasheet, review workflow, decisions #31-#38, AI assistance, threat model, owner to-do, portfolio pack.
### Not done
- Track P1-P6 (watch mode, explain, CJK reading, hover precision, vision, compare); X3-X5; Windows verification; the PySide6 option.

### Verification on Windows (Python 3.14.6, PySide6 6.12.0)
- `python -m pytest`: 1088 passed, 6 failed, 3 skipped (sau khi dọn file rác còn 5 failed)
- `python -m ruff check .`: All checks passed (0 errors)
- `python -m mypy core/`: 30 errors in 18 files (checked 65 source files; 6 missing library stubs, 24 type annotations/None checks)
