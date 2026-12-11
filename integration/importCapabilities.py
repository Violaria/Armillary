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
base = [a.cli, '--Json'] + (
    ['--Local', str(a.local)] if a.local else ['--Server', a.server, '--KeyFile', str(a.keyFile)]
)
with tempfile.TemporaryDirectory(prefix='armillary-import-') as tmp:
    for item in json.loads(a.catalog.read_text()):
        kind, body = item['Kind'], item['Body']
        revision = body['Revision']
        if type(revision) is not int or revision < 1:
            raise SystemExit('Revision must be a positive integer')
        listed = subprocess.run(base + ['Config', 'List', kind], capture_output=True, text=True, check=True)
        versions = [entry for entry in json.loads(listed.stdout) if entry['Id'] == body['Id']]
        existing = [entry for entry in versions if entry['Revision'] == revision]
        if existing:
            if existing[0] != body:
                raise SystemExit(f'{kind}/{body["Id"]}@{revision} differs; publish a new revision explicitly')
            print(f'{kind}/{body["Id"]}@{revision} already imported')
            continue
        latest = max((entry['Revision'] for entry in versions), default=0)
        if latest != revision - 1:
            raise SystemExit(
                f'{kind}/{body["Id"]}: expected preceding revision {revision - 1}, found {latest}; import revisions in order'
            )
        path = Path(tmp) / 'config.json'
        path.write_text(json.dumps(body))
        path.chmod(0o600)
        result = subprocess.run(
            base + ['Config', 'Publish', kind, '--File', str(path)],
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise SystemExit(f'{kind}/{body["Id"]}@{revision}: ' + result.stdout + result.stderr)
        print(f'Imported {kind}/{body["Id"]}@{revision}')
