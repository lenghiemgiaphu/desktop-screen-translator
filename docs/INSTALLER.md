# Installer

1. `pip install -r requirements-dev.txt` (PyInstaller) and, for extras you want in the exe, `pip install -r requirements-extras.txt`
   then remove those packages from `excludes` in `build.spec` (measure the growth with `scripts/dependency_sizes.py` and by comparing `dist/`).
2. `python scripts/build_exe.py` -> `dist/ContextualUITranslator.exe` + `dist/SHA256SUMS.txt`.
3. Install Inno Setup 6, then `python scripts/build_installer.py` -> `dist/ContextualUITranslator-Setup-<version>.exe` (appended to `SHA256SUMS.txt`).

The installer is **per-user** (no administrator rights, `%LOCALAPPDATA%\Programs`), adds a Start-menu entry, optional desktop shortcut and optional
*Start with Windows* (the same `HKCU\...\Run` value the app's own setting uses, removed on uninstall). Tesseract is not bundled; the installer offers to open
its download page when `tesseract.exe` is not found. User data stays in `%APPDATA%\ContextualUITranslator` and is **not** removed by uninstalling.

**Code signing.** The installer and exe are unsigned by default, which triggers SmartScreen. To sign: obtain a code-signing certificate, define a `signtool`
entry in Inno Setup's *Tools -> Configure Sign Tools*, add `SignTool=signtool` to `[Setup]`, and sign `ContextualUITranslator.exe` before building the installer
(`signtool sign /fd SHA256 /tr <timestamp-url> /td SHA256 ...`). Publish `SHA256SUMS.txt` with the release.

**Not verified:** the build and install steps were not run (no Windows, no Inno Setup in the authoring sandbox). `docs/MANUAL_QA.md` ("Installer") lists the checks.
