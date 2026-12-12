#!/usr/bin/env python3
"""Regression checks for release integrity, configuration-only seeds and archived baselines."""

import json
import os
from pathlib import Path
import pwd
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deployBaseline import archiveName
from releaseSupport import checksum, credential, databaseFacts, installData, manifestAt, restoreArchive, seedFacts
from package import schemaVersion, verifyKernel

ROOT = Path(__file__).resolve().parents[1]
SERVED_TABLES = ['sessions', 'runs', 'jobs', 'messages', 'events', 'configs', 'artifacts']


class ReleaseChecks(unittest.TestCase):
    def testShortClientCommandFollowsTheInstalledLauncher(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / 'client/armillary'
            binary.parent.mkdir()
            commands = root / '.local/bin'
            environment = {**os.environ, 'HOME': directory}
            install = [sys.executable, ROOT / 'integration/installClient.py', '--release', root]
            for version in ['first', 'first', 'second']:
                binary.write_text(f'#!/bin/sh\necho "{version} $#" "$1"\nexit 7\n')
                manifest = {'releaseId': version, 'files': {'client/armillary': checksum(binary)}}
                (root / 'release.json').write_text(json.dumps(manifest))
                subprocess.run(install, env=environment, check=True, capture_output=True)
                for name in ['armillary', 'arml']:
                    result = subprocess.run([commands / name, 'two words'], capture_output=True, text=True)
                    self.assertEqual((result.returncode, result.stdout), (7, f'{version} 1 two words\n'))
            short = commands / 'arml'
            self.assertEqual(short.readlink(), Path('armillary'))
            short.unlink()
            short.symlink_to('missing')
            for dangling in [True, False]:
                if not dangling:
                    short.unlink()
                    short.write_text('user command')
                manifest['releaseId'] = 'conflict'
                (root / 'release.json').write_text(json.dumps(manifest))
                result = subprocess.run(install, env=environment, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Existing arml command is unrelated', result.stderr)
                self.assertFalse((root / '.local/lib/armillary-cli/conflict').exists())
                if dangling:
                    self.assertEqual(short.readlink(), Path('missing'))
                else:
                    self.assertEqual(short.read_text(), 'user command')

    def testInstallerAcceptsCurrentSchemaAndPreservesHolderExecution(self):
        import install

        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory)
            source = prefix / 'source'
            (source / 'bin').mkdir(parents=True)
            (source / 'client').mkdir()
            for name in ['bin/armillarium', 'bin/armillaryPty', 'client/armillary']:
                (source / name).write_bytes(b'#!/bin/sh\nexit 0\n')
            (source / 'notice').write_text('Notice')
            manifest = {
                'releaseId': '0.1.0-terminal',
                'protocolVersion': '3.0',
                'databaseSchemaVersion': schemaVersion(ROOT / 'src/Server'),
                'files': {str(p.relative_to(source)): checksum(p) for p in source.rglob('*') if p.is_file()},
            }
            (source / 'release.json').write_text(json.dumps(manifest))
            self.assertEqual(install.readManifest(source), manifest)
            previousMask = os.umask(0o077)
            try:
                with patch.object(install, 'PREFIX', prefix):
                    install.createDirectories(pwd.getpwuid(os.getuid()))
                    install.copyRelease(source, manifest)
            finally:
                os.umask(previousMask)
            for directory in [prefix, prefix / 'releases']:
                self.assertEqual(directory.stat().st_mode & 0o777, 0o755)
            for directory in ['config', 'data', 'backups']:
                self.assertEqual((prefix / directory).stat().st_mode & 0o777, 0o700)
            target = prefix / 'releases' / manifest['releaseId']
            for name in ['bin/armillarium', 'bin/armillaryPty', 'client/armillary']:
                self.assertEqual((target / name).stat().st_mode & 0o777, 0o755)
            self.assertEqual((target / 'notice').stat().st_mode & 0o777, 0o644)
            self.assertEqual((target / 'release.json').stat().st_mode & 0o777, 0o644)
            for directory in [target, target / 'bin', target / 'client']:
                self.assertEqual(directory.stat().st_mode & 0o777, 0o755)
            manifest['databaseSchemaVersion'] += 1
            (source / 'release.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(SystemExit, 'Unsupported release contract'):
                install.readManifest(source)

    def testSupervisedTerminalsInstallTheSupervisorBeforeTheHost(self):
        import install

        user = pwd.getpwuid(os.getuid())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / 'server.json'
            holder = {'Path': '/opt/Armillarium/releases/0.1.0-a/bin/armillaryPty', 'Sha256': 'a' * 64}
            config.write_text(
                json.dumps({'DataDir': '/opt/Armillarium/data', 'Jobs': {'Terminal': {'Holder': holder}}})
            )
            self.assertIsNone(install.supervision(config))
            config.write_text(
                json.dumps(
                    {'DataDir': '/opt/Armillarium/data', 'Jobs': {'Terminal': {'Holder': holder, 'Supervised': True}}}
                )
            )
            supervised = install.supervision(config)
            self.assertEqual(supervised['root'], '/opt/Armillarium/data/terminals')
            calls = []

            def record(command, **_):
                calls.append(command)
                return SimpleNamespace(stdout='0\n')

            with (
                patch.object(install, 'UNIT', root / 'armillarium.service'),
                patch.object(install, 'SUPERVISOR', root / 'armillarium-terminals.service'),
                patch.object(install, 'ENTRY', root / 'entry'),
                patch('install.subprocess.run', side_effect=record),
            ):
                install.installUnit(user, supervised)
                main = (root / 'armillarium.service').read_text()
                self.assertIn('Wants=armillarium-terminals.service\nAfter=armillarium-terminals.service', main)
                unit = (root / 'armillarium-terminals.service').read_text()
                self.assertIn(f'ExecStart={holder["Path"]} supervise --root /opt/Armillarium/data/terminals', unit)
                self.assertIn('KillMode=control-group', unit)
                # Not running: the Host is stopped before the supervisor starts.
                self.assertTrue(install.startSupervisor(supervised))
                restart = calls.index(['systemctl', 'restart', 'armillarium-terminals.service'])
                self.assertLess(calls.index(['systemctl', 'stop', 'armillarium.service']), restart)
                # Same unit and pinned holder: running terminals are left alone.
                install.installUnit(user, supervised)
                self.assertFalse(supervised['unitChanged'])
                calls.clear()
                with patch.object(install, 'supervisorCurrent', return_value=True):
                    self.assertFalse(install.startSupervisor(supervised))
                self.assertNotIn(['systemctl', 'restart', 'armillarium-terminals.service'], calls)
                self.assertNotIn(['systemctl', 'stop', 'armillarium.service'], calls)
                # A changed holder replaces the supervisor with the Host stopped.
                with patch.object(install, 'supervisorCurrent', return_value=False):
                    self.assertTrue(install.startSupervisor(supervised))
                self.assertIn(['systemctl', 'restart', 'armillarium-terminals.service'], calls)
                # Supervision turned off: the supervisor is disabled and its unit removed.
                calls.clear()
                install.installUnit(user, None)
                self.assertNotIn('armillarium-terminals', (root / 'armillarium.service').read_text())
                self.assertFalse((root / 'armillarium-terminals.service').exists())
                self.assertIn(['systemctl', 'disable', '--now', 'armillarium-terminals.service'], calls)
            (root / 'armillarium-terminals.service').write_text('[Service]\nExecStart=/usr/bin/other\n')
            with (
                patch.object(install, 'UNIT', root / 'missing.service'),
                patch.object(install, 'SUPERVISOR', root / 'armillarium-terminals.service'),
                self.assertRaisesRegex(SystemExit, 'unrelated service unit'),
            ):
                install.refuseForeignInstallation()

    def testVerifiedManifestRejectsTamperingAndUnlistedFiles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / 'armillarium'
            artifact.write_bytes(b'verified binary')
            manifest = {'releaseId': '0.1.0-test', 'files': {'armillarium': checksum(artifact)}}
            (root / 'release.json').write_text(json.dumps(manifest))
            self.assertEqual(manifestAt(root), manifest)
            artifact.write_bytes(b'replaced binary')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                manifestAt(root)
            artifact.write_bytes(b'verified binary')
            (root / 'extra').write_bytes(b'unlisted')
            with self.assertRaisesRegex(ValueError, 'unlisted'):
                manifestAt(root)

    def testManifestRejectsPathsAndSymlinksOutsideRelease(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'release'
            root.mkdir()
            external = root.parent / 'external'
            external.write_bytes(b'not a release artifact')
            for name in ['../external', str(external)]:
                manifest = {'releaseId': '0.1.0-test', 'files': {name: checksum(external)}}
                (root / 'release.json').write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, 'artifact path'):
                    manifestAt(root)
            (root / 'linked').symlink_to(external)
            (root / 'release.json').write_text(
                json.dumps({'releaseId': '0.1.0-test', 'files': {'linked': checksum(external)}})
            )
            with self.assertRaisesRegex(ValueError, 'artifact path'):
                manifestAt(root)

    def testSeedRejectsHistoricalSessionsAndHiddenAccountingRecords(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = sqlite3.connect(root / 'armillarium.sqlite3')
            schema = ROOT / 'src/Server/core/store/schema/Baseline.sql'
            database.executescript(schema.read_text())
            database.execute('PRAGMA user_version=36')
            database.commit()
            self.assertEqual(seedFacts(root, 36)['sessions'], 0)
            database.execute('UPDATE AttentionCounter SET Sequence=1')
            database.commit()
            with self.assertRaisesRegex(ValueError, 'non-configuration'):
                seedFacts(root, 36)
            database.execute('UPDATE AttentionCounter SET Sequence=0')
            # The owner principal and its key belong to a seed.
            database.execute("INSERT INTO principals(id,name,status,access) VALUES('owner','Owner','Active','{}')")
            database.execute(
                "INSERT INTO principalKeys(keyId,principalId,name,verifier,access) VALUES('k','owner','host','v','{}')"
            )
            database.commit()
            self.assertEqual(seedFacts(root, 36)['sessions'], 0)
            database.execute(
                'INSERT INTO modelCalls(id,principalId,idemKey,requestHash,model,request,status,target)'
                " VALUES('call','owner','k','d','pool','{}','Completed','{}')"
            )
            database.commit()
            with self.assertRaisesRegex(ValueError, 'non-configuration'):
                seedFacts(root, 36)
            database.execute('DELETE FROM modelCalls')
            database.commit()
            database.execute("INSERT INTO sessions(id,state,workspaceId,snapshot) VALUES('old','closed','work','{}')")
            database.commit()
            with self.assertRaisesRegex(ValueError, 'execution history'):
                seedFacts(root, 36)
            database.execute('DELETE FROM sessions')
            database.execute("INSERT INTO gatewayHealth(instanceId,body) VALUES('old','{}')")
            database.commit()
            with self.assertRaisesRegex(ValueError, 'non-configuration'):
                seedFacts(root, 36)
            database.execute('DELETE FROM gatewayHealth')
            database.commit()
            database.close()
            self.assertEqual(seedFacts(root, 36)['configs'], 0)
            (root / 'armillarium.sqlite3-wal').write_bytes(b'records outside the database file')
            with self.assertRaisesRegex(ValueError, 'uncheckpointed'):
                seedFacts(root, 36)
            (root / 'armillarium.sqlite3-wal').unlink()
            (root / 'linked').symlink_to(root / 'armillarium.sqlite3')
            with self.assertRaisesRegex(ValueError, 'symlinks'):
                seedFacts(root, 36)

    def testArchivedBaselineRefusesScheduledWork(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with sqlite3.connect(root / 'armillarium.sqlite3') as database:
                for table in SERVED_TABLES + ['agentExecutions', 'triggers', 'sessionCrons']:
                    database.execute(f'CREATE TABLE {table}(state TEXT)')
                database.execute('PRAGMA user_version=2')
            self.assertEqual(databaseFacts(root, 2)['sessions'], 0)
            with sqlite3.connect(root / 'armillarium.sqlite3') as database:
                database.execute("INSERT INTO sessionCrons VALUES('scheduled')")
            with self.assertRaisesRegex(ValueError, 'Scheduled work'):
                databaseFacts(root, 2)

    def testSeedBecomesPrivateServiceData(self):
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory)
            seed = prefix / 'seed'
            (seed / 'credentials').mkdir(parents=True)
            (seed / 'armillarium.sqlite3').write_bytes(b'seed')
            (seed / 'credentials/credentials.sqlite3').write_bytes(b'vault')
            seed.chmod(0o755)
            (seed / 'armillarium.sqlite3').chmod(0o644)
            owner = pwd.getpwuid(os.getuid())
            data = installData(seed, owner, prefix)
            self.assertEqual(data, prefix / 'data')
            modes = {str(path.relative_to(prefix)): path.stat().st_mode & 0o777 for path in [data, *data.rglob('*')]}
            self.assertEqual(
                modes,
                {
                    'data': 0o700,
                    'data/credentials': 0o700,
                    'data/armillarium.sqlite3': 0o600,
                    'data/credentials/credentials.sqlite3': 0o600,
                },
            )
            self.assertEqual((seed / 'armillarium.sqlite3').stat().st_mode & 0o777, 0o644)
            with self.assertRaises(FileExistsError):
                installData(seed, owner, prefix)
            self.assertEqual(
                archiveName('20261112T000000Z', 2, {'releaseId': '0.1.0-new'}), '20261112T000000Z-schema2-0.1.0-new'
            )

    def testArchivedBaselineRefusesUnfinishedModelCalls(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with sqlite3.connect(root / 'armillarium.sqlite3') as database:
                for table in SERVED_TABLES + ['agentExecutions', 'triggers', 'sessionCrons']:
                    database.execute(f'CREATE TABLE {table}(state TEXT)')
                database.execute('CREATE TABLE modelCalls(status TEXT)')
                database.execute("INSERT INTO modelCalls VALUES('completed')")
                database.execute('PRAGMA user_version=4')
            self.assertEqual(databaseFacts(root, 4)['sessions'], 0)
            with sqlite3.connect(root / 'armillarium.sqlite3') as database:
                database.execute("INSERT INTO modelCalls VALUES('running')")
            with self.assertRaisesRegex(ValueError, 'modelCalls has unfinished work'):
                databaseFacts(root, 4)

    def testReadinessUsesTheTokenOfAnEarlierConfigurationElseTheOwnerKey(self):
        prefix = Path('/srv/armillarium')
        self.assertEqual(credential({'authTokenFile': '/old/auth.token'}, prefix), Path('/old/auth.token'))
        self.assertEqual(credential({'browserKeyFile': '/x/browser.key'}, prefix), prefix / 'config/owner.key')

    def testKernelExportMustMatchBothConsumersAndSource(self):
        with tempfile.TemporaryDirectory() as directory:
            repositories = {name: Path(directory) / name for name in ('Kernel', 'Server', 'Client')}
            source = repositories['Kernel'] / 'src/lib.rs'
            source.parent.mkdir(parents=True)
            source.write_text('pub mod Dispatch;')
            files = {'src/lib.rs': checksum(source), 'Cargo.toml': 'adapted'}
            for name in ('Server', 'Client'):
                artifact = repositories[name] / 'vendor/armillaryKernel/provenance.json'
                artifact.parent.mkdir(parents=True)
                artifact.write_text(json.dumps({'files': files}))
            verifyKernel(repositories)
            files['Cargo.toml'] = 'different'
            client = repositories['Client'] / 'vendor/armillaryKernel/provenance.json'
            client.write_text(json.dumps({'files': files}))
            with self.assertRaisesRegex(ValueError, 'different Kernel artifacts'):
                verifyKernel(repositories)
            source.write_text('pub mod Limits;')
            with self.assertRaisesRegex(ValueError, 'Kernel sources differ'):
                verifyKernel(repositories)

    def testMixedMigrationTableRejectsGapsAndUnknownVersions(self):
        with tempfile.TemporaryDirectory() as directory:
            server = Path(directory)
            table = server / 'core/store/src/lib.rs'
            table.parent.mkdir(parents=True)
            for version in ('38', '39', 'Next'):
                table.write_text(
                    'const Baseline: i64 = 36;\nconst Migrations: &[(i64, SchemaStep)] = &[\n'
                    '(37, SchemaStep::Script("sql")),\n'
                    f'({version}, SchemaStep::DeviceNames),\n];'
                )
                if version == '38':
                    self.assertEqual(schemaVersion(server), 38)
                else:
                    with self.assertRaises(ValueError):
                        schemaVersion(server)

    def testDatabaseVersionAndServerMigrationTableAreAuthoritative(self):
        from install import DATABASE_SCHEMA_VERSIONS

        self.assertEqual(list(DATABASE_SCHEMA_VERSIONS), list(range(36, schemaVersion(ROOT / 'src/Server') + 1)))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = sqlite3.connect(root / 'armillarium.sqlite3')
            database.execute('PRAGMA user_version=42')
            database.close()
            with self.assertRaisesRegex(ValueError, 'version changed'):
                databaseFacts(root, 2, empty=True)

    def testRollbackRestoresMatchingFilesAndRetainsNewData(self):
        baselines = [
            (42, '1.0', ['agent_executions', 'triggers', 'session_crons']),
            (2, '2.0', ['agentExecutions', 'triggers', 'sessionCrons']),
        ]
        for schema, protocol, tables in baselines:
            # An archive made before the single entry holds the launcher as armillary-next.
            for archived in ['armillary', 'armillary-next']:
                with self.subTest(schema=schema, archived=archived), tempfile.TemporaryDirectory() as directory:
                    self.rollBack(Path(directory), schema, protocol, tables, archived)

    def rollBack(self, prefix, schema, protocol, tables, archived):
        archive = prefix / 'archives/baseline'
        for path in ['archives/baseline/data', 'releases/old', 'releases/new', 'data', 'config', 'home/.local/bin']:
            (prefix / path).mkdir(parents=True)
        old = prefix / 'releases/old'
        (old / 'server').write_bytes(b'old program')
        manifest = {
            'releaseId': 'old',
            'protocolVersion': protocol,
            'databaseSchemaVersion': schema,
            'files': {'server': checksum(old / 'server')},
        }
        (old / 'release.json').write_text(json.dumps(manifest))
        (archive / 'release.json').write_text(json.dumps(manifest))
        (prefix / 'current').symlink_to('releases/new')
        (archive / 'server.json').write_text('{"version": "old"}')
        (archive / archived).write_text('# armillary-cli old\n')
        client = prefix / 'home/.local/bin/armillary'
        client.write_text('# user replacement\n')
        (prefix / 'config/server.json').write_text('{"version": "new"}')
        (prefix / 'data/new-result').write_text('retained execution')
        with sqlite3.connect(archive / 'data/armillarium.sqlite3') as database:
            for table in SERVED_TABLES + tables:
                database.execute(f'CREATE TABLE {table}(state TEXT)')
            database.execute("INSERT INTO sessions VALUES('closed')")
            database.execute(f'PRAGMA user_version={schema}')
        counts = databaseFacts(archive / 'data', schema)
        record = {
            'prefix': str(prefix),
            'oldTarget': 'releases/old',
            'oldConfigSha256': checksum(archive / 'server.json'),
            'oldCounts': counts,
        }
        (archive / 'deployment.json').write_text(json.dumps(record))
        owner = pwd.getpwuid(os.getuid())
        user = SimpleNamespace(pw_dir=str(prefix / 'home'), pw_uid=owner.pw_uid, pw_gid=owner.pw_gid)
        with (
            patch('releaseSupport.service') as service,
            patch('releaseSupport.health', return_value={'storageReady': True}) as health,
        ):
            with self.assertRaisesRegex(ValueError, 'no longer managed'):
                restoreArchive(archive, user, prefix)
            service.assert_not_called()
            self.assertTrue((prefix / 'data/new-result').exists())
            client.write_text('# armillary-cli new\n')
            (archive / 'release.json').write_text(json.dumps({**manifest, 'releaseId': 'other'}))
            with self.assertRaisesRegex(ValueError, 'archived manifest'):
                restoreArchive(archive, user, prefix)
            service.assert_not_called()
            (archive / 'release.json').write_text(json.dumps(manifest))
            result = restoreArchive(archive, user, prefix)
            self.assertEqual([call.args for call in service.call_args_list], [('stop',), ('start',)])
            self.assertEqual(health.call_args.args, ({'version': 'old'}, protocol))
        self.assertEqual((prefix / 'current').resolve(), old)
        self.assertEqual(databaseFacts(prefix / 'data', schema), counts)
        self.assertEqual((prefix / 'config/server.json').read_bytes(), (archive / 'server.json').read_bytes())
        self.assertEqual(client.read_bytes(), (archive / archived).read_bytes())
        self.assertEqual((Path(result['retainedNewData']) / 'new-result').read_text(), 'retained execution')
        self.assertEqual(databaseFacts(archive / 'data', schema), counts)


if __name__ == '__main__':
    unittest.main()
