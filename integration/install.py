#!/usr/bin/env python3
"""Install a verified release under /opt/Armillarium and manage only its systemd units.

When the configuration supervises terminals, the installer also manages `armillarium-terminals.service`,
which runs the pinned holder as supervisor; it restarts the supervisor only with the main service stopped
and only when the pinned holder or its unit changed, because that ends the terminals it started.

With --retainReleases and --retainBackups, once the installed service reports ready the installer
keeps the current release, the release it replaced, the release holding the supervised terminal holder and
the newest releases up to the given count, and
the newest pre-upgrade backups up to the given count; it removes the release directories and `before-*`
backups beyond them and prints their paths. Each run prints how many exist.
"""

import argparse
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request
import uuid

PREFIX = Path('/opt/Armillarium')
UNIT = Path('/etc/systemd/system/armillarium.service')
# Terminal holders started through this unit outlive restarts of the main service.
SUPERVISOR = Path('/etc/systemd/system/armillarium-terminals.service')
ENTRY = Path('/usr/local/bin/armillarium')
ENTRY_TARGET = '/opt/Armillarium/current/bin/armillarium'
PROTOCOL_VERSION = '2.0'
DATABASE_SCHEMA_VERSIONS = range(1, 28)
# The owner key the host keeps for its own CLI and readiness checks.
OWNER_KEY = PREFIX / 'config/owner.key'
EXECUTABLES = ('bin/armillarium', 'bin/armillaryPty', 'client/armillary')
BACKUP_PREFIX = 'before-'
READINESS_ATTEMPTS = 60
READINESS_INTERVAL_SECONDS = 0.25
READINESS_TIMEOUT_SECONDS = 2
UNIT_TEXT = """[Unit]
Description=Armillarium Agent Runtime
After=network.target{supervisor}

[Service]
Type=simple
User={user}
Group={group}
WorkingDirectory=/opt/Armillarium
ExecStart=/opt/Armillarium/current/bin/armillarium serve --config /opt/Armillarium/config/server.json
Restart=on-failure
RestartSec=3
TimeoutStopSec=10
KillMode=control-group
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
"""
SUPERVISOR_TEXT = """[Unit]
Description=Armillarium terminal holder supervisor

[Service]
Type=simple
User={user}
Group={group}
WorkingDirectory=/opt/Armillarium
ExecStart={holder} supervise --root {root}
Restart=on-failure
RestartSec=3
TimeoutStopSec=10
KillMode=control-group
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
"""


def readManifest(source):
    manifest = json.loads((source / 'release.json').read_text())
    if not re.fullmatch(r'[A-Za-z0-9._-]+', manifest['releaseId']):
        raise SystemExit('Invalid release ID')
    if (
        manifest['protocolVersion'] != PROTOCOL_VERSION
        or manifest['databaseSchemaVersion'] not in DATABASE_SCHEMA_VERSIONS
    ):
        raise SystemExit('Unsupported release contract')
    for name, expected in manifest['files'].items():
        path = source / name
        if (
            Path(name).is_absolute()
            or '..' in Path(name).parts
            or path.is_symlink()
            or not path.resolve().is_relative_to(source)
        ):
            raise SystemExit('Invalid artifact path')
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise SystemExit(f'Artifact checksum mismatch: {name}')
    actual = {str(path.relative_to(source)) for path in source.rglob('*') if path.is_file()}
    if actual != set(manifest['files']) | {'release.json'}:
        raise SystemExit('Unlisted release files')
    return manifest


def refuseForeignInstallation():
    for unit in (UNIT, SUPERVISOR):
        if unit.exists() and '/opt/Armillarium/' not in unit.read_text():
            raise SystemExit('Refusing to overwrite an unrelated service unit')
    if ENTRY.exists() and (not ENTRY.is_symlink() or os.readlink(ENTRY) != ENTRY_TARGET):
        raise SystemExit('Existing armillarium command is not managed by this installer')


