#!/usr/bin/env sh
# Reproduce the Linux-capable results. Prints exactly what ran; anything that cannot run is listed by results/status.json.
set -eu
python -m unittest discover -s tests -t .
python scripts/uict_tools.py validate
python scripts/uict_tools.py stats
python -m experiments.run_all --seed "${SEED:-1234}" ${QUICK:+--quick}
python scripts/build_report.py || echo "report not built: see the message above (missing / stale / draft results)"
