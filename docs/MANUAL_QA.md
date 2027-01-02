# Manual QA checklist (Windows 10/11)

The Qt layer (tray, hotkey, snipping overlay, result window) and the Win32 foreground
detection need a real desktop, so they are verified by hand. Tick each box on your own
machine **before** you publish the repository or quote a feature on a CV.

Start with the diagnosis, which reports missing packages, the Tesseract path and OCR packs:

```bash
python main.py --check
```

## Before the v4.3.2 tag (about 15 minutes, real desktop)
This is the version for the user study, so the first six decide about the release. They also cover what was still open from 4.3.0 and 4.3.1. Record date, Windows build and result for every line.

- [ ] **MyMemory:** Settings > engines: switch MyMemory on and Google off, `F8` on an English button that was not captured before: a Vietnamese translation appears, marked MyMemory. Switch Google on again.
- [ ] **List items:** `F8` on a web page with a bulleted list whose items run over two lines: one result per item, no `+` or `e` in front, and no large gap in the window.
- [ ] **Speed and window size:** start the application, wait 10 s, `F8` and select a single button, then a menu with several entries: right text, both in about a second or less, and the second window is taller than the first.
- [ ] **The programs of the study:** open a menu in VS Code, in LibreOffice and in Krita, press `F8` while it is open, select one entry: the entry is read correctly and translated.
- [ ] **Network:** disconnect it, capture a new label: an error. Connect it again, wait until a web page loads, capture the same label again: it is translated.
- [ ] **Settings:** open them and press `F8`: Settings comes to the front, no selector appears. Close Settings, `F8`: capture works.
- [ ] **Lens:** `F8` > *Lens*, select a paragraph: the translation is about as tall as the original and lies on it. `Esc` with the result window active: window and Lens are gone.
- [ ] **On-screen guide:** open Notepad, paste `Click Edit > Select All`, choose the Notepad window as the area: *Edit* is framed. Open the menu, next step: *Select all* is framed, and the menu stays open.

After the release: the `.exe` starts (note any SmartScreen message), captures, and Tray > What's new shows the 4.3.2 notes.

## Still open from v4.3.0 (not needed for the study)
- [ ] Guide with a step that names a control that is not there (`Click Zebra`): it says so and frames nothing.
- [ ] Watch a video with subtitles or a window with changing text for a minute, and make two normal captures meanwhile: both keep working.
- [ ] Settings, History, Glossary at your scaling, in a light and a dark theme, in Vietnamese: nothing is cut. History with two captures: the rows stand close together at the top.
- [ ] Settings > run the first-run guide again, choose another theme there, finish, then *Save* in Settings: the new theme stays.
- [ ] Leave the application running for an hour with a few captures: they stay fast, and Exit removes all `tesseract.exe`.

## Before the v4.2.0 tag (about 30 minutes, real desktop)
Everything new in this version ran only in automated tests and on a virtual Linux desktop. Use a build with a file `portable.flag` next to the exe, so that your own data is not touched.
Record date, Windows build and result for every line. The first five decide about the release; the sections further down have the details.

- [ ] The exe starts (note any SmartScreen / Smart App Control message). `F8` and an immediate drag translate a few lines. Disconnect the network, capture a new line, connect it again, press *Retry*: it is translated.
- [ ] **Privacy, watch:** watch an area of Notepad, move another window over it, then open the password manager: *Paused* both times. Repeat once at 125 or 150 % scaling.
- [ ] **Privacy, guide:** only Google enabled, profile `notepad.exe` = `offline`. Guide with `Click Zebra` over Notepad: the card says that the profile allows none of the enabled engines. Repeat while a watch card lies inside the area.
- [ ] **Watch and guide together:** watch an area with menu labels, start the guide on the same area with a label that is there twice. The numbers of the frames never appear in the watch card.
- [ ] Quit from the tray while watch and guide run: tray icon and process are gone within 3 seconds, no crash message at the next start.
- [ ] Press `F8` while the guide and the watch are visible: their frames, cards and corner marks are not in the frozen picture (needs Windows 10 2004 or later).
- [ ] Pin the popup over a program that the guide reads, press *Look again*: the frame never points at text of the popup, and the popup does not flicker.
- [ ] Popup pinned: `F8`, choose another language in the bar, drag: the popup changes to that language. Repeat with an application whose profile sets a language.
- [ ] Guide running: `F8` > *Guide*, paste other steps, *Choose*, then `Esc`: the old guide still works with its own steps.
- [ ] Guide asks for its area: press `F8`: the bar appears, and a drag translates.
- [ ] Bar > *Selected text* with a word selected in Notepad and in Chrome: that word is translated.
- [ ] Result window at your usual scaling and at 150 %, Vietnamese and English: nothing is clipped, the `⋯` menu holds Export, History and Glossary.
- [ ] Only if you have a key: *Google Cloud* > *Test connection*, one capture; then a minute of watch mode: the console shows no requests from watch mode.
- [ ] Tray > What's new shows the 4.2.0 notes.

