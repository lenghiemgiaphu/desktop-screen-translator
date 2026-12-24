# Reproducibility: environment, lock file, third-party notices

**Status: `requirements.lock` and `requirements-dev.lock` exist, generated with hashes on Windows (Python 3.14).** They were made by the
owner on a machine with network access, after 4.0.1 was prepared in a sandbox that had none. Regenerate them with the steps below.

## Why this matters here
The owner's 4.0.0 test run used the **global** Python 3.14.6 with about 250 installed packages (streamlit, torch, langchain, ...,
and both PyQt5 and PySide6). Results from such an interpreter cannot be reproduced by anyone else, and the notices generated from
it would list packages the application does not use. Use a clean virtual environment for tests, the lock file and the release.

## 1. Clean environment (Windows PowerShell, from the repository root)
```powershell
py -3.12 -m venv .venv            # or the Python you will ship with; write its exact version in the lock header
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip pip-tools
```

## 2. Generate the lock files with hashes
```powershell
pip-compile --generate-hashes --resolver=backtracking --strip-extras --output-file requirements.lock requirements.txt
pip-compile --generate-hashes --resolver=backtracking --strip-extras --output-file requirements-dev.lock requirements-dev.txt
python -m pip install --require-hashes -r requirements.lock
python -m pip install --require-hashes -r requirements-dev.lock
python -m pip freeze > docs/pip_freeze_release.txt         # the exact environment of the release, committed with the lock
```
Notes: a lock made on Windows pins Windows-only wheels (`keyboard`, `pywin32` if pulled in); CI on Linux must keep using
`requirements.txt`. Regenerate the lock whenever `requirements*.txt` changes. `pip-compile` is a third-party tool: its
output has not been checked by this project, review the diff before committing.
`tests/test_lockfile.py` validates a lock file when one exists (every requirement pinned with `==` and at least one sha256 hash).

## 3. Third-party notices
`scripts/make_notices.py` reads the metadata of the packages INSTALLED in the running interpreter, so run it inside the clean
environment of step 2 after installing `requirements.txt` and `requirements-extras.txt`:
```powershell
python -m pip install -r requirements.txt -r requirements-extras.txt
python scripts/make_notices.py        # rewrites THIRD_PARTY_NOTICES.md
```
A package that is listed but not installed is written as "NOT INSTALLED - run in the release environment": the notice file is
complete only when generated where the build happens. Commit the result with the lock file.

## 4. Record what was verified
After a clean install run, and paste the output into `CHANGELOG.md` ("Verification on Windows"):
```powershell
python --version
python -m pytest -q -rf --tb=short
python -m ruff check .
python -m mypy core config.py
python -m coverage run -m pytest -q ; python -m coverage report      # needs: pip install coverage
```
