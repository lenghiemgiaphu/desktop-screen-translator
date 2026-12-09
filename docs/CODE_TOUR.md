# Code tour: ten guided readings (about one hour in total)

Goal: you can explain every part of the project without notes. For each reading: open the file, read the named functions, then answer the
"explain it back" questions aloud. If you cannot, read again - or tell the committee honestly that you did not write that part
(`docs/AI_ASSISTANCE.md`). Line numbers drift; search for the function names.

| # | Topic | Read | Explain it back |
| :-- | :-- | :-- | :-- |
| 1 (6 min) | Context detection | `core/context_detector.py`: `PROCESS_MAP`, `TITLE_HINTS`, `classify`; `core/web_context.py`: `BUILTIN_RULES`, `resolve` (precedence chain) | Why does Chrome alone give "browser" but a GitHub tab gives "ide"? What overrides what? Why are site rules plain text, not regex (decision #20)? |
| 2 (8 min) | Fuzzy matching, context score, digit guard | `core/glossary.py`: `Glossary.lookup`, `context_adjustment`, `_rebuild` (index); `core/text_utils.py`: `numeric_tokens` | Why can context never invent a match (threshold on base score)? Why is "Step 2" not answered with "Step 1"? What does the (number-set, length) index skip, and why is the result identical to a full scan? |
| 3 (7 min) | Engine chain and circuit breaker | `core/engines/chain.py`: `CircuitBreaker`, `EngineRunner.run`, `EngineChain`; `core/translator.py`: `_lookup`, `translate_texts` | What happens when Google rate-limits? When a key is rejected? Why are errors never cached? What is the order glossary -> memory -> cache -> engines? |
| 4 (7 min) | Translation memory templates | `core/placeholders.py`: `parse`, `align`, `restore`, `plural_key`; `core/tm.py`: `learn`, `lookup` | Why learn only from an unambiguous alignment? What did experiment X2 show for the Japanese word-order case, and why is "no saving" safer than "wrong reuse"? |
| 5 (8 min) | OCR preprocessing and layout | `core/ocr_engine.py`: `preprocess`, `estimate_line_count`, `choose_psms`, `pass_score`, `group_words_into_lines`, `should_merge`, `estimate_fixed_pitch`; `core/ocr/selector.py`: `AutoOcr.recognize` | Why invert dark UIs? Why pick passes by confidence-weighted mass, not mean confidence? When is a monospace repair applied? Why is the benchmark seed 7 no longer a clean test set? |
| 6 (5 min) | Lens geometry | `core/lens_layout.py`: `map_box_to_screen`, `estimate_background`, `readable_text_colour`, `fit_font_size` | How do you map an OCR box to screen pixels at 150 % scaling? How is 4.5:1 contrast guaranteed? |
| 7 (4 min) | SM-2 | `core/srs.py`: `schedule`; `core/study.py` | What are the first two intervals? What happens on a lapse? Where is the schedule stored and why (decision #12)? |
| 8 (7 min) | Privacy / telemetry design | `core/telemetry.py`: `sanitize_payload`, `exception_payload`, `_valid_endpoint`; `core/netpolicy.py`; `supabase/schema.sql`; `tests/test_schema_contract.py`; `docs/THREAT_MODEL.md` | What exactly can leave the machine? Why do tests compare the SQL schema with the Python allow-list? What was the `localhost.evil.com` bug? |
| 9 (5 min) | Windows layer | `core/winhotkey.py`, `ui/hotkeys_native.py`, `core/shutdown.py`, `ui/zorder.py`, `core/winsys.py` | Why `RegisterHotKey` instead of a keyboard hook? What failed in the log (KeyboardInterrupt in the native filter) and how is it contained? Which Windows behaviours are still unverified? |
| 10 (8 min) | Evidence harness | `experiments/x1_context.py` (design docstring), `experiments/stats.py`, `scripts/uict_tools.py` (`reviewed_only`), `scripts/build_report.py` | Why is the oracle knowledge base only a mechanism test? Why do draft items stop at `--allow-draft`? What does McNemar test and why Holm over all comparisons? Which RQs have no result yet? |

After the tour, run `python -m unittest discover -s tests -t .` and change one constant (for example the glossary threshold) to see
which tests fail - that shows you which behaviours the tests pin down.