## Before the v4.1.0 tag (about 15 minutes, real desktop)
Use a build with a file `portable.flag` next to the exe, so that your own data is not touched. Record date, Windows build and result for every line.

- [ ] The exe starts (note any SmartScreen / Smart App Control message), the tray icon appears, `F8` captures and translates a line.
- [ ] **Privacy:** only Google enabled, profile `notepad.exe` = `offline`. Capture Notepad: lines that are not in the glossary show "This app's profile allows none of the enabled engines".
- [ ] **Privacy, reused popup:** pin the popup of another application, then capture Notepad: same message, no translation.
- [ ] **Privacy, hover:** hover translate on, another window in front, hold Alt over the visible Notepad window: no translation card. Repeat on a second monitor with another scale, if you have one.
- [ ] Hover over an application without a profile: the card appears and matches the line under the cursor.
- [ ] Target Japanese: capture "3 files changed", then "8 files changed": the second card says *Memory* and shows 8.
- [ ] Tray > What's new shows the 4.1.0 notes. Settings > check for updates gives no error.
- [ ] Disconnect the network, make a few captures, quit from the tray at once: the tray icon and the process (Task Manager) are gone within 3 seconds, and no crash message appears at the next start.
- [ ] Put the laptop to sleep for some minutes, wake it, capture: the translation works without a restart, also right after the network is back.
- [ ] Make 50 captures in a row: the memory of the process (Task Manager) does not keep growing.
- [ ] Quit from the tray and start again: settings are kept and no crash message appears.

## Display fixes after v4.3.2 (never run on a real desktop)
- [ ] Watch card on a narrow area: resting the mouse on each icon shows its tooltip, and the watched program keeps the focus. The same for the card of the on-screen guide.
- [ ] Two monitors with different scales: the icons of the result window are sharp on both.
- [ ] Result window: the mouse pointer changes at every edge and corner, and dragging there resizes it. Both lists of the language box show whole names.
- [ ] Study: a new card shows *again today* and three times *1 day* with the line that explains it; *Speak* is audible and is hidden until the answer when the term is the answer.
- [ ] First-run guide, step 2, at 100 and 150 %, Vietnamese and English: the bar and the four lines fit.

## Setup
- [ ] `pip install -r requirements-dev.txt` finishes without errors
- [ ] `pytest -v` -> every test `PASSED` (GUI-free, runs anywhere)
- [ ] `python scripts/benchmark.py` prints the CER / WER / latency tables

## Application
- [ ] `python main.py` -> tray icon appears; tooltip shows the hotkey
- [ ] Press the hotkey, drag over a **Dark Mode** UI (VS Code, Discord) -> text is recognised and the
      footer shows `VS Code (IDE)` (or `General` for unknown apps)
- [ ] Snip a 3-4 line paragraph -> lines are merged into one card before translation
- [ ] Snip a menu with shortcuts (Chrome 3-dot menu) -> one card per item, shortcut kept (`... (Ctrl+T)`)
- [ ] Click the save icon on a Google row -> entry appears in `glossary.json`; scanning it again shows `Glossary`
- [ ] Change the target language to Japanese/Korean, quit from the tray, restart -> language is remembered
- [ ] Type slowly in the language box (`J`, `Ja`, `Jap`) -> **nothing** is translated until you pick/confirm a language
- [ ] Open History, go back -> no duplicate history entry and no re-translation
- [ ] Disconnect the network, scan a word that is not in the glossary -> UI stays responsive, card shows `Offline / Error`
- [ ] Glossary hits still work offline

## Themes, pin and context lock (v2.0 / Batch 1)
- [ ] Settings -> **Appearance** offers *Academic Light* and *Studio Dark*; the dialog previews the choice live
- [ ] After OK, the next capture uses the chosen theme (container, cards, badges, buttons all follow it; no dark
      leftovers in Academic Light, no white patches in Studio Dark); delete the `theme` key from `config.json` -> app starts in Academic Light
- [ ] Row layout: translation on top, original under it, source of the answer at the right; the buttons appear on the row under the mouse only
- [ ] Chinese source text -> Pinyin sub-line appears **under the source**; Chinese translation -> Pinyin appears under the translation
- [ ] The pin icon pins the overlay: it turns navy/blue, `Esc` no longer closes it, a new capture (F8) updates the **same window in place**
      (same position and size, language and domain lock kept); unpin -> `Esc` closes again