def refuseNewerDatabase(manifest):
    database = PREFIX / 'data/armillarium.sqlite3'
    if not database.exists():
        return
    with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as connection:
        schema = connection.execute('PRAGMA user_version').fetchone()[0]
    if schema > manifest['databaseSchemaVersion']:
        raise SystemExit(
            'Release cannot open the deployed database schema; restore a matching backup into an isolated directory before rollback'
        )


def createDirectories(user):
    PREFIX.mkdir(mode=0o755, exist_ok=True)
    (PREFIX / 'releases').mkdir(mode=0o755, exist_ok=True)
    PREFIX.chmod(0o755)
    (PREFIX / 'releases').chmod(0o755)
    for name in ('config', 'data', 'backups'):
        path = PREFIX / name
        path.mkdir(mode=0o700, exist_ok=True)
        os.chown(path, user.pw_uid, user.pw_gid)
        path.chmod(0o700)


def copyRelease(source, manifest):
    destination = PREFIX / 'releases' / manifest['releaseId']
    if destination.exists():
        if json.loads((destination / 'release.json').read_text()) != manifest:
            raise SystemExit('Existing release has a different manifest')
        return
    staging = PREFIX / 'releases' / ('.install-' + uuid.uuid4().hex)
    staging.mkdir(mode=0o755)
    for name in manifest['files']:
        target = staging / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
        target.chmod(0o755 if name in EXECUTABLES else 0o644)
    shutil.copyfile(source / 'release.json', staging / 'release.json')
    (staging / 'release.json').chmod(0o644)
    # Public release files must remain reachable by the service user under a private installer umask.
    for directory in [staging, *(path for path in staging.rglob('*') if path.is_dir())]:
        directory.chmod(0o755)
    staging.rename(destination)


def writeConfiguration(bootstrap, user):
    configPath = PREFIX / 'config/server.json'
    if not configPath.exists():
        config = json.loads(bootstrap.read_text())
        expected = {
            'dataDir': str(PREFIX / 'data'),
            'browserKeyFile': str(PREFIX / 'config/browser-session.key'),
            'webDirectory': str(PREFIX / 'current/web'),
        }
        for key, value in expected.items():
            if config.get(key) != value:
                raise SystemExit(f'Bootstrap {key} must be {value}')
        configPath.write_text(json.dumps(config, indent=2) + '\n')
        configPath.chmod(0o600)
        os.chown(configPath, user.pw_uid, user.pw_gid)
    config = json.loads(configPath.read_text())
    # A configuration of an earlier release names its shared token; a current one is reached with the owner key.
    return configPath, Path(config['authTokenFile']) if 'authTokenFile' in config else OWNER_KEY


def bootstrapOwner(releaseId, configPath, user):
    """Creates the owner principal and its first key on a host that has none, before the service starts."""
    if OWNER_KEY.exists():
        return
    # The commands open the store directly, so the service is stopped first.
    subprocess.run(['systemctl', 'stop', 'armillarium.service'], check=False)
    binary = PREFIX / 'releases' / releaseId / 'bin/armillarium'

    def run(*arguments):
        command = ['/usr/sbin/runuser', '-u', user.pw_name, '--', str(binary), *arguments, '--config', str(configPath)]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

    run('principal', 'create', '--id', 'owner', '--name', 'Owner')
    secret = run('key', 'create', '--principal', 'owner', '--name', 'host').strip().splitlines()[-1]
    descriptor = os.open(OWNER_KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as file:
        file.write(secret + '\n')
    os.chown(OWNER_KEY, user.pw_uid, user.pw_gid)


def backUpAndSwitch(releaseId, configPath, user):
    """Back up through the running release, then point `current` at the new one. Returns the replaced target."""
    current = PREFIX / 'current'
    if current.exists() and not current.is_symlink():
        raise SystemExit('current must be a release symlink')
    previous = os.readlink(current) if current.is_symlink() else None
    target = f'releases/{releaseId}'
    if previous and previous != target:
        backup = PREFIX / 'backups' / (BACKUP_PREFIX + releaseId + '-' + time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()))
        subprocess.run(
            [
                '/usr/sbin/runuser',
                '-u',
                user.pw_name,
                '--',
                str(current / 'bin/armillarium'),
                'backup',
                '--config',
                str(configPath),
                '--destination',
                str(backup),
            ],
            check=True,
        )
    link = PREFIX / ('.current-' + uuid.uuid4().hex)
    link.symlink_to(target)
    link.replace(current)
    return previous


