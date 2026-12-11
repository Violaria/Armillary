#!/usr/bin/env python3
"""Install a release whose database starts from a configuration-only seed.

`--archiveBaseline` is for a release that cannot serve the deployed data. `--ownerKey` is a key of the
seed's owner principal; it becomes `config/owner.key`, which the host's CLI and readiness checks use. The service stops and the
running release writes a backup. The whole data directory then moves into an archive named
`archives/<UTC time>-schema<N>-<new release>`, together with the configuration, manifest, unit and
client entry it belongs to, and the seed becomes the data directory. A failed start restores the
archive; `rollback.py --archive` does the same later. `--dryRun` runs every check that needs no root
and prints the plan.
"""

import argparse
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import time

from releaseSupport import (
    OWNER_KEY,
    PREFIX,
    checksum,
    configurationsDigest,
    databaseFacts,
    databaseVersion,
    health,
    installData,
    installFiles,
    manifestAt,
    ownTree,
    restoreArchive,
    seedFacts,
    service,
    switch,
    writePrivate,
)

STAMP = '%Y%m%dT%H%M%SZ'


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--bootstrap', type=Path, required=True)
    parser.add_argument('--serviceUser', required=True)
    parser.add_argument('--archiveBaseline', action='store_true', required=True)
    parser.add_argument('--seedData', type=Path)
    parser.add_argument('--validation', type=Path)
    parser.add_argument('--ownerKey', type=Path)
    parser.add_argument('--dryRun', action='store_true')
    return parser.parse_args()


def validate(args):
    source = args.release.resolve()
    manifest = manifestAt(source)
    user = pwd.getpwnam(args.serviceUser)
    config = json.loads(args.bootstrap.read_text())
    expected = {
        'DataDir': str(PREFIX / 'data'),
        'BrowserKeyFile': str(PREFIX / 'config/browser-session.key'),
        'WebDirectory': str(PREFIX / 'current/web'),
    }
    if any(config.get(key) != value for key, value in expected.items()):
        raise ValueError('Bootstrap must use the managed data, authentication and web paths')
    unit = Path('/etc/systemd/system/armillarium.service')
    if not unit.exists() or 'ExecStart=/opt/Armillarium/current/bin/armillarium serve' not in unit.read_text():
        raise ValueError('This upgrade installer requires the existing managed service unit')
    if f'User={user.pw_name}\n' not in unit.read_text():
        raise ValueError('Service user differs from the existing unit')
    current = PREFIX / 'current'
    if not current.is_symlink():
        raise ValueError('Existing current release must be a symlink')
    oldTarget = os.readlink(current)
    oldManifest = manifestAt(current)
    version = databaseVersion(PREFIX / 'data')
    facts = {'oldManifest': oldManifest}
    if args.archiveBaseline:
        if oldManifest['releaseId'] == manifest['releaseId']:
            raise ValueError('This release is already current')
        if version != oldManifest['databaseSchemaVersion']:
            raise ValueError('Deployed database is not the schema of the current release')
        if args.seedData is None or args.validation is None or args.ownerKey is None:
            raise ValueError('Baseline archive requires an empty-history seed, validation report and owner key')
        if (PREFIX / 'data').is_symlink() or args.seedData.resolve().is_relative_to(PREFIX):
            raise ValueError('Seed and service data must be separate real directories')
        facts['oldCounts'] = databaseFacts(PREFIX / 'data', version)
        facts['seedCounts'] = seedFacts(args.seedData, manifest['databaseSchemaVersion'])
        # The backup, the release and the seed are written beside the data that moves into the archive.
        required = sum(
            path.stat().st_size
            for root in (PREFIX / 'data', source, args.seedData)
            for path in root.rglob('*')
            if path.is_file()
        )
        if shutil.disk_usage(PREFIX).free < 2 * required:
            raise ValueError('Insufficient free space for the backup, release and seed')
        validation = json.loads(args.validation.read_text())
        expectedValidation = {
            'passed': True,
            'releaseId': manifest['releaseId'],
            'serverConfigSha256': checksum(args.bootstrap),
            'seedDatabaseSha256': checksum(args.seedData / 'armillarium.sqlite3'),
            'ownerKeySha256': checksum(args.ownerKey),
            'sourceConfigSha256': checksum(PREFIX / 'config/server.json'),
            'sourceConfigurationsSha256': configurationsDigest(PREFIX / 'data'),
        }
        if any(validation.get(key) != value for key, value in expectedValidation.items()):
            raise ValueError('Validation evidence does not match this release, configuration and seed')
    elif version > manifest['databaseSchemaVersion'] or args.seedData is not None:
        raise ValueError('An older database baseline requires an explicit archival deployment')
    return source, manifest, user, config, oldTarget, facts


def archiveName(stamp, oldSchema, manifest):
    return f'{stamp}-schema{oldSchema}-{manifest["releaseId"]}'


