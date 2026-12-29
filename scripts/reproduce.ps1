# Windows version of scripts/reproduce.sh (unverified).
$ErrorActionPreference = "Stop"
python -m unittest discover -s tests -t .
python scripts/uict_tools.py validate
python scripts/uict_tools.py stats
python -m experiments.run_all --seed 1234 --quick
try { python scripts/build_report.py } catch { Write-Host "paper and results differ: see message above" }
