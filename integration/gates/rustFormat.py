#!/usr/bin/env python3
"""Require rustfmt output in the first-party crates of every repository. Exported artifacts keep their source bytes."""

from pathlib import Path
import shutil
import subprocess

root = Path(__file__).resolve().parents[2]
cargo = shutil.which('cargo')
if cargo is None:
    print('cargo is not installed')
    raise SystemExit(77)
failures = []
for name, selection in {'Kernel': ['-p', 'ArmillaryKernel'], 'Server': [], 'Client': []}.items():
    result = subprocess.run(
        [cargo, 'fmt', *selection, '--check', '--', '-l'], cwd=root / 'src' / name, capture_output=True, text=True
    )
    if result.returncode:
        failures.append(f'{name}:\n{(result.stdout or result.stderr).strip()}')
if failures:
    raise SystemExit('\n'.join(failures))
print('Kernel, Server and Client follow rustfmt.')
