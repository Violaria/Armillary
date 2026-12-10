#!/usr/bin/env python3
"""Import explicit ordered configuration revisions into either Host; never overwrite."""

import argparse, json, subprocess, tempfile
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--cli', default='armillary')
p.add_argument('--local', type=Path)
p.add_argument('--server', default='http://127.0.0.1:8642')
p.add_argument('--keyFile', type=Path, default=Path('/opt/Armillarium/config/owner.key'))
p.add_argument('--catalog', type=Path, default=Path(__file__).parent / 'examples/capabilities/catalog.json')
a = p.parse_args()
base = [a.cli, '--json'] + (
    ['--local', str(a.local)] if a.local else ['--server', a.server, '--keyFile', str(a.keyFile)]
)
with tempfile.TemporaryDirectory(prefix='armillary-import-') as tmp:
    for item in json.loads(a.catalog.read_text()):
        kind, body = item['kind'], item['body']
        revision = body['revision']
        if type(revision) is not int or revision < 1:
            raise SystemExit('Revision must be a positive integer')
        listed = subprocess.run(base + ['config', 'list', kind], capture_output=True, text=True, check=True)
        versions = [entry for entry in json.loads(listed.stdout) if entry['id'] == body['id']]
        existing = [entry for entry in versions if entry['revision'] == revision]
        if existing:
            if existing[0] != body:
                raise SystemExit(f'{kind}/{body["id"]}@{revision} differs; publish a new revision explicitly')
            print(f'{kind}/{body["id"]}@{revision} already imported')
            continue
        latest = max((entry['revision'] for entry in versions), default=0)
        if latest != revision - 1:
            raise SystemExit(
                f'{kind}/{body["id"]}: expected preceding revision {revision - 1}, found {latest}; import revisions in order'
            )
        path = Path(tmp) / 'config.json'
        path.write_text(json.dumps(body))
        path.chmod(0o600)
        result = subprocess.run(
            base + ['config', 'publish', kind, '--file', str(path)],
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise SystemExit(f'{kind}/{body["id"]}@{revision}: ' + result.stdout + result.stderr)
        print(f'Imported {kind}/{body["id"]}@{revision}')
