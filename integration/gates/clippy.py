#!/usr/bin/env python3
"""Run Clippy with denied warnings over every target of Kernel, Server and Client.

ARMILLARY_CARGO names the command that replaces `cargo`, such as a wrapper that holds a shared build lock.
"""

import os
from pathlib import Path
import shlex
import shutil
import subprocess

root = Path(__file__).resolve().parents[2]
cargo = shlex.split(os.environ.get('ARMILLARY_CARGO', 'cargo'))
if shutil.which(cargo[0]) is None:
    print(f'{cargo[0]} is not installed')
    raise SystemExit(77)
failures = []
for name in ['Kernel', 'Server', 'Client']:
    result = subprocess.run(
        [*cargo, 'clippy', '--workspace', '--all-targets', '--keep-going', '--', '-D', 'warnings'],
        cwd=root / 'src' / name,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        failures.append(f'{name}:\n{result.stderr.strip()[-6000:]}')
if failures:
    raise SystemExit('\n'.join(failures))
print('Clippy accepts every target of Kernel, Server and Client.')
