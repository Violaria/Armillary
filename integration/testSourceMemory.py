#!/usr/bin/env python3
"""Exercise compiled Hosts, embedded indexes and original evidence in isolated data.

--models uses the explicitly configured localhost Infinity/vLLM capabilities in
the example catalog. No production Sessions, data or configuration are changed.
The handwritten fixture is a regression sample, not a general RAG benchmark.
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import serverKey
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PLAN = dict(
    lexicalCandidates=24,
    denseCandidates=0,
    resultLimit=3,
    rankConstant=60,
    lexicalWeight=1,
    denseWeight=0,
    vectorFailure='error',
    rerankFailure='error',
    rerankCandidates=0,
    expandParent=True,
    neighborChunks=0,
    maxEvidenceBytes=8192,
)


class Host:
    def __init__(self, root, server, cli):
        self.root, self.server, self.cli = root, server.resolve(), cli.resolve()
        self.data = root / 'data'
        self.work = root / 'work'
        self.work.mkdir()
        self.token_file = root / 'token'
        self.config = root / 'server.json'
        self.env = {
            **os.environ,
            'NO_PROXY': 'localhost,127.0.0.1',
            'no_proxy': 'localhost,127.0.0.1',
            'XDG_CONFIG_HOME': str(root / 'config'),
            'XDG_STATE_HOME': str(root / 'state'),
        }
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.process = None
        self.log = (root / 'server.log').open('a')
        try:
            self.start()
            self.authority = self.api('/Api/V3/Meta')['ServerInstanceId']
        except BaseException:
            # The caller holds no Host to stop when construction fails after the process started.
            self.stop(kill=True)
            self.log.close()
            raise

    def start(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.url = f'http://127.0.0.1:{port}'
        self.config.write_text(
            json.dumps(
                dict(
                    Bind=f'127.0.0.1:{port}',
                    AllowLan=False,
                    DataDir=str(self.data),
                    BrowserKeyFile=str(self.root / 'browser.key'),
                    AllowedOrigins=[],
                    Workspaces={'work': str(self.work)},
                )
            )
        )
        self.config.chmod(0o600)
        serverKey.issue(self.server, self.config, self.token_file)
        self.token = self.token_file.read_text().strip()
        self.process = subprocess.Popen(
            [str(self.server), 'serve', '--config', str(self.config)], env=self.env, stdout=self.log, stderr=self.log
        )
        self.wait(lambda: self.api('/Api/V3/Health')['StorageReady'], timeout=30, tolerate_connection=True)

    def stop(self, kill=False):
        if self.process and self.process.poll() is None:
            self.process.kill() if kill else self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def api(self, path, body=None, headers=None):
        request = urllib.request.Request(
            self.url + path,
            data=None if body is None else json.dumps(body, ensure_ascii=False).encode(),
            headers={
                'Authorization': 'Bearer ' + self.token,
                'Armillary-Protocol': '3.0',
                'Content-Type': 'application/json',
                **(headers or {}),
            },
        )
        try:
            with self.http.open(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            # Return only protocol diagnostics; never headers or credentials.
            raise AssertionError(f'{path}: {e.code} {e.read().decode()}') from None

    @staticmethod
    def wait(predicate, timeout=120, tolerate_connection=False):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                value = predicate()
                if value:
                    return value
            except (urllib.error.URLError, ConnectionError):
                if not tolerate_connection:
                    raise
            time.sleep(0.04)
        raise AssertionError('Timed out waiting for accepted work')

    def publish(self, kind, body):
        return self.api('/Api/V3/Config/' + kind[0].upper() + kind[1:], body, {'If-Match': str(body['revision'] - 1)})

    def archive(self, id, **limits):
        self.publish(
            'memoryArchives',
            dict(
                id=id,
                revision=1,
                identity={'authority': self.authority, 'spaceId': id},
                scope={'kind': 'project', 'key': id},
                workspaceIds=['work'],
                **dict(dict(maxSourceBytes=4096, maxTotalBytes=1048576, maxVersions=2000), **limits),
            ),
        )

    def memory(self, archive, operation, **extra):
        return self.api(
            '/Api/V3/Memory/' + '/'.join(part.capitalize() for part in operation.split('/')),
            dict(archive={'id': archive, 'revision': 1}, workspaceId='work', **extra),
        )

    def import_text(self, archive, id, text):
        return self.memory(
            archive,
            'sources/import',
            source=dict(
                operationId='import-' + id,
                sourceId=id,
                expectedRevision=0,
                actor='user',
                provenance={'kind': 'document', 'recordId': id},
                mediaType='text/plain',
                content=text,
            ),
        )

    def build(self, archive, operation, embedding=None):
        spec = dict(operationId=operation, chunking=dict(maxBytes=1024, overlapBytes=64, maxChunks=1024))
        if embedding:
            spec['embedding'] = embedding
        return self.memory(archive, 'indexes/rebuild', rebuild=spec)

    def built(self, archive, generation=None):
        def ready():
            value = self.memory(archive, 'indexes/list')
            if generation:
                item = next(i for i in value['items'] if i['id'] == generation)
                assert item['state'] != 'failed', item
            return (
                value
                if value.get('publishedId')
                and any(
                    i['id'] == value['publishedId'] and i['watermark'] == value['sourceWatermark']
                    for i in value['items']
                )
                else None
            )

        return self.wait(ready, timeout=240)

    def recall(self, archive, query, plan, operation):
        submitted = self.memory(archive, 'queries/recall', recall=dict(operationId=operation, query=query, plan=plan))

        def ready():
            value = self.memory(archive, 'queries/status', queryId=submitted['id'])
            assert value['state'] not in ('failed', 'cancelled'), value
            return value if value['state'] == 'ready' else None

        self.wait(ready)
        return self.memory(archive, 'queries/page', page=dict(queryId=submitted['id'], offset=0, limit=3))

    def command(self, binary, *args, clean=False):
        env = (
            self.env
            if not clean
            else {
                'PATH': '/usr/bin:/bin',
                'LANG': 'C.UTF-8',
                'NO_PROXY': 'localhost,127.0.0.1',
                'XDG_CONFIG_HOME': str(self.root / 'isolated-config'),
                'XDG_STATE_HOME': str(self.root / 'isolated-state'),
            }
        )
        result = subprocess.run([str(binary), *args], env=env, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr
        return result.stdout


def evaluate(host, fixture, models):
    host.archive('corpus')
    versions = {s['id']: host.import_text('corpus', s['id'], s['text']) for s in fixture['sources']}
    if models:
        catalog = json.loads((ROOT / 'integration/examples/capabilities/catalog.json').read_text())
        for entry in catalog:
            if entry['body']['id'] in (
                'text.embedding',
                'text.rerank',
                'infinityLocal',
                'rerankLocal',
                'embed',
                'rerank',
            ):
                host.publish(entry['kind'], entry['body'])
    embedding = dict(binding={'id': 'embed', 'revision': 1}, dimensions=1024) if models else None
    host.build('corpus', 'corpus-build', embedding)
    host.built('corpus')
    profiles = {'lexical': PLAN}
    if models:
        profiles['hybrid'] = dict(PLAN, denseCandidates=24, denseWeight=1)
        profiles['reranked'] = dict(profiles['hybrid'], rerank={'id': 'rerank', 'revision': 1}, rerankCandidates=24)
    measurements = {}
    frozen = None
    for name, plan in profiles.items():
        rows = []
        for q in fixture['queries']:
            start = time.monotonic()
            page = host.recall('corpus', q['query'], plan, name + '-' + q['id'])
            ids = [i['citation']['source']['sourceId'] for i in page['items']]
            for item in page['items']:
                source = next(s for s in fixture['sources'] if s['id'] == item['citation']['source']['sourceId'])
                r = item['citation']['range']
                original = source['text'].encode()[r['start'] : r['end']].decode()
                assert item['content'] == original
            rows.append(
                dict(
                    q,
                    returned=ids,
                    # An unanswerable question is answered by returning nothing.
                    hitAt1=ids[:1] == ([q['source']] if q['source'] else []),
                    hitAt3=q['source'] in ids if q['source'] else not ids,
                    seconds=round(time.monotonic() - start, 3),
                )
            )
            if name == 'lexical' and q['id'] == 'q01':
                frozen = page
                assert host.recall('corpus', q['query'], plan, name + '-' + q['id']) == page
        answerable = [r for r in rows if r['source']]
        measurements[name] = dict(
            count=len(rows),
            answerable=dict(
                count=len(answerable),
                hitAt1=sum(r['hitAt1'] for r in answerable),
                hitAt3=sum(r['hitAt3'] for r in answerable),
            ),
            unanswerable=dict(
                count=len(rows) - len(answerable),
                returnedNothing=sum(not r['returned'] for r in rows if not r['source']),
            ),
            hitAt1=sum(r['hitAt1'] for r in rows),
            hitAt3=sum(r['hitAt3'] for r in rows),
            misses=[r for r in rows if not r['hitAt3']],
            rows=rows,
        )
    assert frozen and frozen['items'], 'The exact numeric regression must retrieve an original'
    return measurements, versions, frozen


def resilience(host, frozen):
    host.archive('load', maxSourceBytes=8192)
    start = time.monotonic()
    for n in range(256):
        host.import_text('load', f'doc-{n:04}', f'Load identifier KX{n:06}. ' + ('Immutable observation. ' * 90))
    ingest_seconds = time.monotonic() - start
    build = host.build('load', 'interrupted-build')

    def preparing():
        value = host.memory('load', 'indexes/list')
        item = next(i for i in value['items'] if i['id'] == build['id'])
        assert item['state'] != 'ready', 'Crash window missed; increase the corpus instead of claiming interruption'
        return item if item['state'] == 'running' and item['preparedSources'] > 0 else None

    checkpoint = host.wait(preparing)
    host.stop(kill=True)
    host.start()
    # Deletion while the recovered generation is still being prepared must fence late batches.
    deleted = host.memory(
        'load', 'sources/delete', source=dict(operationId='race-delete', sourceId='doc-0000', expectedRevision=1)
    )
    assert deleted['state'] == 'deleted'
    final = host.built('load')
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as workers:
        pages = list(workers.map(lambda n: host.recall('load', f'KX{n:06}', PLAN, f'parallel-{n}'), range(1, 17)))
    assert all(p['items'] for p in pages)
    erased = host.recall('load', 'KX000000', PLAN, 'after-delete')
    assert not erased['items']
    host.archive('quota', maxSourceBytes=512, maxTotalBytes=1024, maxVersions=4)
    host.import_text('quota', 'one', 'a' * 400)
    host.import_text('quota', 'two', 'b' * 400)
    rejections = []
    for id, text in [('oversize', 'c' * 513), ('total', 'd' * 400)]:
        try:
            host.import_text('quota', id, text)
        except AssertionError as e:
            rejections.append(str(e))
        else:
            raise AssertionError('Archive quota did not bound accepted data')
    # Completed query pages are independent of the derived index and model servers.
    backup = host.root / 'backup'
    host.command(host.server, 'backup', '--config', str(host.config), '--destination', str(backup))
    host.stop()
    restored = host.root / 'restored'
    host.command(host.server, 'restore', '--backup', str(backup), '--destination', str(restored), clean=True)
    assert not (restored / 'memory-index').exists(), 'Backup unexpectedly depends on copied derived indexes'
    host.data = restored
    host.start()
    destination = ['--server', host.url, '--key-file', str(host.token_file)]
    request = dict(
        archive={'id': 'corpus', 'revision': 1},
        workspaceId='work',
        page=dict(queryId=frozen['receipt']['id'], offset=0, limit=3),
    )
    body = host.root / 'page.json'
    body.write_text(json.dumps(request))
    restored_page = json.loads(
        host.command(
            host.cli, *destination, '--json', 'memory', 'call', 'queries/page', '--file', str(body), clean=True
        )
    )
    assert restored_page == frozen
    # Rebuild a lexical index solely from restored originals in the restored service.
    body.write_text(
        json.dumps(dict(operationId='offline-build', chunking=dict(maxBytes=1024, overlapBytes=64, maxChunks=1024)))
    )
    host.command(
        host.cli,
        *destination,
        '--json',
        'memory',
        'rebuild',
        '--archive',
        'corpus',
        '--workspace',
        'work',
        '--file',
        str(body),
        clean=True,
    )
    host.built('corpus')
    found = json.loads(
        host.command(
            host.cli,
            *destination,
            '--json',
            'memory',
            'search',
            '--archive',
            'corpus',
            '--workspace',
            'work',
            '--query',
            '43127',
            '--key',
            'restored-search',
            clean=True,
        )
    )
    assert '43127' in json.dumps(found, ensure_ascii=False)
    return dict(
        sources=256,
        ingestSeconds=round(ingest_seconds, 3),
        crashCheckpoint=checkpoint,
        published=final['publishedId'],
        parallelQueries=16,
        deletedOriginalNotReturned=True,
        quotaRejections=rejections,
        originalBackedRestore=True,
        restoredFrozenPageParity=True,
        lexicalRebuildWithCleanEnvironment=True,
        networkNamespaceIsolation=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serverBinary', type=Path, required=True)
    parser.add_argument('--clientBinary', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--models', action='store_true')
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    fixture_path = ROOT / 'integration/fixtures/sourceMemoryRecall.json'
    fixture = json.loads(fixture_path.read_text())
    report = dict(
        fixtureSha256=hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
        serverSha256=hashlib.sha256(args.serverBinary.read_bytes()).hexdigest(),
        clientSha256=hashlib.sha256(args.clientBinary.read_bytes()).hexdigest(),
        realModels=args.models,
        summaryDisabled=True,
        memoryWriteDisabled=True,
    )
    with tempfile.TemporaryDirectory(prefix='memory-evaluation-', dir=args.evidence) as temp:
        host = Host(Path(temp), args.serverBinary, args.clientBinary)
        try:
            report['recall'], _, frozen = evaluate(host, fixture, args.models)
            (args.evidence / 'source-memory-evaluation.json').write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + '\n'
            )
            report['resilience'] = resilience(host, frozen)
        finally:
            host.stop()
            host.log.close()
            shutil.copy2(Path(temp) / 'server.log', args.evidence / 'source-memory-evaluation-server.log')
    (args.evidence / 'source-memory-evaluation.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    )
    print(
        json.dumps(
            {
                name: {k: v for k, v in result.items() if k not in ('rows', 'misses')}
                for name, result in report['recall'].items()
            }
        )
    )


if __name__ == '__main__':
    main()
