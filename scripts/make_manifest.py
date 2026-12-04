"""Regenerate evidence/MANIFEST.sha256 for the evidence logs.

Usage (from the repository root):

    python scripts/make_manifest.py

Every evidence/*.log is hashed except verify_evidence.log, which is the output
of the verification run itself and therefore cannot hash itself.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = REPO_ROOT / 'evidence'
MANIFEST = EVIDENCE / 'MANIFEST.sha256'
VERIFY_LOG = EVIDENCE / 'verify_evidence.log'


def main() -> int:
    targets = sorted(p for p in EVIDENCE.glob('*.log') if p.name != VERIFY_LOG.name)
    lines = [
        f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(REPO_ROOT).as_posix()}'
        for path in targets
    ]
    MANIFEST.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'wrote {len(lines)} entries to {MANIFEST.relative_to(REPO_ROOT).as_posix()}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
