# Accessibility: what was checked, and what was not

Status after 4.2.0. This page lists only what a script or a test actually measured. **No screen reader, no keyboard-only walk-through,
no high-contrast session and no user with an impairment was involved**, so the application must not be described as "accessible":
it has some accessible-by-construction properties and a list of known gaps.

Reproduce every number below: `python scripts/audit_accessibility.py` (static, no Qt) and `python -m pytest tests/test_ui_themes.py`.

## Measured (static analysis and token arithmetic)

<!-- audit:start -->
* **Colour contrast of the themes:** 200 (text, background) and non-text pairs over 4 themes (`academic_light`, `studio_dark`,
  `midnight_glass`, `sepia_paper`), 0 failures against WCAG 2.x AA (4.5:1 for text, 3:1 for non-text); the lowest text ratio is 4.52.
  This is arithmetic on the colour tokens in `ui/styles.py` (also asserted by `tests/test_ui_themes.py`), not a measurement of what
  is drawn on a real screen (anti-aliasing, DWM transparency in `midnight_glass`, user colour profiles are not covered).
* **Accessible names (`setAccessibleName` / `setAccessibleDescription`):** 58 controls (buttons, inputs, tables ...) are assigned to `self.<attr>`
  in 37 `ui/` files and 14 of them get an accessible name. 0 icon-only buttons without a name were found; the scan sees only
  attributes, not controls created in loops or kept in local variables, so these counts are a floor. Controls made by the helpers of
  `ui/form_kit.py` are not counted; there a settings row passes its title to its control as the accessible name.
* **Inputs without an accessible name:** 15 line edits, combo boxes, spin boxes and text edits assigned to `self.<attr>` have no
  `setAccessibleName`. Some are covered by a visible label through `setBuddy` / `QFormLayout.addRow` (the audit does not follow that
  association): which ones are NOT yet known. Treat all 15 as unreviewed.
* **Keyboard:** 12 shortcut definitions (overlay: Ctrl+S, Ctrl+K, Ctrl+R, Ctrl+E, Ctrl+M, Ctrl+A; glossary manager: Ctrl+K and a configurable one;
  settings: Ctrl+F; history: Ctrl+F, Ctrl+Z, Del)
  and **0** `setTabOrder` calls: the tab order is whatever Qt derives from creation order and has not been reviewed.
* **System high contrast / forced colours:** the source contains no reference to the Windows high-contrast setting
  (`SPI_GETHIGHCONTRAST`, ...): **the application does not react to it**.
<!-- audit:end -->

## Present by construction (read from the code, not tested with assistive technology)
* Standard Qt widgets are used (QPushButton, QLineEdit, ...), which expose roles and names through Qt's accessibility bridge on Windows (UI Automation).
* Information is not carried by colour alone in the result cards: the source badge has text ("Local DB", "Google", ...), the confidence is printed.
* Text colours come from theme tokens, with four themes including a dark one. There is **no** setting for font size or family (searched `config.py` and the settings dialog): users who need larger text depend on Windows display scaling, which is untested (see below).

## Not tested (and therefore unknown)
1. Narrator / NVDA / JAWS: whether names, roles, states and the popup's appearance are announced, and in a sensible order.
2. A full keyboard-only path: open the capture overlay, choose a region, reach the result, copy, save to the glossary, close, without the mouse.
   (The global capture hotkey and region selection with a mouse are inherently pointer-based: an alternative is not implemented. The cards of watch mode and of the on-screen guide never take the focus, so their buttons need a pointer.)
3. Windows High Contrast themes and forced colours (known not handled, see above).
4. Display scaling at 125 / 150 / 200 % and per-monitor DPI on a real desktop (the popup layout is tested offscreen at its minimum width only).
5. Focus visibility on every control and focus return when a dialog closes.
6. Reduced motion (there is an effects setting, but its effect on vestibular comfort was not assessed).
7. Text alternatives for the illustrations, captions for any audio (read-aloud is optional output, not a required channel).
8. Any user testing with people who use assistive technology.
