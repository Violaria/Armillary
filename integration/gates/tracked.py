#!/usr/bin/env python3
"""Check that tracked paths can coexist on Windows and exclude build products."""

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


def CheckTrackedPaths(Root):
    Names = subprocess.check_output(['git', 'ls-files', '-z'], cwd=Root).decode().split('\0')
    Spellings = {}
    for Name in filter(None, Names):
        Entry = Path(Name)
        for Part in (Entry, *Entry.parents):
            Key = str(Part).casefold()
            Previous = Spellings.setdefault(Key, Part)
            if Previous != Part:
                raise SystemExit(f'{Root}: tracked paths differ only in case: {Previous} / {Part}')


found = []
for repository, paths in PRODUCTS.items():
    CheckTrackedPaths(root / repository)
    listed = subprocess.check_output(['git', 'ls-files', '--', *paths], cwd=root / repository, text=True).split('\n')
    found += [f'{repository}/{name}' for name in listed if name]
if found:
    raise SystemExit('Tracked build products: ' + ', '.join(found[:10]))
print('No build product or release artifact is tracked.')
