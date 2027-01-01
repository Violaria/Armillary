#!/usr/bin/env python3
"""Run the gates registered in integration/gates.json.

Usage: check.py [gate-id ...]
A gate that cannot run in this environment exits with 77 and is reported as skipped.
A gate marked `onRequest` compiles the sources and runs only when it is named.
"""

import json
import os
from pathlib import Path
import subprocess
import sys

SKIPPED = 77

root = Path(__file__).resolve().parents[1]
gates = json.loads((root / 'integration/gates.json').read_text())['gates']
selected = set(sys.argv[1:])
unknown = selected - {gate['id'] for gate in gates}
if unknown:
    raise SystemExit(f'Unknown gate: {", ".join(sorted(unknown))}')

failed, skipped = [], []
for gate in gates:
    if selected and gate['id'] not in selected:
        continue
    if not selected and gate.get('onRequest'):
        skipped.append(gate['id'])
        print(f'skip  {gate["id"]}: run `check.py {gate["id"]}`')
        continue
    environment = {**os.environ, **gate.get('environment', {})}
    result = subprocess.run(
        gate['command'], cwd=root / gate.get('cwd', '.'), env=environment, capture_output=True, text=True
    )
    output = (result.stdout + result.stderr).strip()
    if result.returncode == SKIPPED:
        skipped.append(gate['id'])
        print(f'skip  {gate["id"]}: {output.splitlines()[-1] if output else ""}')
    elif result.returncode:
        failed.append(gate['id'])
        print(f'FAIL  {gate["id"]} (constitution {gate["rule"]})\n{output}')
    else:
        print(f'pass  {gate["id"]}')
if failed:
    raise SystemExit(f'{len(failed)} gate(s) failed: {", ".join(failed)}')
print(f'All gates passed{f"; skipped: {', '.join(skipped)}" if skipped else ""}.')
