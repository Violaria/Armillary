#!/usr/bin/env python3
"""Check that Python scripts of every repository are in ruff's standard format."""

from pathlib import Path
import shutil
import subprocess
import sys

SKIPPED = 77
root = Path(__file__).resolve().parents[2]
ruff = shutil.which('ruff')
if ruff is None:
    print('ruff is not installed')
    sys.exit(SKIPPED)
targets = ['integration'] + [f'src/{name}/tools' for name in ('Protocol', 'Runtime', 'Server', 'Client')]
sys.exit(subprocess.run([ruff, 'format', '--check', *targets], cwd=root).returncode)