- [ ] Footer: it reads `Chrome (Browser)`; click it and choose **Academic** -> it becomes
      `Chrome (Academic)` and the rows refresh immediately; **Auto** goes back to the detected domain
- [ ] Choose a domain **while OCR is still running** -> the final cards use the chosen domain (no stale result)
- [ ] Save while locked to Academic stores `"context": "academic"` in `database.json`
- [ ] History view hides the footer; returning shows it again

## Multi-monitor / High-DPI
- [ ] Second monitor: snip text there -> result window opens on that monitor
- [ ] Display scale 100 % / 125 % / 150 %: recognised text is as sharp as at 100 %
- [ ] Mixed scales (e.g. 100 % laptop + 150 % external): selection lands on the right pixels

## Robustness
- [ ] Rename/uninstall Tesseract temporarily -> tray balloon + overlay explain how to fix it (no crash)
- [ ] Set a hotkey already used by another tool -> app still starts; change it in Settings
- [ ] Start a second instance -> the old one is replaced (only one tray icon)
- [ ] `git status` is clean of `config.json`, `history.json`, `capture.png`, `app.log` before `git push`

## v2.2 audit follow-ups (Windows only: these cannot run in CI)
- [ ] **Re-translate**: capture a region, **pin** the result window and drag it *over* the captured area, press
      `Ctrl+Shift+F8` -> the window hides for a moment and the new result is the *source* text, never a translation of the translation
- [ ] **Hotkeys on the GUI thread**: press `Ctrl+Shift+F8` and `Ctrl+Shift+F9` ten times quickly -> no crash, no
      "QObject: Cannot create children for a parent that is in a different thread" in `app.log`
- [ ] `Ctrl+Shift+V` in Chrome / Slack (paste as plain text) no longer starts a translation
- [ ] **Packaged `.exe`**: build with `python scripts/build_exe.py`, copy the `.exe` to a *clean* Windows user/VM and
      start it from `C:\Program Files\...` -> tray icon appears; `config.json`, `database.json` and `app.log` are created in
      `%APPDATA%\ContextualUITranslator`; no crash when the exe folder is read-only
- [ ] Standalone Tesseract (`vendor/tesseract/` with DLLs + `tessdata`): `--check` is not available in the windowed exe, so
      capture a screen and confirm text is recognised on a machine **without** Tesseract installed
- [ ] `dist/SHA256SUMS.txt` matches `certutil -hashfile dist\ContextualUITranslator.exe SHA256`
- [ ] **Privacy settings**: Settings -> Privacy has *Keep a local history* (off -> new captures are not added to `history.json`)
      and *Share anonymous usage statistics* (unticked by default)
- [ ] With a Supabase project configured, first start shows the one-time consent question; *No thanks* -> `config.json`
      has `"telemetry_enabled": false, "telemetry_prompted": true` and nothing reaches the network (check with the Supabase
      table editor or a proxy)
- [ ] Unplug the network with telemetry enabled, then choose *Exit* in the tray -> the app is gone within ~2 seconds
- [ ] Export the glossary while the target language is Japanese -> the CSV/Markdown contains Japanese, not Vietnamese
- [ ] Capture a screen containing the text `=1+1` and `@SUM(A1)`, save both with the save icon, export CSV, open it in Excel ->
      the cells show the text, no formula is evaluated
- [ ] `git status` shows no `config.json`, `history.json`, `session.lock`, `dist/` or `build/`

## v2.3 Pinyin and read-aloud (Windows only)
- [ ] `pip install -r requirements.txt` (includes `pypinyin`). Capture the English word *Open* with target **Chinese (Simplified)** ->
      the translation row shows Chinese with a Pinyin line underneath (tone marks, e.g. `dǎ kāi`)
- [ ] Capture Chinese text with target **English** / **Vietnamese** -> the Pinyin line sits under the *source* row
- [ ] A glossary entry with a hand-written `pinyin` keeps that exact text; click the save icon on a Google result, open
      `database.json` in the data folder -> the new entry has the generated `pinyin`; the repository's bundled `database.json` is unchanged
- [ ] Uninstall `pypinyin` (or run where it is missing) -> translations still work, no Pinyin line, no error in `app.log`
- [ ] Click `🔊` on the **source** row (English, then Chinese, then Vietnamese text) -> it is read with a matching voice, or the default
      voice if none is installed; click `🔊` on the **translation** row -> read in the target language
- [ ] Click `🔊` twice quickly, or on two different cards -> only one voice at a time, the first stops immediately
- [ ] Close the result window (or press `Esc`) while speech is playing -> it stops; exit from the tray while speaking -> the app exits within
      about a second and **no `powershell.exe`** remains in Task Manager