def supervision(configPath):
    """The pinned holder and terminals root when the Host starts holders through the supervisor."""
    config = json.loads(configPath.read_text())
    terminal = config.get('jobs', {}).get('terminal')
    if not terminal or not terminal.get('supervised'):
        return None
    holder = terminal['holder']
    if not Path(holder['path']).is_absolute() or not re.fullmatch(r'[0-9a-f]{64}', holder['sha256']):
        raise SystemExit('Invalid supervised holder')
    return {'holder': holder, 'root': str(Path(config['dataDir']) / 'terminals')}


def installUnit(user, supervised=None):
    group = grp.getgrgid(user.pw_gid).gr_name
    dependency = '\nWants=armillarium-terminals.service\nAfter=armillarium-terminals.service' if supervised else ''
    UNIT.write_text(UNIT_TEXT.format(user=user.pw_name, group=group, supervisor=dependency))
    UNIT.chmod(0o644)
    if supervised:
        text = SUPERVISOR_TEXT.format(
            user=user.pw_name, group=group, holder=supervised['holder']['path'], root=supervised['root']
        )
        supervised['unitChanged'] = not SUPERVISOR.exists() or SUPERVISOR.read_text() != text
        SUPERVISOR.write_text(text)
        SUPERVISOR.chmod(0o644)
    elif SUPERVISOR.exists():
        # Holders it started end with it; the Host reconciles them without replay.
        subprocess.run(['systemctl', 'disable', '--now', SUPERVISOR.name], check=False)
        SUPERVISOR.unlink()
    if not ENTRY.is_symlink():
        ENTRY.symlink_to(ENTRY_TARGET)


def localAddress(bind):
    """Readiness addresses the locally bound service."""
    for wildcard, loopback in (('0.0.0.0:', '127.0.0.1:'), ('[::]:', '[::1]:')):
        if bind.startswith(wildcard):
            return bind.replace(wildcard, loopback, 1)
    return bind


