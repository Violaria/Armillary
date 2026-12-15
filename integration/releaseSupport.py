"""Verified release files and reversible local service installation primitives."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request
import uuid

PREFIX = Path('/opt/Armillarium')
SERVICE = 'armillarium.service'
# The owner key the host keeps for its own CLI and readiness checks, relative to the prefix.
OWNER_KEY = 'config/owner.key'


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def manifestAt(source):
    source = source.resolve()
    manifest = json.loads((source / 'release.json').read_text())
    if not re.fullmatch(r'[A-Za-z0-9._-]+', manifest['releaseId']):
        raise ValueError('Invalid release identity')
    for name, expected in manifest['files'].items():
        path = source / name
        if Path(name).is_absolute() or '..' in Path(name).parts or path.is_symlink():
            raise ValueError('Invalid artifact path')
        if not path.resolve().is_relative_to(source) or not path.is_file():
            raise ValueError('Artifact is not a regular release file')
        if checksum(path) != expected:
            raise ValueError(f'Artifact checksum mismatch: {name}')
    actual = {str(path.relative_to(source)) for path in source.rglob('*') if path.is_file()}
    if actual != set(manifest['files']) | {'release.json'}:
        raise ValueError('Release contains unlisted files')
    if any(path.is_symlink() for path in source.rglob('*')):
        raise ValueError('Release contains a symlink')
    return manifest


def databaseVersion(directory):
    path = directory / 'armillarium.sqlite3'
    if not path.exists():
        return 0
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as database:
        return database.execute('PRAGMA user_version').fetchone()[0]


def databaseFacts(directory, version, empty=False):
    path = directory / 'armillarium.sqlite3'
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as database:
        if database.execute('PRAGMA user_version').fetchone()[0] != version:
            raise ValueError('Database version changed')
        if database.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('Database integrity check failed')
        if database.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('Database foreign key check failed')
        counts = {
            table: database.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
            for table in ['sessions', 'runs', 'jobs', 'messages', 'events', 'configs', 'artifacts']
        }
        if empty and any(count for table, count in counts.items() if table != 'configs'):
            raise ValueError('Seed contains execution history')
        if empty:
            allowed = {
                name.lower()
                for name in (
                    'configs',
                    'recipeMembers',
                    'recipeLegacyBranches',
                    'gatewayConfigVersions',
                    'gatewayConfigHeads',
                    'gatewayConfigOperations',
                    'gatewayRouteNames',
                    'gatewayConsumers',
                    'gatewayInstances',
                    'memorySigningIdentity',
                    # The owner principal and its key reach the new service.
                    'principals',
                    'principalKeys',
                )
            }
            for (table,) in database.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ):
                quoted = '"' + table.replace('"', '""') + '"'
                # A new Protocol 3 store initializes this singleton in Baseline.sql.
                if table == 'AttentionCounter' and database.execute(
                    'SELECT Id, Sequence FROM AttentionCounter'
                ).fetchall() == [(1, 0)]:
                    continue
                if table.lower() not in allowed and database.execute(f'SELECT count(*) FROM {quoted}').fetchone()[0]:
                    raise ValueError(f'Seed contains non-configuration records in {table}')
        for table in ['runs', 'jobs']:
            active = database.execute(
                f"SELECT count(*) FROM {table} WHERE lower(state) NOT IN ('completed','failed','cancelled')"
            ).fetchone()[0]
            if active:
                raise ValueError(f'{table} has unfinished work; deployment must not interrupt it')
        tables = {name.lower() for (name,) in database.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if (
            'modelcalls' in tables
            and database.execute(
                "SELECT count(*) FROM modelCalls WHERE lower(status) IN ('queued','running')"
            ).fetchone()[0]
        ):
            raise ValueError('modelCalls has unfinished work; deployment must not interrupt it')
        agentTable = 'agent_executions' if version == 42 else 'agentExecutions'
        if database.execute(
            f"SELECT count(*) FROM {agentTable} WHERE lower(state) NOT IN ('completed','failed','cancelled')"
        ).fetchone()[0]:
            raise ValueError('Agent execution is unfinished')
        # Protocol 1.0 (schema 42) named the cron table and its live state differently.
        scheduled = (
            [('triggers', 'enabled'), ('session_crons', 'active')]
            if version == 42
            else [('triggers', 'enabled'), ('sessionCrons', 'scheduled')]
        )
        for table, state in scheduled:
            if database.execute(f'SELECT count(*) FROM {table} WHERE lower(state)=?', (state,)).fetchone()[0]:
                raise ValueError('Scheduled work must be drained before archiving')
        return counts


def seedFacts(directory, version):
    """Row counts of a configuration-only seed whose database file alone carries every record."""
    if any(path.is_symlink() for path in [directory, *directory.rglob('*')]):
        raise ValueError('Seed data cannot contain symlinks')
    journal = directory / 'armillarium.sqlite3-wal'
    if journal.exists() and journal.stat().st_size:
        raise ValueError('Seed database has uncheckpointed records; its checksum does not cover them')
    return databaseFacts(directory, version, empty=True)


def configurationsDigest(directory):
    path = directory / 'armillarium.sqlite3'
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as database:
        records = database.execute('SELECT kind,id,revision,body FROM configs ORDER BY kind,id,revision').fetchall()
    return hashlib.sha256(json.dumps(records, separators=(',', ':')).encode()).hexdigest()


def writePrivate(path, value, user):
    temporary = path.with_name('.' + path.name + '-' + uuid.uuid4().hex)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    os.chown(temporary, user.pw_uid, user.pw_gid)
    temporary.replace(path)


def ownTree(directory, user):
    for path in [directory, *directory.rglob('*')]:
        if path.is_symlink():
            raise ValueError('Data directory cannot contain symlinks')
        os.chown(path, user.pw_uid, user.pw_gid)


def installData(seed, user, prefix=PREFIX):
    """Publish a seed as the service data directory, private to the service user."""
    destination = prefix / 'data'
    shutil.copytree(seed, destination)
    for path in [destination, *destination.rglob('*')]:
        path.chmod(0o700 if path.is_dir() else 0o600)
    ownTree(destination, user)
    return destination


def switch(target, prefix=PREFIX):
    resolved = (prefix / target).resolve()
    if not resolved.is_relative_to(prefix / 'releases') or not resolved.is_dir():
        raise ValueError('Release link must stay inside the release directory')
    temporary = prefix / ('.current-' + uuid.uuid4().hex)
    temporary.symlink_to(target)
    temporary.replace(prefix / 'current')


def installFiles(source, manifest, prefix=PREFIX):
    destination = prefix / 'releases' / manifest['releaseId']
    if destination.exists():
        if manifestAt(destination) != manifest:
            raise ValueError('Installed release identity conflicts')
        return destination
    staging = prefix / 'releases' / ('.install-' + uuid.uuid4().hex)
    shutil.copytree(source, staging)
    for path in staging.rglob('*'):
        path.chmod(
            0o755
            if path.is_dir() or str(path.relative_to(staging)) in ['bin/armillarium', 'client/armillary']
            else 0o644
        )
    staging.chmod(0o755)
    staging.rename(destination)
    return destination


def service(action):
    subprocess.run(['systemctl', action, SERVICE], check=True)


def credential(config, prefix=PREFIX):
    """The file a readiness check authenticates with: the shared token a configuration of an earlier release
    names, else the owner key the host keeps beside the configuration."""
    if 'authTokenFile' in config:
        return Path(config['authTokenFile'])
    return prefix / OWNER_KEY


def health(config, protocol, attempts=60, keyFile=None):
    bind = 'Bind' if protocol == '3.0' else 'bind'
    host = config[bind].replace('0.0.0.0:', '127.0.0.1:').replace('[::]:', '[::1]:')
    # Rollback probes use the archived release's protocol major and original casing.
    legacy_major = 2 if protocol == '2.0' else 1
    path = '/Api/V3/Health' if protocol == '3.0' else f'/api/v{legacy_major}/health'
    token = (keyFile or credential(config)).read_text().strip()
    request = urllib.request.Request(
        'http://' + host + path,
        headers={'Authorization': 'Bearer ' + token, 'Armillary-Protocol': protocol},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(attempts):
        try:
            with opener.open(request, timeout=2) as response:
                result = json.load(response)
            if result.get('StorageReady') or result.get('storageReady'):
                return result
        except (OSError, ValueError):
            pass
        time.sleep(0.25)
    raise RuntimeError('Service failed readiness checks')


def restoreArchive(archive, user, prefix=PREFIX):
    record = json.loads((archive / 'deployment.json').read_text())
    if record['prefix'] != str(prefix) or not archive.resolve().is_relative_to(prefix / 'archives'):
        raise ValueError('Archive does not belong to this installation')
    oldConfig = archive / 'server.json'
    if checksum(oldConfig) != record['oldConfigSha256']:
        raise ValueError('Archived configuration checksum differs')
    # The archived manifest states which database and protocol the previous release serves.
    archived = json.loads((archive / 'release.json').read_text())
    if databaseFacts(archive / 'data', archived['databaseSchemaVersion']) != record['oldCounts']:
        raise ValueError('Archived database row counts differ')
    previous = (prefix / record['oldTarget']).resolve()
    if not previous.is_relative_to(prefix / 'releases'):
        raise ValueError('Previous release is outside this installation')
    if manifestAt(previous) != archived:
        raise ValueError('Previous release differs from the archived manifest')
    archivedClient = archive / 'armillary'
    if not archivedClient.exists():
        # An archive made while the client was installed as armillary-next.
        archivedClient = archive / 'armillary-next'
    client = Path(user.pw_dir) / '.local/bin/armillary'
    if archivedClient.exists() and client.exists() and 'armillary-cli' not in client.read_text():
        raise ValueError('Client entry is no longer managed by this installation')
    service('stop')
    abandoned = archive / ('retained-new-data-' + uuid.uuid4().hex)
    if (prefix / 'data').exists():
        (prefix / 'data').rename(abandoned)
    shutil.copytree(archive / 'data', prefix / 'data')
    ownTree(prefix / 'data', user)
    writePrivate(prefix / 'config/server.json', oldConfig.read_text(), user)
    if archivedClient.exists():
        writePrivate(client, archivedClient.read_text(), user)
        client.chmod(0o755)
    switch(record['oldTarget'], prefix)
    service('start')
    ready = health(json.loads(oldConfig.read_text()), archived['protocolVersion'])
    return {'restored': True, 'oldTarget': record['oldTarget'], 'retainedNewData': str(abandoned), 'health': ready}