- [ ] No console window flashes when speech starts; the UI stays responsive while a long text is read
- [ ] Error-only cards have a disabled translation `🔊`
- [ ] Speak text such as `"; calc.exe; "`, `$(whoami)` and `` `whoami` `` (put it in a text file and capture it) -> it is read out literally, nothing is executed
- [ ] The `🔊` buttons are readable in **academic_light** and **studio_dark** (Windows renders the emoji in colour: confirm it is visible on both backgrounds)
- [ ] On a machine without PowerShell / non-Windows: no `🔊` buttons are shown and nothing crashes

## v2.4 Database / Glossary (Windows only)
- [ ] Fresh data folder: start the app -> `glossary.json` does **not** exist yet; `python main.py --check` prints both a Database and a Glossary count
- [ ] Tray -> *Glossary Manager…* on a fresh install -> empty table; tray -> *Database Manager…* -> the 31 bundled entries; *Open database.json* still opens the file
- [ ] **Double-click / Edit** a row of the Database Manager whose context is *Global* (e.g. `Downloads`) -> the editor opens, no traceback in `app.log`
- [ ] Capture English text, click the save icon -> the row shows a green check with the tooltip *Saved*; `glossary.json` appears with a `GL_0001` entry; `database.json` is unchanged (compare its modified time)
- [ ] Click the save icon again on the same card text in a later scan -> the green check is there at once, no duplicate row in the Glossary Manager
- [ ] Capture a menu item with a shortcut and ellipsis (`Open…  Ctrl+O`) and Save it -> the stored entry has neither `…` nor `(Ctrl+O)`
- [ ] Domain-lock *IDE*, save `Branch`; lock *Office*, save `Branch` -> two entries with different contexts
- [ ] Scan the saved word again -> badge `Glossary`; a word only in the bundled data -> `Local DB` (the tooltip adds `100%`)
- [ ] Glossary Manager -> *Import from Database…* -> pick a few entries -> they appear; `database.json` is unchanged
- [ ] Edit a Glossary row, clear the Pinyin box, OK -> reopen: Pinyin stays empty
- [ ] Make `glossary.json` read-only or lock it with another program, press the save icon -> the card says `Not saved`, nothing is lost; after a few saves `glossary.json.bak1..3` exist
- [ ] Put garbage into `glossary.json`, restart, press the save icon -> the old file is kept as `glossary.json.corrupt`
- [ ] **Not covered by automation:** z-order / focus of the result window and the Win32 foreground detection (unchanged in this release)

## Capture bar, result window and watch card (v4.2.0 - never run on a real desktop)
- [ ] `F8`, then drag at once: the translation appears as before; the bar disappears while dragging and is not in the captured picture.
- [ ] `F8` with the mouse on the second monitor (also with another scale, also left of the main one): the bar is at the top centre of THAT monitor, the hint at its bottom.
- [ ] `Tab`, `Shift+Tab` and the arrow keys change the mode and the hint; `Enter` starts *Guide* and *Selected text*; `Esc` and right click leave from every mode.
- [ ] *Watch*: drag over subtitles -> the watch card appears. *Lens*: drag over a menu -> the translation covers the original text.
- [ ] *Selected text*: select a word in Notepad, `F8`, click the mode -> that word is translated (the focus must return to Notepad by itself). Repeat in Chrome, Word and VS Code.
- [ ] Change the language in the bar -> the next translation uses it, and the popup shows it.
- [ ] Result window at 100, 125, 150 and 200 %: no clipped text or icon, in Vietnamese and English, in all themes. Move the mouse over the rows: nothing moves.
- [ ] `Tab` through the result window: the row with the focus shows its buttons, `Enter` / `Space` presses them.
- [ ] The language list opens with its arrow; typing "tiếng nh" and "jap" both find Japanese when the UI is Vietnamese.
- [ ] Guide card: round corners, dots follow *Back* and *Next*, the keyboard focus stays in the program while its buttons are clicked.
- [ ] Watch card: round corners without a black or white edge; four corner marks around the area, never read as text; *Change area*, then `Esc`: the old watch goes on.

