#!/usr/bin/env python3
"""Accept real configured local models through both Hosts in disposable data.

Reads only selected catalog definitions and their credential references from the
source Host. It never writes its data, Sessions, triggers or configuration.
Cloud credentials are not discovered outside the explicitly supplied Host.
"""

import argparse
import json
import os
from pathlib import Path
import serverKey
import socket
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
from urllib.parse import urlparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sourceConfig', type=Path, required=True)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--serverBinary', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--brain', default='esmeralda')
    parser.add_argument('--embedding', default='embed')
    parser.add_argument('--rerank', default='rerank')
    parser.add_argument('--dimensions', type=int, default=1024)
    parser.add_argument(
        '--nativeVllm',
        action='store_true',
        help='Opt into vLLM and verify a real Read tool round-trip; production configuration is unchanged',
    )
    parser.add_argument(
        '--nativeVllmCandidates',
        action='store_true',
        help='Require native vLLM and verify two candidates, explicit index selection and aggregate budgets through both Hosts',
    )
    parser.add_argument(
        '--ollamaProbe',
        help='Explicit local Ollama endpoint for a read-only native model-list probe from the persistent HTTP Host; no chat inference or model download',
    )
    args = parser.parse_args()
    if args.nativeVllmCandidates and not args.nativeVllm:
        parser.error('--nativeVllmCandidates requires --nativeVllm')
    if args.ollamaProbe:
        assert urlparse(args.ollamaProbe).hostname in ('127.0.0.1', 'localhost', '::1'), (
            'Ollama acceptance is local only'
        )
    args.evidence.mkdir(parents=True, exist_ok=True)
    machine = json.loads(args.sourceConfig.read_text())
    source = Path(machine['dataDir']) / 'armillarium.sqlite3'
    with sqlite3.connect(f'file:{source}?mode=ro', uri=True) as db:

        def history(kind, id):
            rows = [
                json.loads(r[0])
                for r in db.execute('select body from configs where kind=? and id=? order by revision', (kind, id))
            ]
            assert rows, f'Missing configured {kind}/{id}'
            return rows

        selected = [
            ('bindings', history('bindings', args.brain)),
            ('capabilityBindings', history('capabilityBindings', args.embedding)),
            ('capabilityBindings', history('capabilityBindings', args.rerank)),
        ]
        dependencies = {}
        for _, versions in selected:
            for binding in versions:
                for key, kind in [('instance', 'instances'), ('capability', 'capabilities')]:
                    if key in binding:
                        id = binding[key]['id']
                        dependencies[(kind, id)] = history(kind, id)
        all_instances = [json.loads(r[0]) for r in db.execute("select body from configs where kind='instances'")]
    instances = [v for (kind, _), versions in dependencies.items() if kind == 'instances' for v in versions]
    assert all(urlparse(v['endpoint']).hostname in ('127.0.0.1', 'localhost', '::1') for v in instances), (
        'This harness accepts explicitly local instances only'
    )
    assert len({v['endpoint'] for v in instances}) >= 2, 'At least two actual endpoints are required'
    references = {v.get('secretRef') for v in instances} - {None}
    assert not any(v.startswith('managed:') for v in references), (
        'Managed credentials require an explicit isolated credential seed; they are never extracted from production'
    )
    secrets = {k: v for k, v in machine.get('secrets', {}).items() if k in references}
    brain = selected[0][1][-1]
    embedding, rerank = [v[-1] for _, v in selected[1:]]
    reports = []
    for mode in ['local', 'remote']:
        with tempfile.TemporaryDirectory(prefix=f'gateway-real-{mode}-', dir=args.evidence) as directory:
            root = Path(directory)
            work = root / 'work'
            work.mkdir()
            data = root / 'data'
            token = root / 'token'
            config = root / 'host.json'
            body = dict(dataDir=str(data), workspaces={'work': str(work)}, secrets=secrets)
            if args.nativeVllm:
                body['readDescription'] = 'Read a UTF-8 text file in this workspace using its relative path.'
                (work / 'native-proof.txt').write_text('Native driver proof: stellar-ring-729.\n')
            env = {**os.environ, 'XDG_CONFIG_HOME': str(root / 'config'), 'XDG_STATE_HOME': str(root / 'state')}
            process = None
            log = (args.evidence / f'{mode}-server.log').open('w')
            try:
                if mode == 'remote':
                    with socket.socket() as sock:
                        sock.bind(('127.0.0.1', 0))
                        port = sock.getsockname()[1]
                    body.update(
                        bind=f'127.0.0.1:{port}',
                        allowLan=False,
                        allowedOrigins=[],
                        browserKeyFile=str(root / 'browser.key'),
                    )
                    base = [
                        str(args.binary.resolve()),
                        '--server',
                        f'http://127.0.0.1:{port}',
                        '--keyFile',
                        str(token),
                    ]
                else:
                    base = [str(args.binary.resolve()), '--local', str(config)]
                config.write_text(json.dumps(body))
                config.chmod(0o600)
                if mode == 'remote':
                    serverKey.issue(args.serverBinary.resolve(), config, token)
                    process = subprocess.Popen(
                        [str(args.serverBinary.resolve()), 'serve', '--config', str(config)],
                        env=env,
                        stdout=log,
                        stderr=log,
                    )
                    http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    for _ in range(300):
                        assert process.poll() is None, 'Isolated Host stopped'
                        try:
                            request = urllib.request.Request(
                                f'http://127.0.0.1:{port}/api/v2/health',
                                headers={'Authorization': 'Bearer ' + token.read_text(), 'Armillary-Protocol': '2.0'},
                            )
                            with http.open(request, timeout=1) as response:
                                if json.load(response)['storageReady']:
                                    break
                        except OSError:
                            time.sleep(0.1)
                    else:
                        raise AssertionError('Isolated Host readiness timeout')

                def cli(*command):
                    result = subprocess.run(
                        base + ['--json', *command], env=env, capture_output=True, text=True, timeout=180
                    )
                    if result.returncode:
                        try:
                            code = json.loads(result.stdout).get('error', {}).get('code', 'command.failed')
                        except ValueError:
                            code = 'command.failed'
                        raise AssertionError(f'{mode}: {command[0]} failed: {code}')
                    text = result.stdout.lstrip()
                    values = []
                    decoder = json.JSONDecoder()
                    while text:
                        value, end = decoder.raw_decode(text)
                        values.append(value)
                        text = text[end:].lstrip()
                    return values[-1] if len(values) == 1 else values

                def file(name, value):
                    path = root / (name + '.json')
                    path.write_text(json.dumps(value))
                    return str(path)

                def publish(kind, value):
                    return cli(
                        'config',
                        'publish',
                        kind,
                        '--file',
                        file('configuration', value),
                    )

                def gateway(kind, value):
                    return cli(
                        'config',
                        'publish',
                        kind,
                        '--file',
                        file('gateway', value),
                    )

                cli('session', 'list')
                for (kind, _), versions in sorted(dependencies.items()):
                    for value in versions:
                        publish(kind, value)
                for kind, versions in selected:
                    for value in versions:
                        publish(kind, value)
                for instance in {v[-1]['instance']['id']: v[-1]['instance'] for _, v in selected}.values():
                    gateway(
                        'instancePolicies',
                        dict(id=instance['id'], revision=1, instance=instance, enabled=True, locality='local'),
                    )
                # Keep the configured provider parameters and choose a small,
                # explicit output bound for this isolated acceptance only.
                test_brain = {**brain, 'id': 'gateway-test-brain', 'revision': 1, 'maxOutputTokens': 512}
                if args.nativeVllm:
                    original = next(
                        i
                        for i in instances
                        if i['id'] == brain['instance']['id'] and i['revision'] == brain['instance']['revision']
                    )
                    native_instance = {
                        **original,
                        'id': 'native-vllm',
                        'revision': 1,
                        'driver': 'vLLM',
                        'parameters': {**original['parameters'], 'contextMeter': 'utf8Estimate'},
                    }
                    publish('instances', native_instance)
                    native_ref = {'id': native_instance['id'], 'revision': 1}
                    gateway(
                        'instancePolicies',
                        dict(id=native_instance['id'], revision=1, instance=native_ref, enabled=True, locality='local'),
                    )
                    test_brain.update(
                        instance=native_ref,
                        recipe={'version': '1', 'profile': 'agent'},
                        parameters={
                            **brain['parameters'],
                            'stream': True,
                            'chat_template_kwargs': {'enable_thinking': False},
                        },
                    )
                if args.nativeVllmCandidates:
                    test_brain['recipe'].update(
                        profile='candidates', candidateSelection={'kind': 'index', 'index': 1}
                    )
                    test_brain['parameters'].update(n=2)
                publish('bindings', test_brain)
                gateway(
                    'policies',
                    dict(
                        id='gateway-test-policy',
                        revision=1,
                        maximumLocality='local',
                        retry=dict(maxAttempts=1, allowFallback=False),
                        maxQueueMs=30000,
                        maxQueued=8,
                    ),
                )
                gateway(
                    'routes',
                    dict(
                        id='gateway-test-route',
                        revision=1,
                        enabled=True,
                        aliases=[],
                        strategy='priority',
                        policy={'id': 'gateway-test-policy', 'revision': 1},
                        requirements=dict(capabilities=['chat'], profiles=[], continuationFormats=[]),
                        candidates=[
                            dict(
                                id='brain',
                                target=dict(kind='model', reference={'id': 'gateway-test-brain', 'revision': 1}),
                                weight=1,
                                priority=0,
                            )
                        ],
                    ),
                )
                publish(
                    'recipes',
                    dict(
                        id='gateway-test',
                        revision=1,
                        modelBinding={'id': 'gateway-test-brain', 'revision': 1},
                        modelRoutes=[
                            dict(
                                modelBinding={'id': 'gateway-test-brain', 'revision': 1},
                                route={'id': 'gateway-test-route', 'revision': 1},
                            )
                        ],
                        prompts={'system': {'mode': 'none'}},
                        permissions=dict(allowedTools=['Read'] if args.nativeVllm else [], requireApproval=[]),
                        budget=dict(
                            maxTurns=4 if args.nativeVllm else 2,
                            maxOutputTokens=2048 if args.nativeVllm else 1024,
                            timeoutSeconds=120,
                        ),
                    ),
                )
                session = cli('session', 'create', '--recipe', 'gateway-test', '--workspace', 'work')['id']
                prompt = (
                    'Use the Read tool to read native-proof.txt, then return the proof value from that file.'
                    if args.nativeVllm
                    else 'What is 2 + 3? Reply with the number only.'
                )
                cli('run', 'start', session, prompt, '--key', 'real-brain')
                snapshot = cli('session', 'get', session)
                assert snapshot['runs'][-1]['state'] == 'completed', 'Real brain did not complete'
                assert any(m['role'] == 'assistant' for m in snapshot['messages'])
                if args.nativeVllm:
                    assert any(b['kind'] == 'toolResult' for m in snapshot['messages'] for b in m['blocks']), (
                        'Real native tool result missing'
                    )
                    assert any(
                        'stellar-ring-729' in b.get('text', '')
                        for m in snapshot['messages']
                        if m['role'] == 'assistant'
                        for b in m['blocks']
                    ), 'Real native tool evidence missing from answer'
                    native_messages = [m['native'] for m in snapshot['messages'] if m['role'] == 'assistant']
                    assert native_messages and all(
                        n['origin']['format'] == 'vllm.chat' and n['replay'] == 'exact' for n in native_messages
                    )
                    assert snapshot['contextMeasurement']['source'] == 'utf8Estimate'
                if args.nativeVllmCandidates:
                    selections = cli('candidate', 'list', session)['items']
                    assert len(selections) >= 2 and all(s['candidateId'] == 'choice-1' for s in selections)
                    for selection in selections:
                        detail = cli('candidate', 'get', session, selection['attemptId'])
                        assert len(detail['candidates']) == 2
                        assert all('native' not in c for c in detail['candidates'])
                    measurement = snapshot['contextMeasurement']
                    assert measurement['reservedOutputTokens'] == 2 * measurement['sequenceOutputTokens']
                    (args.evidence / f'{mode}-candidates.json').write_text(
                        json.dumps({'selections': selections, 'measurement': measurement}, indent=2) + '\n'
                    )
                authority = (data / 'host-id').read_text().strip()
                publish(
                    'memoryArchives',
                    dict(
                        id='gateway-evidence',
                        revision=1,
                        identity={'authority': authority, 'spaceId': 'gateway-evidence'},
                        scope={'kind': 'project', 'key': 'gateway-acceptance'},
                        workspaceIds=['work'],
                        maxSourceBytes=4096,
                        maxTotalBytes=1048576,
                        maxVersions=100,
                    ),
                )
                access = dict(archive={'id': 'gateway-evidence', 'revision': 1}, workspaceId='work')

                def memory(operation, **extra):
                    return cli('memory', 'call', operation, '--file', file('memory', {**access, **extra}))

                original = 'Armillarium gateway acceptance observation: local service port is 8642.'
                for id, content in [
                    ('port', original),
                    ('other', 'A mechanical escapement releases energy at discrete intervals.'),
                ]:
                    memory(
                        'sources/import',
                        source=dict(
                            operationId='import-' + id,
                            sourceId=id,
                            expectedRevision=0,
                            actor='user',
                            provenance={'kind': 'document', 'recordId': id},
                            mediaType='text/plain',
                            content=content,
                        ),
                    )
                cli(
                    'memory',
                    'rebuild',
                    '--archive',
                    'gateway-evidence',
                    '--workspace',
                    'work',
                    '--file',
                    file(
                        'rebuild',
                        dict(
                            operationId='real-index',
                            chunking=dict(maxBytes=1024, overlapBytes=64, maxChunks=32),
                            embedding=dict(
                                binding={'id': embedding['id'], 'revision': embedding['revision']},
                                dimensions=args.dimensions,
                            ),
                        ),
                    ),
                )
                for _ in range(300):
                    indexes = memory('indexes/list')
                    assert all(i['state'] != 'failed' for i in indexes['items']), 'Real index build failed'
                    if indexes.get('publishedId'):
                        break
                    time.sleep(0.1)
                else:
                    raise AssertionError('Index build timeout')
                plan = dict(
                    lexicalCandidates=2,
                    denseCandidates=2,
                    resultLimit=2,
                    rankConstant=60,
                    lexicalWeight=1,
                    denseWeight=1,
                    vectorFailure='error',
                    rerankFailure='error',
                    rerankCandidates=2,
                    rerank={'id': rerank['id'], 'revision': rerank['revision']},
                    expandParent=True,
                    neighborChunks=0,
                    maxEvidenceBytes=4096,
                )
                page = cli(
                    'memory',
                    'search',
                    '--archive',
                    'gateway-evidence',
                    '--workspace',
                    'work',
                    '--query',
                    'What port does Armillarium use?',
                    '--key',
                    'real-recall',
                    '--planFile',
                    file('plan', plan),
                )
                assert any(item['content'] == original for item in page['items']), 'Exact original was not retrieved'
                usage = cli('gateway', 'usage', '--from', '0', '--until', '9007199254740991', '--limit', '200')
                assert 'nextSequence' not in usage, 'Acceptance exceeded one bounded evidence page'
                rows = usage['items']
                actual = {
                    r['attempt']['decision']['target']['instance']['id']
                    for r in rows
                    if r['attempt']['state'] == 'settled'
                }
                required = {test_brain['instance']['id'], embedding['instance']['id'], rerank['instance']['id']}
                assert required <= actual, 'Not every real model settled'
                generations = [r for r in rows if r['call']['purpose'] == 'generate']
                assert generations and all(r['attempt']['decision'].get('selectionId') for r in generations)
                vectors = [r for r in rows if r['call']['purpose'] == 'embed']
                fingerprints = {r['attempt']['decision']['target'].get('embeddingFingerprint') for r in vectors}
                assert (
                    vectors
                    and len(fingerprints) == 1
                    and all(isinstance(f, str) and len(f) == 64 for f in fingerprints)
                )
                assert all(
                    r['call']['owner']['kind'] == 'spaceJob'
                    for r in rows
                    if r['call']['purpose'] in ('embed', 'rerank')
                )
                assert all(not r.get('accounting', {}).get('pending', False) for r in rows)
                cli('session', 'list')
                assert (
                    cli('gateway', 'usage', '--from', '0', '--until', '9007199254740991', '--limit', '200') == usage
                ), 'Read-only reopen changed accepted attempts'
                (args.evidence / f'{mode}-usage.json').write_text(json.dumps(usage, indent=2) + '\n')
                ollama_probe = None
                # A foreground CLI starts/stops its Host for each command. Its
                # startup scheduler can claim the probe before the manual command;
                # use the persistent Host to avoid competing with that interval gate.
                if args.ollamaProbe and mode == 'remote':
                    publish(
                        'instances',
                        dict(
                            id='native-ollama',
                            revision=1,
                            driver='Ollama',
                            endpoint=args.ollamaProbe,
                            resourceGroup='native-ollama-probe',
                            maxConcurrency=1,
                            parameters={'contextMeter': 'utf8Estimate'},
                        ),
                    )
                    gateway(
                        'instancePolicies',
                        dict(
                            id='native-ollama',
                            revision=1,
                            instance={'id': 'native-ollama', 'revision': 1},
                            enabled=True,
                            locality='local',
                            probe={'enabled': True, 'intervalSeconds': 60},
                        ),
                    )
                    probe = cli('gateway', 'probe', 'native-ollama')
                    assert probe['instance'] == {'id': 'native-ollama', 'revision': 1}
                    ollama_probe = probe['observation']
                    assert ollama_probe.get('reachable') is True and ollama_probe.get('driver') == 'Ollama', (
                        'Native Ollama roster was not reached'
                    )
                    assert ollama_probe.get('capabilitiesVerified') is False, (
                        'A roster must not claim chat capability verification'
                    )
                    (args.evidence / f'{mode}-ollama-probe.json').write_text(json.dumps(ollama_probe, indent=2) + '\n')
                reports.append(
                    dict(
                        mode=mode,
                        instances=sorted(actual),
                        brainModel=brain['providerModel'],
                        nativeVllm=args.nativeVllm,
                        nativeCandidates=args.nativeVllmCandidates,
                        nativeToolRoundTrip=args.nativeVllm,
                        ollamaProbe=ollama_probe,
                        embeddingModel=embedding['model'],
                        rerankModel=rerank['model'],
                        fingerprint=next(iter(fingerprints)),
                        attempts=len(rows),
                        originalRetrieved=True,
                        modelSelectionFrozen=True,
                        capabilityOwnership='spaceJob',
                    )
                )
            finally:
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                log.close()
    assert reports[0]['fingerprint'] == reports[1]['fingerprint'], (
        'Equivalent model configurations changed vector identity across Hosts'
    )
    configured_cloud = sorted(
        {v['id'] for v in all_instances if urlparse(v['endpoint']).hostname not in ('127.0.0.1', 'localhost', '::1')}
    )
    report = dict(
        hosts=reports,
        configuredNonlocalInstances=configured_cloud,
        cloudVerified=[],
        cloudStatus='No cloud requests made; only explicitly selected local instances are accepted by this harness.',
    )
    (args.evidence / 'gateway-real-models.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
