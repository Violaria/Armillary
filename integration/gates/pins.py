#!/usr/bin/env python3
"""Verify that checkouts, gitlinks and exported artifacts match the pinned source combination."""

import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[2]
source = json.loads((root / 'integration/sourceLock.json').read_text())

if set(source['revisions']) != {'Protocol', 'Kernel', 'Server', 'Client'}:
    raise SystemExit('Source lock must pin Protocol, Kernel, Server and Client')
for name, revision in source['revisions'].items():
    repository = root / 'src' / name
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repository, text=True).strip()
    if actual != revision:
        raise SystemExit(f'{name}: checkout disagrees with source lock')
    index = subprocess.check_output(['git', 'ls-files', '--stage', '--', f'src/{name}'], cwd=root, text=True).split()
    if len(index) < 2 or index[:2] != ['160000', revision]:
        raise SystemExit(f'{name}: missing or inconsistent gitlink')

kernelFiles = None
for name in ['Kernel', 'Server', 'Client']:
    if name != 'Kernel':
        artifact = json.loads((root / 'src' / name / 'vendor/armillaryKernel/provenance.json').read_text())
        if kernelFiles is not None and kernelFiles != artifact['files']:
            raise SystemExit('Client and Server do not use identical Kernel artifacts')
        kernelFiles = artifact['files']
    for provenance in (root / 'src' / name / 'vendor').glob('*/provenance.json'):
        artifact = json.loads(provenance.read_text())
        dependency = 'Kernel' if provenance.parent.name == 'armillaryKernel' else 'Protocol'
        if artifact['revision'] != source['revisions'][dependency]:
            raise SystemExit(f'{name}: wrong {dependency} revision')
        if dependency == 'Kernel' and artifact['protocolRevision'] != source['revisions']['Protocol']:
            raise SystemExit(f'{name}: Kernel Protocol revision differs')

print('Pinned repository combination and exported artifacts verified.')