## v2.4 Popup, windows and Re-scan (Windows 10 and 11, one and two monitors)
- [ ] **Footer:** the application name, `Re-scan` and `Save` are on ONE row, Save at the right edge; narrow the popup to its minimum (360 px): nothing clipped, in both themes
- [ ] **Save** twice on the same scan -> `Saved N`, then `Already saved`; Glossary Manager shows no duplicates; Save on a *Local DB* card works; a Latin word the app cannot place shows a `?` pair chip in the manager
- [ ] **⋯ > Export** -> each of the four items; the file holds exactly the cards that were shown (no failed cards), name `scan_YYYYMMDD_HHMM.*`; the inline line says where it went; Export is disabled when only error cards are shown
- [ ] Tray: left click opens the Glossary Manager (a second click raises the same window), double click starts a capture; the menu has three submenus (*More Ways to Translate*, *Packs and Data*, *Help*) and every entry works
- [ ] *Export Glossary...* offers *All pairs* and only the pairs that exist; the all-pairs CSV imports back through Glossary Manager -> Import
- [ ] **Unpinned** popup over Notepad: click Notepad -> the popup goes BEHIND Notepad and is not closed; click the taskbar entry / press F8 -> it returns to the front
- [ ] **Pinned** popup: click Notepad -> it stays above; unpin while Notepad is active -> it goes behind at once
- [ ] Opening the Glossary window, a file dialog, the Export menu or the language drop-down from an unpinned popup never sends the popup behind
- [ ] F8 with Chrome in the foreground brings an unpinned popup to the front (hypothesis: foreground rights after a low-level hook)
- [ ] Settings -> *When the popup is not pinned: stay on top* keeps an unpinned popup on top
- [ ] Move (title area, empty background; Aero Snap works) and resize from all 4 edges and 4 corners, pinned and unpinned, cursors correct on a translucent window at 100 / 125 / 150 % DPI and on the second monitor; size and position survive a restart
- [ ] Glossary and Database windows: same pin rules; double-click the **title bar** maximises / restores; Win+Z snap layouts; F11 full screen, Esc leaves it; resize a column, drag a header to reorder, double-click a divider to auto-fit, restart: layout kept
- [ ] **Re-scan on Notepad:** works in place (pinned and unpinned): same position, size, language, lock; status line says `Re-scanned - N lines`
- [ ] **Re-scan on a Chrome 3-dot menu:** the menu closes when the popup takes focus; Smart says `The area changed (menu closed?) - re-scanned the original snapshot` and shows the menu text; *Re-scan live screen* then shows the page behind it (expected)
- [ ] Re-scan never captures the popup or its shadow (check at 125 / 150 % DPI and on a second monitor); with Windows 10 2004+ the popup does not flicker
- [ ] Re-scan in a clipboard session re-translates the text; in History it is disabled with a tooltip
- [ ] **Rate limit:** scan a page with ~20 lines, press Re-scan five times quickly: no `5 requests per second` error in `app.log`; if one appears the card says `Rate limited - retrying in N s`, retries once by itself, and `Retry` re-sends only the failed lines
- [ ] Changing the domain lock three times does not add three identical rows to History
- [ ] Cause an exception (e.g. break a file under the data folder) -> ONE tray message `Something went wrong - details in app.log` per session

## v3.0 (Windows 10 and 11) - everything below is UNVERIFIED until you tick it

v3.0 was written in a sandbox without a Windows desktop and without PyQt5. Run `python -m pytest tests/ui -q` first
(offscreen Qt tests), then walk this list. Report anything that fails; do not tick what you did not see.

### Core flow still works (run before anything else)
- [ ] F8 -> drag -> OCR -> translate -> popup (Notepad, Chrome, an IDE). Save, Export, Glossary, Database, pin / move / resize, Re-scan on Notepad and on a Chrome menu (v2.4 lists above).
- [ ] `python main.py --check` prints no key, no device id, no user name.

### Look and feel
- [ ] Themes: Academic Light, Studio Dark, Midnight Glass, Sepia Paper, System. Switch Windows light / dark while the app runs with *System* selected: the popup / tray icon follow within a few seconds.
- [ ] *Use Windows accent colour* changes the buttons; text on them stays readable.
- [ ] Visual effects *Full*: cards slide in with a stagger, Save pops, skeletons shimmer while loading and stop (CPU ~0 %) when results arrive. *Reduced* / *Off*: nothing animates. Turn Windows "Animation effects" off: the app behaves as *Off*.
- [ ] 100 / 125 / 150 / 200 % scaling and two monitors with different scales: icons are sharp, nothing is clipped at the minimum popup width.
- [ ] Windows 11: dark title bar follows the theme in the manager / Settings / Study windows. Windows 10: nothing breaks (no backdrop).
- [ ] Compact mode (`Ctrl+M`): one line per result. Opacity slider changes an unpinned popup only. Auto-hide closes an unpinned popup that is not under the mouse.
- [ ] Optional: *Show card buttons only on hover / focus*: buttons appear on hover and when tabbing to them.

### Keyboard, palette, hotkeys
- [ ] Tab order is sane; focus ring visible in every theme; `Ctrl+K` opens the palette (type, arrows, Enter, Esc); in the manager, typing a word jumps to that entry.
- [ ] Settings -> Hotkeys: click a field, press a combination; a duplicate shows the conflict instantly; a bare letter is refused.
- [ ] Default (*Automatic*) hotkeys work **without administrator rights**. Another program already using `Ctrl+Shift+L` -> a clear message, no double firing. Switch the method to *Keyboard hook* and back.
- [ ] Hotkeys work when the foreground window is Chrome / an elevated window (native hotkeys are expected to; report if not).

