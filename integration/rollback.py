#!/usr/bin/env python3
"""Restore an archived baseline with its release, configuration and client entry; keep all new-version data."""

import argparse
import json
import os
from pathlib import Path
import pwd

from releaseSupport import PREFIX, restoreArchive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run the reviewed rollback with sudo /usr/bin/python3')
    archive = args.archive.resolve()
    record = json.loads((archive / 'deployment.json').read_text())
    current = (PREFIX / 'current').resolve().name
    if current != record['newReleaseId']:
        raise ValueError('Current release differs from the deployment being rolled back')
    result = restoreArchive(archive, pwd.getpwnam(record['serviceUser']))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
