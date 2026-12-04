"""Recompute the delivered evidence without a database.

Usage (from the repository root):

    python scripts/verify_evidence.py

Three checks, all offline:

1. AC3: re-run the five timeline cases through app/services/timeline.py and
   compare every rendered line with evidence/offline_check.log verbatim.
2. AC4: assign raw_text on an unbound IpSegment instance (no Session, no
   connection) and confirm a changed value raises ImmutableFieldError while a
   same-value write does not.
3. Integrity: hash every evidence/*.log and compare it with
   evidence/MANIFEST.sha256.

Exit code 0 and a final line of "EVIDENCE VERIFY: PASS" mean all three agree.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = REPO_ROOT / 'evidence'
OFFLINE_LOG = EVIDENCE / 'offline_check.log'
MANIFEST = EVIDENCE / 'MANIFEST.sha256'
VERIFY_LOG = EVIDENCE / 'verify_evidence.log'

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.models.errors import ImmutableFieldError  # noqa: E402
from app.models.transcript import IpSegment  # noqa: E402
from app.services.timeline import validate_timeline  # noqa: E402


class Output:
    '''Print each line and keep a copy for evidence/verify_evidence.log.'''

    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, line: str = '') -> None:
        self.lines.append(line)
        print(line)


def _load_cases() -> list:
    '''Reuse the case inputs from examples/offline_check.py (single source).'''

    path = REPO_ROOT / 'examples' / 'offline_check.py'
    spec = importlib.util.spec_from_file_location('offline_check_cases', path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'cannot load {path}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CASES


def _codes_text(codes: tuple[str, ...]) -> str:
    return ','.join(codes) if codes else '-'


def check_ac3(out: Output, log_lines: set[str]) -> int:
    failures = 0
    out('AC3 recompute (app/services/timeline.py):')
    for name, rows, expected_ok, expected_overlap, expected_codes in _load_cases():
        segments = [
            {'seq': seq, 'start_ms': start_ms, 'end_ms': end_ms}
            for seq, start_ms, end_ms in rows
        ]
        report = validate_timeline(segments)
        expect = (
            f'ok={expected_ok},max_overlap_ms={expected_overlap},'
            f'codes={_codes_text(expected_codes)}'
        )
        actual = (
            f'ok={report.ok},max_overlap_ms={report.max_overlap_ms},'
            f'codes={_codes_text(report.codes)}'
        )
        result = 'PASS' if expect == actual else 'FAIL'
        rendered = f'CASE={name} EXPECT={expect} ACTUAL={actual} RESULT={result}'
        matched = rendered in log_lines
        out(f'{rendered} LOG_MATCH={"OK" if matched else "FAIL"}')
        if not matched:
            failures += 1
    return failures


def check_orm(out: Output) -> int:
    failures = 0
    out('AC4 ORM check (unbound instance, no Session):')
    segment = IpSegment()
    segment.raw_text = 'engine output'
    try:
        segment.raw_text = 'human rewrite'
    except ImmutableFieldError:
        pass
    else:
        failures += 1
        out('ORM_CASE=FAIL (a changed raw_text was accepted)')
    try:
        segment.raw_text = 'engine output'
    except ImmutableFieldError:
        failures += 1
        out('ORM_CASE=FAIL (same-value reassignment raised ImmutableFieldError)')
    if failures == 0:
        out('ORM_CASE=PASS')
    return failures


def check_manifest(out: Output) -> int:
    failures = 0
    out('Evidence manifest (sha256):')
    entries: dict[str, str] = {}
    for raw in MANIFEST.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        digest, _, rel = line.partition('  ')
        entries[rel.strip()] = digest.strip()

    logs = sorted(
        path for path in EVIDENCE.glob('*.log') if path.name != VERIFY_LOG.name
    )
    seen: set[str] = set()
    for path in logs:
        rel = path.relative_to(REPO_ROOT).as_posix()
        seen.add(rel)
        expected = entries.get(rel)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if expected is None:
            out(f'FAIL missing-from-manifest {rel}')
            failures += 1
        elif expected != actual:
            out(f'FAIL mismatch {rel}')
            failures += 1
        else:
            out(f'OK {rel}')

    for rel in sorted(set(entries) - seen):
        out(f'FAIL unexpected {rel}')
        failures += 1
    return failures


def main() -> int:
    if not OFFLINE_LOG.exists():
        print(f'missing {OFFLINE_LOG}')
        return 1
    if not MANIFEST.exists():
        print(f'missing {MANIFEST}')
        return 1

    out = Output()
    log_lines = set(
        line.strip()
        for line in OFFLINE_LOG.read_text(encoding='utf-8').splitlines()
        if line.strip()
    )
    failures = check_ac3(out, log_lines)
    failures += check_orm(out)
    failures += check_manifest(out)

    if failures:
        out(f'EVIDENCE VERIFY: FAIL ({failures} mismatch(es))')
        VERIFY_LOG.write_text('\n'.join(out.lines) + '\n', encoding='utf-8')
        return 1

    out('EVIDENCE VERIFY: PASS')
    VERIFY_LOG.write_text('\n'.join(out.lines) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
