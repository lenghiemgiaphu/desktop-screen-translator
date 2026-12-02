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
