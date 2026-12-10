#!/usr/bin/env python3
"""Explicitly import editable first revisions; never overwrite existing configuration."""

import argparse
import json
from pathlib import Path
import urllib.error
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument('--server', default='http://127.0.0.1:8642')
parser.add_argument('--keyFile', type=Path, default=Path('/opt/Armillarium/config/owner.key'))
parser.add_argument('--directory', type=Path, default=Path(__file__).parent / 'examples/config')
args = parser.parse_args()
headers = {
    'Authorization': 'Bearer ' + args.keyFile.read_text().strip(),
    'Armillary-Protocol': '2.0',
    'Content-Type': 'application/json',
}
for kind in ['instances', 'bindings', 'prompts', 'recipes']:
    body = json.loads((args.directory / (kind + '.json')).read_text())
    url = args.server.rstrip('/') + '/api/v2/config/' + kind
    try:
        with urllib.request.urlopen(urllib.request.Request(url + '/' + body['id'] + '/1', headers=headers)) as response:
            existing = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
    else:
        if existing != body:
            raise SystemExit(f'{kind}/{body["id"]}@1 already exists with different content')
        print(f'{kind}/{body["id"]}@1 already imported')
        continue
    request = urllib.request.Request(
        url, method='POST', data=json.dumps(body).encode(), headers={**headers, 'If-Match': '0'}
    )
    with urllib.request.urlopen(request) as response:
        json.load(response)
    print(f'Imported {kind}/{body["id"]}@1')
