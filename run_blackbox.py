#!/usr/bin/env python
"""
run_blackbox.py — 1-Click OvaLens Black-Box Interactive Scorecard Launcher

Launches the interactive Black-Box Scorecard UI (with per-case Run buttons)
targeting the live backend (:8000) if running, or auto-falling back to the
in-process FastAPI app when offline.

Usage:
    python run_blackbox.py              # Interactive UI (auto-opens browser)
    python run_blackbox.py --batch      # Run all checks once in terminal & save HTML
    run_blackbox.bat                    # 1-Click on Windows
"""

import os
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
for path in (str(REPO_ROOT), str(SCRIPTS_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import run_blackbox_suite  # noqa: E402


def main(argv=None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    batch_mode = False
    include_lockout = False
    forwarded = []
    for arg in raw:
        if arg == "--batch":
            batch_mode = True
        elif arg == "--include-lockout":
            include_lockout = True
        else:
            forwarded.append(arg)

    if "--auto" not in forwarded and "--in-process" not in forwarded:
        forwarded.append("--auto")
    if not include_lockout and "--skip-lockout" not in forwarded:
        forwarded.append("--skip-lockout")
    if not batch_mode and "--serve" not in forwarded and "--purge-test-data" not in forwarded:
        forwarded.append("--serve")

    return run_blackbox_suite.main(forwarded)


if __name__ == "__main__":
    os.chdir(REPO_ROOT)
    raise SystemExit(main())