### Selection, Lens, hover
- [ ] Click / Ctrl-click / Shift-click cards: *Save selected*, Export and Copy use only those; `Esc` clears the selection first.
- [ ] Lens (`Ctrl+Shift+L` or the palette): the translated text sits over the original within a pixel or two at 100 / 125 / 150 %, on a light and a dark page; clicks pass through; `Esc` dismisses. **Re-scan while the Lens is open never reads the Lens.** (Needs *Keep the last capture in memory* for accurate colours.)
- [ ] Hover translate (off by default): enable, hold Alt, rest the cursor on a word: a small card appears; CPU stays low (Task Manager) while idle and while holding Alt.

### Film subtitles in watch mode (new, never run on a real desktop or a real film)
- [ ] Play a film with English subtitles in a window, `Ctrl+Shift+F11`, select only the strip of the subtitles, press *Film subtitles* on the card: each subtitle is translated once, about a second after it appears.
- [ ] Count 20 subtitles in a row: how many are read rightly? Note the film, the player, the size of the picture and the scaling. This is a check, not a measurement.
- [ ] Full screen in Chrome and in VLC: the card stays visible and is not in the picture. A protected film (Netflix and others) is black for every screen capture: nothing is read.
- [ ] *Film subtitles* off again: a text window is followed as before. Restart: the choice is remembered.
- [ ] *Settings > Hotkeys > Let watch mode use engines with your key* off: no request reaches your provider. On: it does.

### Watch mode (new, never run on a real desktop)
- [ ] `Ctrl+Shift+F11`, select the subtitle area of a video or a game dialogue: the card appears next to the area, not over it. Each new line is translated once; the keyboard focus stays in the watched application.
- [ ] A still page: Task Manager shows almost no CPU use after the first translation.
- [ ] **Privacy:** move another window over the area: *Paused*. Move it away: watching goes on. Repeat with a small window over one corner only.
- [ ] **Privacy:** open the password manager anywhere on the screen: *Paused*, also when it does not touch the area.
- [ ] Repeat the first two privacy lines at 125 / 150 % scaling and on a second monitor with another scale (the window lookup needs physical pixels there).
- [ ] Pull the network cable: an error in the card, no crash; plug it in: the text is translated within about 30 s.
- [ ] Lock and unlock Windows, accept a permission prompt, change the resolution while watching: the card says *Paused* and goes on afterwards.
- [ ] Change the target language in the popup while watching: the same text is translated again.
- [ ] *Stop*, the hotkey and the tray item each end the watch. Select the whole screen: a message says there is no room.

### On-screen guide (new, never run on a real desktop)
- [ ] Tray > *Guide Me on the Screen*. Paste `Click File > Save As` and `Click Edit`, choose the language in which Notepad or another program is shown, select its window: *File* is framed.
- [ ] Open the menu, then press *Look again* or *Next*. **Does the menu stay open when the card is clicked?** Many menus close; write down which programs do that.
- [ ] Untick the OCR pack of the program's language in Settings: a label that is not found names the missing pack.
- [ ] A label that is not on the screen: the card says so and nothing is framed. The same label twice: numbered frames.
- [ ] Tick *mark up to 3 similar places* and look for a label that is not on the screen but resembles one: dashed, numbered frames; the card says that none may be right. Is it helpful or confusing?
- [ ] The frame sits on the control at 100 / 125 / 150 % and on a second monitor; clicks go through it; the card does not cover it and never takes the keyboard focus.
- [ ] **Privacy:** put the password manager over the area and press *Look again*: nothing is read.
- [ ] Disconnect the network: a label that is not in the glossary shows an error, no crash. *Stop* and the tray item end the guide.

### Engines (each needs its own account / pack; test what you use)
- [ ] Default: only Google on; badge says Google. Enable MyMemory below it, unplug the network: error cards show a specific message and Retry works.
- [ ] Settings -> Translation engines: drag to reorder; *Test connection* for DeepL / Azure / LibreTranslate / AI shows OK or a clear failure; the key box is empty after reopening ("stored in Credential Manager" placeholder); `cmdkey /list` shows the entry; **grep `%APPDATA%\ContextualUITranslator` for the key: nothing.**
- [ ] *Google Cloud (API key)*: *Test connection* with a real key gives a French word; with a wrong key it names the key as the problem; with the engine first in the list a capture shows its name on the badge.
- [ ] AI engine: with Anthropic or a local OpenAI-compatible server, "Branch" in an IDE gives the IDE term; a stored glossary term is respected; the cost counter grows.
- [ ] Offline: *Settings > Translation engines > Offline > Download* shows the progress, *Stop* works, and the engine is ticked at the end. After *Save*, with the network off, an unresolved line still translates.
- [ ] Offline in the built `.exe`: the same steps work, so the DLLs of `ctranslate2` are inside. *Delete* works right after a translation (no locked file).
- [ ] OCR engine *Windows*: Windows OCR installed languages only; *ONNX* (needs rapidocr-onnxruntime): Chinese menu reads better than Tesseract? Report numbers with `scripts/benchmark_backends.py`.

