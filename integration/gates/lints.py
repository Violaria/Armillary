#!/usr/bin/env python3
"""Require denied warnings declared once per workspace and no lint suppression in first-party source."""

from pathlib import Path
import re
import tomllib

root = Path(__file__).resolve().parents[2]
SOURCES = {
    'src/Protocol': ['bindings/rust'],
    'src/Kernel': ['src'],
    'src/Server': ['core', 'orchestration', 'armillarium'],
    'src/Client': ['cli', 'core', 'orchestration'],
}
SUPPRESSION = re.compile(r'#!?\[\s*(allow|expect)\s*\(')
failures = []
for repository, sources in SOURCES.items():
    manifest = tomllib.loads((root / repository / 'Cargo.toml').read_text())
    lints = manifest.get('workspace', {}).get('lints')
    if lints is None:
        # A crate exported as an artifact declares its lints on the package.
        lints = tomllib.loads((root / repository / sources[0] / 'Cargo.toml').read_text()).get('lints', {})
    everything = lints.get('clippy', {}).get('all')
    level = everything.get('level') if isinstance(everything, dict) else everything
    if level != 'deny':
        failures.append(f'{repository}: clippy::all is not denied')
    if lints.get('rust', {}).get('unsafe_code') != 'forbid':
        failures.append(f'{repository}: unsafe_code is not forbidden')
    for source in sources:
        for path in (root / repository / source).rglob('*.rs'):
            if 'target' in path.parts or path.name == 'Generated.rs':
                continue
            for number, line in enumerate(path.read_text().split('\n'), 1):
                if SUPPRESSION.search(line):
                    failures.append(f'{path.relative_to(root)}:{number}: lint suppression')
if failures:
    raise SystemExit('\n'.join(failures[:40]))
print('Warnings are denied in every workspace and no source suppresses a lint.')
