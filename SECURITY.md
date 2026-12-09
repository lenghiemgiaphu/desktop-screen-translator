# Security policy

This application captures the screen, so privacy and security reports are taken seriously.

**Reporting a vulnerability.** Please do not open a public issue for anything that exposes user content or
credentials. Use GitHub's *Report a vulnerability* (Security tab) or contact the maintainer privately, with
steps to reproduce. You can expect an acknowledgement within a week.

**Scope that matters most:** anything that makes the app transmit screen content, recognised text, paths or
window titles; anything that lets the Supabase anon key read or modify data; code execution through crafted
glossary / import / export files.

**What the project promises** is documented in [`docs/PRIVACY_AND_TELEMETRY.md`](docs/PRIVACY_AND_TELEMETRY.md)
and enforced by the tests in `tests/`. Never commit a `service_role` key, `config.json`, `history.json` or logs.

**v4.0 additions.** The threat model is in [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md). Supported versions: only the latest release.
Release binaries are unsigned and ship with SHA-256 checksums; antivirus false positives are possible for unsigned PyInstaller builds
(the keyboard-hook fallback makes this more likely). Plain-http endpoints are refused except for localhost (decision #31).

