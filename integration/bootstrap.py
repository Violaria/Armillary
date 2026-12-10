#!/usr/bin/env python3
"""Populate the pinned submodules from the configured remotes, or from the repository bundles of a release."""

import argparse
from pathlib import Path
import subprocess

REPOSITORIES = ['Protocol', 'Runtime', 'Server', 'Client']

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    '--offline',
    type=Path,
    metavar='BUNDLES',
    help='Directory holding <Repository>.bundle files, as written by package.py',
)
args = parser.parse_args()

if args.offline:
    for name in REPOSITORIES:
        bundle = (args.offline / f'{name}.bundle').resolve()
        subprocess.run(['git', 'bundle', 'verify', str(bundle)], cwd=root, check=True)
        subprocess.run(['git', 'config', f'submodule.src/{name}.url', str(bundle)], cwd=root, check=True)
    command = ['git', '-c', 'protocol.file.allow=always', 'submodule', 'update', '--init', '--checkout']
else:
    subprocess.run(['git', 'submodule', 'sync', '--recursive'], cwd=root, check=True)
    command = ['git', 'submodule', 'update', '--init', '--checkout']
subprocess.run(command, cwd=root, check=True)
