#!/usr/bin/env python3
"""Print explicit local Exec and, optionally, Session worktree configuration; review before merging into a Host."""

import argparse
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--launcher', type=Path, default=Path('/usr/bin/bwrap'))
parser.add_argument('--program', action='append', metavar='ID=ABSOLUTE_PATH')
parser.add_argument('--timeout', type=int, default=60)
parser.add_argument('--outputLimit', type=int, default=65536)
parser.add_argument(
    '--worktreeGit', type=Path, metavar='ABSOLUTE_PATH', help='pinned git for Session worktrees, e.g. /usr/bin/git'
)
args = parser.parse_args()
if not 1 <= args.timeout <= 300 or not 1 <= args.outputLimit <= 65536:
    parser.error('Timeout must be 1–300 and output limit 1–65536')


def executable(path):
    path = Path(path)
    if not path.is_absolute() or not path.is_file():
        parser.error(f'Executable must be an existing absolute file: {path}')
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


programs = {}
for entry in args.program or ['bash=/usr/bin/bash', 'python=/usr/bin/python3']:
    name, separator, path = entry.partition('=')
    if (
        not separator
        or not name
        or name in programs
        or len(name) > 128
        or not all(c.isascii() and (c.isalnum() or c in '_-') for c in name)
    ):
        parser.error('Programs require unique IDs with letters, digits, underscore or hyphen')
    programs[name] = executable(path)
config = {
    'execution': {
        'driver': 'bubblewrap',
        'launcher': executable(args.launcher),
        'programs': programs,
        'description': 'Execute an explicitly approved registered program with an ordered arguments array and optional relative cwd. The workspace is writable; system runtime paths are read-only; network and interactive stdin are unavailable. Commands must finish within the time limit. Always inspect exit status, output and truncation flags. Use bash with arguments ["-c", "script"] only when a shell is needed.',
        'timeoutSeconds': args.timeout,
        'outputLimitBytes': args.outputLimit,
    }
}
if args.worktreeGit:
    config['worktrees'] = {'git': executable(args.worktreeGit)}
print(json.dumps(config, indent=2))
