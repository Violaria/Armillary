#!/usr/bin/env python3
"""Install the Rust client as the armillary and arml commands."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil

parser = argparse.ArgumentParser()
parser.add_argument('--release', required=True, type=Path)
args = parser.parse_args()
source = args.release.resolve()
manifest = json.loads((source / 'release.json').read_text())
if not re.fullmatch(r'[A-Za-z0-9._-]+', manifest['releaseId']):
    raise SystemExit('Invalid release ID')
binary = source / 'client/armillary'
if hashlib.sha256(binary.read_bytes()).hexdigest() != manifest['files']['client/armillary']:
    raise SystemExit('CLI artifact checksum mismatch')
directory = Path.home() / '.local/bin'
directory.mkdir(parents=True, exist_ok=True)
wrapper = directory / 'armillary'
if wrapper.exists() and 'armillary-cli' not in wrapper.read_text():
    raise SystemExit('Existing armillary command is unrelated')
shortCommand = directory / 'arml'


def checkShortCommand():
    if not shortCommand.is_symlink() or shortCommand.readlink() != Path(wrapper.name):
        raise SystemExit('Existing arml command is unrelated')


if shortCommand.is_symlink() or shortCommand.exists():
    checkShortCommand()
destination = Path.home() / '.local/lib/armillary-cli' / manifest['releaseId']
destination.mkdir(parents=True, exist_ok=True)
shutil.copy2(binary, destination / 'armillary')
(destination / 'armillary').chmod(0o755)
# Links in the terminal open the web console at the address the Host serves to browsers.
try:
    origins = json.loads(Path('/opt/Armillarium/config/server.json').read_text())['allowedOrigins']
except (OSError, KeyError):
    origins = []
web = next((origin for origin in origins if origin.startswith('https://')), None)
wrapper.write_text(
    '#!/bin/sh\nexport ARMILLARY_KEY_FILE="${ARMILLARY_KEY_FILE:-/opt/Armillarium/config/owner.key}"\n'
    + (f'export ARMILLARY_WEB_URL="${{ARMILLARY_WEB_URL:-{web}}}"\n' if web else '')
    + 'exec '
    + shlex.quote(str(destination / 'armillary'))
    + ' "$@"\n'
)
wrapper.chmod(0o755)
try:
    shortCommand.symlink_to(wrapper.name)
except FileExistsError:
    checkShortCommand()
# The trial entry of earlier installations is withdrawn.
former = directory / 'armillary-next'
if former.exists() and 'armillary-cli' in former.read_text():
    former.unlink()
print(wrapper)