def archiveBaseline(args, manifest, user, oldTarget, oldManifest):
    stamp = time.strftime(STAMP, time.gmtime())
    oldSchema = oldManifest['databaseSchemaVersion']
    archive = PREFIX / 'archives' / archiveName(stamp, oldSchema, manifest)
    archive.mkdir(parents=True, mode=0o700)
    os.chown(archive, user.pw_uid, user.pw_gid)
    oldConfig = PREFIX / 'config/server.json'
    shutil.copy2(oldConfig, archive / 'server.json')
    shutil.copy2(PREFIX / 'current/release.json', archive / 'release.json')
    shutil.copy2('/etc/systemd/system/armillarium.service', archive / 'armillarium.service')
    client = Path(user.pw_dir) / '.local/bin/armillary'
    if client.exists():
        if 'armillary-cli' not in client.read_text():
            raise ValueError('Client entry is no longer managed by this installation')
        shutil.copy2(client, archive / 'armillary')
    oldCounts = databaseFacts(PREFIX / 'data', oldSchema)
    backup = PREFIX / 'backups' / ('before-' + manifest['releaseId'] + '-' + stamp)
    subprocess.run(
        [
            '/usr/sbin/runuser',
            '-u',
            user.pw_name,
            '--',
            str(PREFIX / 'current/bin/armillarium'),
            'backup',
            '--config',
            str(oldConfig),
            '--destination',
            str(backup),
        ],
        check=True,
    )
    record = {
        'prefix': str(PREFIX),
        'oldTarget': oldTarget,
        'newReleaseId': manifest['releaseId'],
        'oldConfigSha256': checksum(oldConfig),
        'oldCounts': oldCounts,
        'backup': str(backup),
        'serviceUser': user.pw_name,
        'dataPolicy': (
            f'Archive the schema {oldSchema} data of {oldManifest["releaseId"]}; '
            f'start schema {manifest["databaseSchemaVersion"]} with configuration only.'
        ),
    }
    writePrivate(archive / 'deployment.json', json.dumps(record, indent=2) + '\n', user)
    ownTree(archive, user)
    (PREFIX / 'data').rename(archive / 'data')
    return archive


def main():
    args = arguments()
    source, manifest, user, config, oldTarget, facts = validate(args)
    oldManifest = facts['oldManifest']
    plan = {
        'oldTarget': oldTarget,
        'releaseId': manifest['releaseId'],
        'archiveBaseline': args.archiveBaseline,
        'oldProtocol': oldManifest['protocolVersion'],
        'oldSchema': oldManifest['databaseSchemaVersion'],
        'newProtocol': manifest['protocolVersion'],
        'newSchema': manifest['databaseSchemaVersion'],
        'seedConfigurationsOnly': args.seedData is not None,
    }
    if args.dryRun:
        steps = [
            f'install {PREFIX}/releases/{manifest["releaseId"]}',
            'systemctl stop armillarium.service',
            'repeat these checks against the stopped service',
            f'{PREFIX}/{oldTarget}/bin/armillarium backup --destination '
            f'{PREFIX}/backups/before-{manifest["releaseId"]}-<UTC time>',
            f'move {PREFIX}/data to {PREFIX}/archives/'
            f'{archiveName("<UTC time>", oldManifest["databaseSchemaVersion"], manifest)}/data '
            'beside server.json, release.json, armillarium.service, armillary and deployment.json',
            f'copy {args.seedData.resolve()} to {PREFIX}/data (owner {user.pw_name}, directories 0700, files 0600)',
            f'replace {PREFIX}/config/server.json with {args.bootstrap.resolve()}',
            f'write {PREFIX}/{OWNER_KEY} from {args.ownerKey.resolve()} (owner {user.pw_name}, 0600)',
            f'point {PREFIX}/current at releases/{manifest["releaseId"]}',
            'systemctl start armillarium.service',
            f'await storageReady from the service bound to {config["Bind"]}',
            'on any failure: restore the archived data, configuration, client entry and release, then start it',
        ]
        report = {**plan, 'dryRun': True, 'serviceUser': user.pw_name, 'steps': steps}
        report.update({key: facts[key] for key in ('oldCounts', 'seedCounts') if key in facts})
        print(json.dumps(report, indent=2))
        return
    if os.geteuid() != 0:
        raise SystemExit('Run the reviewed installer with sudo /usr/bin/python3')
    installFiles(source, manifest)
    service('stop')
    archive = None
    try:
        # Recheck after shutdown: the read-only plan cannot authorize work accepted later.
        validate(args)
        archive = archiveBaseline(args, manifest, user, oldTarget, oldManifest)
        installData(args.seedData, user)
        writePrivate(PREFIX / 'config/server.json', args.bootstrap.read_text(), user)
        writePrivate(PREFIX / OWNER_KEY, args.ownerKey.read_text(), user)
        switch('releases/' + manifest['releaseId'])
        service('start')
        ready = health(config, manifest['protocolVersion'])
    except BaseException:
        if archive is not None and (archive / 'data').exists():
            print(json.dumps({'automaticRollback': restoreArchive(archive, user)}))
        else:
            service('stop')
            # Before the baseline moves, the old binary still owns the old database.
            if databaseVersion(PREFIX / 'data') == oldManifest['databaseSchemaVersion']:
                switch(oldTarget)
                service('start')
        raise
    result = {**plan, 'installed': True, 'archive': str(archive) if archive else None, 'health': ready}
    if archive:
        writePrivate(archive / 'installed.json', json.dumps(result, indent=2) + '\n', user)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
