#!/usr/bin/env python3
"""Reject build products and release artifacts in version control."""

from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[2]
PRODUCTS = {
    '.': ['integration/bundles'],
    'src/Client': ['web/src/validators.js', 'web/src/validators.d.ts', 'dist', 'node_modules'],
    'src/Runtime': ['target'],
    'src/Server': ['target'],
    'src/Protocol': ['target', 'node_modules'],
}
found = []
for repository, paths in PRODUCTS.items():
    listed = subprocess.check_output(['git', 'ls-files', '--', *paths], cwd=root / repository, text=True).split('\n')
    found += [f'{repository}/{name}' for name in listed if name]
if found:
    raise SystemExit('Tracked build products: ' + ', '.join(found[:10]))
print('No build product or release artifact is tracked.')
