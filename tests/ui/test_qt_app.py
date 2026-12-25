"""The whole application, started once in a process of its own (a second QApplication cannot live beside that of pytest-qt)."""
import subprocess
import sys
from pathlib import Path


def test_the_parts_of_the_application_work_together():
    script = Path(__file__).with_name("app_scenario.py")
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr[-3000:]
    assert run.stdout.count("ok ") == 5, run.stdout