### Study, tools, sync
- [ ] Tray -> Study...: Space reveals, 1-4 grade, a failed card returns, summary at the end, statistics tab, quiz with keys 1-4; entries show `due` after studying; the Glossary window's "Added / updated" does not change.
- [ ] Manager: duplicates (Branch IDE vs Office are **not** duplicates), bulk edit then Undo, find & replace preview, import a CSV / XLSX / Anki .txt / TMX with the preview, star / today chips, detail panel, empty state.
- [ ] Sync: point *Sync folder* at a OneDrive folder, edit the glossary on two computers, check the merge and the `glossary.conflicts-*.json` file; a corrupt remote file is not overwritten.
- [ ] Sync with the folder on a USB drive or network share: unplug it, wait a minute. One message, **no entry disappears from the Glossary**, the application does not freeze. Edit an entry, plug the drive in: the edit arrives within a minute.
- [ ] Backups: a zip appears in `<data>/backups`; *Open backup folder* works.
- [ ] Settings -> Advanced: autostart creates / removes the Run value; update check (opt-in) reports; Copy diagnostics has no user name; *Run the welcome guide again* works. A new profile shows the guide once.
- [ ] Portable: `portable.flag` next to the exe -> data in `data/`.

### Installer
- [ ] `python scripts/build_exe.py` then `python scripts/build_installer.py`; install per-user, start menu entry, optional autostart, uninstall removes the Run value; the exe starts on a clean profile; checksums match `SHA256SUMS.txt`.


## v3.0.1 - after the offscreen test fixes
- [ ] **Golden images**: delete `tests/ui/golden/*.png`, run `python -m pytest tests/ui/test_golden.py` once (it generates the
      references and reports "skipped"), run it again (must be all green). Repeat only when the UI changes on purpose.
- [ ] **Ctrl+S in the popup** (real key press, the popup active): saves the shown results ("Saved N" in the status line).
- [ ] Clipboard session (`Ctrl+Shift+V` or the tray "Clipboard text"): **Re-scan** is enabled and re-translates the text;
      changing the domain lock or the language box re-translates it too.
- [ ] Glossary Manager: click a row -> the detail panel on the right shows that entry; the list opens with `GL_0001` / `UI_001` on top.


## v3.1 (everything here is UNVERIFIED on a real Windows desktop)
**Site context (A1)**
- [ ] Chrome on arxiv.org -> the pill says *Chrome - arXiv (Academic)*; GitHub -> *(IDE)*; a PDF tab titled `2401.01234v2` -> Academic.
- [ ] Settings > Context: add a host rule for a site you use, type its host in *Test* -> the rule is named. Reorder rules: the first match wins.
- [ ] Tick *Read the browser address bar* (experimental) in Chrome, Edge and Firefox: the pill still appears in < 0.2 s after F8; with a page whose title says nothing, the host rule still applies. If it never works, leave it off (title rules remain).
**Translation memory (A2)**
- [ ] Translate a screen with "3 files changed", then one with "12 files changed" (same domain): the second card says *Memory* and no request is sent (watch app.log at DEBUG or disconnect the network).
- [ ] Target Japanese or Chinese: capture "3 files changed", then "8 files changed": the second card says *Memory* and shows 8. Capture "1 selected", then "5 selected" in French: the second one is not a Memory answer with a singular noun.
- [ ] Settings > Privacy: the counter grows; *Clear translation memory* empties it; with *Never* nothing appears in `%APPDATA%\ContextualUITranslator\tm.sqlite`.
**Selected text (A3)**
- [ ] Select text in Notepad, Chrome, VS Code and press `Ctrl+Shift+F10`: a popup opens next to the cursor. Chrome must NOT open DevTools (that would mean Ctrl+Shift+C was sent).
- [ ] The clipboard content you had before is back afterwards (copy something, run the hotkey, paste).
- [ ] An elevated window (Task Manager "Run as administrator" shell): the hotkey explains why it refuses. A password field: refused. With *UI Automation only* ticked, nothing is copied.
- [ ] Popup placement at the screen edges and on a second monitor with a different scale.
**Corrections (A4)**
- [ ] Card menu *Edit translation*: Enter accepts, Esc cancels and does NOT close the popup. Do the same correction of a Database term on two scans -> the "corrected this twice" bar appears.
- [ ] *Edit recognised text* re-translates only that line; the next scan shows *auto-corrected* with *Undo*.
**Packs (A5)**
- [ ] Tray > Domain Packs: import `starter_packs/starter-git-vscode.cutpack.json`, enable it, scan "Stage Changes" in VS Code -> badge *Pack*. Edit the JSON file by one letter and import again -> refused (checksum).
**Guard rails (A6)**
- [ ] Open a password manager and capture something: the pill shows the sensitive notice, nothing is added to History, and an online engine is not used.
- [ ] Settings > Context > profiles: add `notepad.exe` with a different target language; a capture over Notepad uses it.
- [ ] Enable Google and the offline engine, restrict `notepad.exe` to `offline`. Capture another application, pin the popup, capture Notepad: the badge names the offline engine (or an error), never Google.
- [ ] With only Google enabled, restrict `notepad.exe` to `offline`: a capture over Notepad shows "This app's profile allows none of the enabled engines" for lines that are not in the glossary.
- [ ] Hover translate on: with another window in front, hold Alt over a visible Notepad window (restricted as above): no translation card. Over a password manager in the background: no online translation. Repeat on a second monitor with a different scale.
- [ ] Tray > What's new shows the notes of the installed version, also in the packaged `.exe`.

