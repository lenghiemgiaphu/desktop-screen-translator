# v2.0 change log

Each batch of the v2.0 upgrade keeps the invariants: `core/` stays Qt-free (enforced by
`tests/test_architecture.py`), old `config.json` / `database.json` files load unchanged (missing
keys fall back to `DEFAULTS`), and the 125 original tests still pass untouched.

## Batch 1: academic UI redesign and OCR refinement

### UI
| Area | Change |
| :-- | :-- |
| `config.py` | New `theme` key (`academic_light` default, `studio_dark`); `sanitize()` normalises (`" Studio-Dark "` -> `studio_dark`) and rejects anything else. Also fixed a latent crash: a non-string `last_target_lang` (e.g. a list) raised `TypeError` inside `sanitize()`. |
| `ui/styles.py` | Rewritten as a token-driven engine: a frozen `Palette` per theme and `overlay_qss / card_qss / dialog_qss / copied_qss / badge_qss(kind, theme)` (+ `saved_qss`). No Qt import. Includes `contrast_ratio()` so the tests can verify WCAG AA for every text/background pair. |
| `ui/overlay.py` | No hardcoded hex colours (a unit test greps for them). `ResultCard` is three bands: pills / source row / divider + translation, with a dedicated Pinyin sub-line under the Chinese side. New `📌` pin and a compact domain-lock dropdown next to the context pill. |
| `ui/settings_dialog.py` | Appearance dropdown with live preview. |
| `main.py` | A pinned overlay is updated in place by a new capture (`update_capture`) instead of being closed and recreated; the tray icon follows the theme accent. |
| `core/context_detector.py` | `DOMAIN_OVERRIDE_CHOICES`, `normalize_domain_override()`, `resolve_context()` (pure, tested). |

Design decisions worth knowing:
- *Pin* always keeps `WindowStaysOnTopHint` (the overlay was already topmost); what it changes is lifetime: a pinned window ignores `Esc`, survives new captures and keeps its position, size, language and domain lock.
- If the domain lock changes while OCR is still running, the finished job is discarded and re-run with the new domain, so the user never sees a result for the wrong domain.
- Pinyin sits under *whichever* text is Chinese (source or translation), not always under the translation, so it always annotates the text it belongs to (`core.text_utils.pinyin_side`).
- Saving with `+ Save` uses the *effective* domain, so locking *Academic* stores `"context": "academic"`.

### OCR (`core/ocr_engine.py`, `core/text_utils.py`)
Failure analysis of the 2 / 20 block-structure failures and the 10 % WER of the monospace case found two causes:
1. `main.py` (confidence ~0) was merged into the label above it: `looks_like_code("main.py")` was false and a lowercase start counts as a continuing sentence.
2. Tesseract splits `glossary.lookup(text)` after the dot (`glossary. lookup`) because the narrow `.` glyph sits in a full-width cell.

Changes: indentation-jump rule (`> 0.8 x line height`, centred text exempt); expanded `_CODE_START` / operator checks, file names and dotted identifiers as code, English-looking starters (`let`, `with`, `type` ...) need a code symbol; `is_short_code_token()` so valid short code / STEM lines survive `MIN_WEAK_LINE_ALNUM`; fixed-pitch detection and dot / bracket re-gluing; weak valid operators and an infix `=` survive the stray-symbol filter; STEM helpers (`is_math_symbol`, `has_math_symbols`, `stem_spacing`, `join_text(..., tight=)`, `pinyin_side`).

### Evidence
See README section 6 and `docs/benchmark_results.md` (with a before/after table against `docs/benchmark_baseline_v1.json`).
