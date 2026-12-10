#!/usr/bin/env python3
"""Keep the count of value-substituting fallbacks in first-party Rust from growing.

A fallback that replaces a missing or malformed value belongs at a declared default or a
commented absorption point (constitution VIII). The approved count per repository only shrinks:
lower it in integration/gates.json when a sweep removes some.
"""

import json
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[2]
PATTERN = re.compile(r'\.unwrap_or_default\(|\.unwrap_or\(|\.unwrap_or_else\(|\blet _ =')
GENERATED = ('Messages.rs', 'Generated.rs')
SOURCES = {
    'Runtime': ['src/Runtime/crates'],
    'Server': ['src/Server/crates'],
    'Client': ['src/Client/cli/src', 'src/Client/core/src'],
}
approved = json.loads(sys.argv[1])
failures = []
for name, directories in SOURCES.items():
    count = 0
    for path in (path for directory in directories for path in (root / directory).rglob('*.rs')):
        if {'tests', 'Tests'}.intersection(path.parts) or path.name in GENERATED or path.name.endswith('Tests.rs'):
            continue
        count += len(PATTERN.findall(path.read_text()))
    if count > approved[name]:
        failures.append(f'{name}: {count} fallbacks, approved {approved[name]}')
    elif count < approved[name]:
        print(f'{name}: {count} fallbacks; lower the approved count from {approved[name]}')
if failures:
    raise SystemExit('\n'.join(failures))
print('Fallback counts are within their approved ceilings.')