def supervisorCurrent(holder):
    """Whether the running supervisor executes the pinned holder; restarting it ends its terminals."""
    pid = subprocess.run(
        ['systemctl', 'show', '--property=MainPID', '--value', SUPERVISOR.name],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not pid.isdigit() or pid == '0':
        return False
    try:
        running = hashlib.sha256(Path(f'/proc/{pid}/exe').read_bytes()).hexdigest()
    except OSError:
        return False
    return running == holder['sha256']


def startSupervisor(supervised):
    """Start the supervisor before the Host; replace it only when the pinned holder changed."""
    subprocess.run(['systemctl', 'enable', SUPERVISOR.name], check=True)
    if not supervised.get('unitChanged') and supervisorCurrent(supervised['holder']):
        return False
    subprocess.run(['systemctl', 'stop', 'armillarium.service'], check=False)
    subprocess.run(['systemctl', 'restart', SUPERVISOR.name], check=True)
    return True


def startAndAwaitReadiness(configPath, tokenFile, supervised=None):
    subprocess.run(['systemctl', 'daemon-reload'], check=True)
    if supervised:
        startSupervisor(supervised)
    subprocess.run(['systemctl', 'enable', 'armillarium.service'], check=True)
    subprocess.run(['systemctl', 'restart', 'armillarium.service'], check=True)
    address = localAddress(json.loads(configPath.read_text())['bind'])
    request = urllib.request.Request(
        f'http://{address}/api/v2/health',
        headers={'Authorization': 'Bearer ' + tokenFile.read_text().strip(), 'Armillary-Protocol': PROTOCOL_VERSION},
    )
    # The opener ignores shell proxy settings so the request reaches the local service.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for attempt in range(READINESS_ATTEMPTS):
        try:
            with opener.open(request, timeout=READINESS_TIMEOUT_SECONDS) as response:
                health = json.load(response)
            if health.get('storageReady'):
                return health
        except (OSError, ValueError):
            # The service is still starting; the attempt limit bounds the wait.
            pass
        time.sleep(READINESS_INTERVAL_SECONDS)
    raise RuntimeError('Installed service failed readiness checks')


def newestFirst(paths):
    return sorted(paths, key=lambda path: path.stat().st_mtime, reverse=True)


def pinnedReleases(configPath):
    """Releases holding a file an MCP server pins: the service refuses to start without it."""
    config = json.loads(configPath.read_text())
    releases = set()
    for server in config.get('mcpServers', []):
        transport = server.get('transport', {})
        directory = Path(transport.get('directory', PREFIX))
        for name in transport.get('files', {}):
            path = Path(os.path.normpath(directory / name))
            if path.parent != path and (PREFIX / 'releases') in path.parents:
                releases.add(str(path.relative_to(PREFIX / 'releases').parts[0]))
    return sorted(releases)


def applyRetention(keptTargets, retainedReleases, retainedBackups):
    """Remove installer-created releases and pre-upgrade backups beyond the retained counts."""
    kept = {Path(target).name for target in keptTargets if target}
    releases = [
        path
        for path in (PREFIX / 'releases').iterdir()
        if path.is_dir() and not path.is_symlink() and (path / 'release.json').is_file()
    ]
    removed = []
    for index, path in enumerate(newestFirst(releases)):
        if retainedReleases is not None and index >= retainedReleases and path.name not in kept:
            shutil.rmtree(path)
            removed.append(str(path))
    backups = [
        path for path in (PREFIX / 'backups').iterdir() if path.name.startswith(BACKUP_PREFIX) and not path.is_symlink()
    ]
    for path in newestFirst(backups)[retainedBackups:] if retainedBackups is not None else []:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        removed.append(str(path))
    return {'releases': len(releases), 'backups': len(backups), 'removed': removed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--bootstrap', type=Path, required=True)
    parser.add_argument('--serviceUser', required=True)
    parser.add_argument('--retainReleases', type=int)
    parser.add_argument('--retainBackups', type=int)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run this installer as root')
    if any(count is not None and count < 1 for count in (args.retainReleases, args.retainBackups)):
        raise SystemExit('Retention counts start at 1')
    source = args.release.resolve()
    manifest = readManifest(source)
    releaseId = manifest['releaseId']
    user = pwd.getpwnam(args.serviceUser)
    if not re.fullmatch(r'[a-z_][a-z0-9_-]*', user.pw_name):
        raise SystemExit('Unsupported service username')
    refuseForeignInstallation()
    refuseNewerDatabase(manifest)
    createDirectories(user)
    copyRelease(source, manifest)
    configPath, tokenFile = writeConfiguration(args.bootstrap, user)
    previous = backUpAndSwitch(releaseId, configPath, user)
    if tokenFile == OWNER_KEY:
        bootstrapOwner(releaseId, configPath, user)
    supervised = supervision(configPath)
    installUnit(user, supervised)
    try:
        health = startAndAwaitReadiness(configPath, tokenFile, supervised)
    except Exception:
        # A new binary may already have migrated the data. Keep evidence and prevent
        # an older binary from opening it; rollback is an explicit backup restore.
        subprocess.run(['systemctl', 'stop', 'armillarium.service'], check=False)
        print(
            'Readiness failed; service stopped and migrated data retained. Restore a matching backup into an isolated directory before selecting an older release.'
        )
        raise
    # The supervisor keeps running the pinned holder from the release it was installed with.
    holder = supervised and Path(supervised['holder']['path']).resolve()
    holderRelease = holder and next((parent for parent in holder.parents if parent.parent == PREFIX / 'releases'), None)
    retention = applyRetention(
        [f'releases/{releaseId}', previous, holderRelease and str(holderRelease), *pinnedReleases(configPath)],
        args.retainReleases,
        args.retainBackups,
    )
    print(
        json.dumps(
            {
                'installed': True,
                'directory': str(PREFIX),
                'releaseId': releaseId,
                'service': 'armillarium.service',
                'supervisor': SUPERVISOR.name if supervised else None,
                'health': health,
                'retention': retention,
            },
            indent=2,
        )
    )


if __name__ == '__main__':
    main()
