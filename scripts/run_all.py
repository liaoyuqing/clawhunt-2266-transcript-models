"""Run the delivery end to end against the database in DATABASE_URL.

    python scripts/run_all.py

Steps, in order; the first non-zero exit stops the run:

1. alembic upgrade head
2. alembic check
3. pytest -q
4. examples/offline_check.py

The last line is RUN_ALL_OK on success. Works with the docker-compose PostgreSQL
16 service and with any existing PostgreSQL 16 instance.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

STEPS = [
    [sys.executable, '-m', 'alembic', 'upgrade', 'head'],
    [sys.executable, '-m', 'alembic', 'check'],
    [sys.executable, '-m', 'pytest', '-q'],
    [sys.executable, 'examples/offline_check.py'],
]


def main() -> int:
    for step in STEPS:
        print('$ ' + ' '.join(step[1:] if step[0] == sys.executable else step), flush=True)
        completed = subprocess.run(step, cwd=str(REPO_ROOT))
        if completed.returncode != 0:
            print(f'RUN_ALL_FAILED (exit {completed.returncode})')
            return completed.returncode
    print('RUN_ALL_OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