## v4.0 (written without a Windows desktop - every box is unverified)
**Ctrl+C / shutdown (P0.4)**
- [ ] Run `python main.py` from a console, press Ctrl+C: the app exits within ~1 s; `app.log` has no CRITICAL "KeyboardInterrupt".
- [ ] Press the capture hotkey rapidly 20 times while holding Ctrl+C: no traceback in the console.
**Endpoints (P0.3)**
- [ ] Settings > Engines > AI: type `http://example.com/v1`: a warning is shown and "Test connection" refuses; `https://...` and `http://localhost:11434/v1` are accepted.
- [ ] LibreTranslate with `http://192.168.x.x:5000`: refused until "allow_lan_http" is set (edit `engine_settings` in `config.json`; no UI toggle yet).
**Default-engine hint (P0.6)**
- [ ] On a fresh profile finish or skip the first-run guide: one tray balloon explains that Google is unofficial; it does not appear again.
**Backup restore (P0.5)**
- [ ] Restore a normal backup from Settings > Backups: works. (A crafted bomb archive is covered by `tests/test_restore_limits.py`.)
**Evidence harness**
- [ ] `python -m experiments.run_all --seed 1234 --quick` finishes; `results/status.json` lists the experiments that were NOT RUN with reasons.
- [ ] `python scripts/uict_tools.py validate` prints 0 problems.

## Redrawn windows (written without a Windows desktop - every box is unverified)
- [ ] Settings, History, Glossary and the first-run guide at 100 %, 150 % and 200 % scaling, in a light and a dark theme: no cut text, the title bar matches the theme, ticks are visible in the check boxes.
- [ ] Settings: type `phim tat` in the search box; only matching rows stay. Choose another theme picture, then *Cancel*: the old theme is back.
- [ ] Settings > Engines: enter a wrong key, *Test connection*, then *Cancel*: the key that was stored before still works.
- [ ] Tray > History with a result on the screen: the result stays. Delete a capture with `Del`, bring it back with `Ctrl+Z`; make a new capture while the window is open and it appears.
- [ ] Glossary: right-click the header and show the ID column; restart the application: the column is still there.
- [ ] Settings > Advanced > run the guide again, on a computer without Tesseract: open the page, install, *Look again*: it is found, and a capture works without a restart.
- [ ] Packaged `.exe`: the ticks of the check boxes are visible (`ui/pictures` is included).

## Faster captures (written without a Windows desktop - every box is unverified)
- [ ] Measure with the three commands at the end of `docs/PERFORMANCE.md`; every row says "Same output: yes".
- [ ] `F8`, wait a second, select a menu: the translation is right, no console window flashes, and `app.log` has no line "started early did not work".
- [ ] `F8`, then `Esc`: `tesseract.exe` is gone from the Task Manager after a minute at most. `F8`, then Exit in the tray: it is gone at once.
- [ ] Watch mode on a video while you make several captures: both keep working.
- [ ] Translate two captures with Google within a minute; then put the computer to sleep, wake it and translate again.
- [ ] Start the application, wait 10 s, capture a menu and then a single button: both appear in about a second or less. The Task Manager shows two waiting `tesseract.exe`; both are gone after Exit.
- [ ] Settings > OCR > *Keep Tesseract ready* off: no `tesseract.exe` waits any more, captures still work.
