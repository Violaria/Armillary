#!/usr/bin/env python3
"""Exercise explicitly configured MCP tools with a local vLLM through both Hosts.

Reads the source model configuration only. All Sessions and requests use separate
acceptance databases. MCP definitions (which can contain private descriptions)
stay in the operator-supplied file and never enter the report.
"""

from fixtures.modelRoute import publishChatRoute
import argparse
import json
import os
from pathlib import Path
import serverKey
import socket
import sqlite3
import subprocess
import time
import urllib.request
from urllib.parse import urlparse
import uuid


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ('sourceConfig', 'mcpConfig', 'binary', 'serverBinary', 'evidence'):
        p.add_argument('--' + flag, type=Path, required=True)
    p.add_argument('--brain', default='esmeralda')
    p.add_argument('--webDirectory', type=Path)
    p.add_argument('--browserScript', type=Path)
    p.add_argument('--terminalScript', type=Path)
    p.add_argument('--retrievalOnly', action='store_true', help='Run dataset lookup and bounded retrieval only')
    a = p.parse_args()
    a.evidence.mkdir(parents=True, exist_ok=True, mode=0o700)
    machine = json.loads(a.sourceConfig.read_text())
    with sqlite3.connect((Path(machine['dataDir']) / 'armillarium.sqlite3').as_uri() + '?mode=ro', uri=True) as db:

        def latest(kind, key):
            row = db.execute(
                'select body from configs where kind=? and id=? order by revision desc limit 1', (kind, key)
            ).fetchone()
            assert row, f'Missing {kind}/{key}'
            return json.loads(row[0])

        brain = latest('bindings', a.brain)
        instance = latest('instances', brain['instance']['id'])
    assert urlparse(instance['endpoint']).hostname in ('localhost', '127.0.0.1', '::1'), (
        'Only the explicitly selected local vLLM is accepted'
    )
    reference = instance.get('secretRef')
    assert not reference or not reference.startswith('managed:'), 'Do not extract managed production credentials'
    mcp = json.loads(a.mcpConfig.read_text())
    names = {t['name'] for s in mcp for t in s['tools']}
    cases = [
        ('getCurrentTime', 'Call getCurrentTime with {}. Report the returned current time and timezone.'),
        (
            'getServerStatus',
            'Call getServerStatus with {}. Report a short summary of the actual CPU, GPU, memory and storage observations.',
        ),
        (
            'getRadioStatus',
            'Call getRadioStatus with {}. Report the actual radio observation; unavailable values should remain unknown.',
        ),
        (
            'knowledge.datasets',
            'Call knowledge.datasets with page 1 and page_size 1. Report whether a dataset was returned, without repeating its content.',
        ),
        ('knowledge.retrieve', ''),
    ]
    if a.retrievalOnly:
        cases = cases[-2:]
    assert all(name in names for name, _ in cases), 'Missing an explicitly selected acceptance tool'
    # A second binding to a read-only helper exercises effect approvals without
    # operating a physical device or sending a message during acceptance.
    helpers = next(s for s in mcp if any(t['name'] == 'getCurrentTime' for t in s['tools']))
    original = next(t for t in helpers['tools'] if t['name'] == 'getCurrentTime')
    assert original['sideEffect'] == 'none', 'Regular time observation must be configured read-only'
    helpers['tools'].append({**original, 'name': 'approvedTime', 'sideEffect': 'reconcile'})
    reports = []
    for mode in ('local', 'remote'):
        root = a.evidence / (mode + '-' + uuid.uuid4().hex[:8])
        root.mkdir(mode=0o700)
        work = root / 'work'
        work.mkdir()
        token = root / 'token'
        config = root / 'host.json'
        body = dict(
            dataDir=str(root / 'data'),
            workspaces={'work': str(work)},
            mcpServers=mcp,
            secrets={k: v for k, v in machine.get('secrets', {}).items() if k == reference},
        )
        env = {
            **os.environ,
            'NO_PROXY': 'localhost,127.0.0.1,::1',
            'no_proxy': 'localhost,127.0.0.1,::1',
            'XDG_CONFIG_HOME': str(root / 'config'),
            'XDG_STATE_HOME': str(root / 'state'),
        }
        process = None
        with (root / 'server.log').open('w') as log:
            try:
                if mode == 'local':
                    base = [str(a.binary.resolve()), '--local', str(config)]
                else:
                    with socket.socket() as sock:
                        sock.bind(('127.0.0.1', 0))
                        port = sock.getsockname()[1]
                    url = f'http://127.0.0.1:{port}'
                    body.update(
                        bind=f'127.0.0.1:{port}',
                        allowLan=False,
                        allowedOrigins=[],
                        browserKeyFile=str(root / 'browser.key'),
                    )
                    if a.webDirectory:
                        body['webDirectory'] = str(a.webDirectory.resolve())
                    base = [str(a.binary.resolve()), '--server', url, '--keyFile', str(token)]
                config.write_text(json.dumps(body))
                config.chmod(0o600)
                if mode == 'remote':
                    serverKey.issue(a.serverBinary.resolve(), config, token)
                    process = subprocess.Popen(
                        [str(a.serverBinary.resolve()), 'serve', '--config', str(config)],
                        env=env,
                        stdout=log,
                        stderr=log,
                    )
                    http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    for _ in range(300):
                        assert process.poll() is None, 'Acceptance Host stopped'
                        try:
                            req = urllib.request.Request(
                                url + '/api/v2/health',
                                headers={'Authorization': 'Bearer ' + token.read_text(), 'Armillary-Protocol': '2.0'},
                            )
                            with http.open(req, timeout=1) as response:
                                if json.load(response)['storageReady']:
                                    break
                        except OSError:
                            time.sleep(0.1)
                    else:
                        raise AssertionError('Acceptance Host readiness timeout')

                def cli(*args):
                    result = subprocess.run(
                        base + ['--json', *args], capture_output=True, text=True, env=env, timeout=180
                    )
                    if result.returncode:
                        (root / 'failed-command.json').write_text(result.stdout)
                        raise AssertionError(f'{mode}: {args[0]} failed; private evidence retained')
                    text = result.stdout.lstrip()
                    values = []
                    decoder = json.JSONDecoder()
                    while text:
                        v, end = decoder.raw_decode(text)
                        values.append(v)
                        text = text[end:].lstrip()
                    return values[-1] if len(values) == 1 else values

                def publish(kind, value):
                    path = root / 'publish.json'
                    path.write_text(json.dumps(value))
                    path.chmod(0o600)
                    return cli('config', 'publish', kind, '--file', str(path))

                observation = cli('mcp', 'list')
                assert {s['id'] for s in observation['items']} == {s['id'] for s in mcp}
                for server in mcp:
                    discovery = cli('mcp', 'probe', server['id'])
                    assert (
                        discovery['serverId'] == server['id']
                        and discovery['protocolVersion'] == server['protocolVersion']
                    )
                    assert {t['descriptor']['name'] for t in discovery['tools']} >= {
                        t['descriptor']['name'] for t in server['tools']
                    }
                assert cli('session', 'list') == [], 'Probing must not create Sessions'
                native = {
                    **instance,
                    'id': 'mcp-native',
                    'revision': 1,
                    'driver': 'vLLM',
                    'parameters': {**instance['parameters'], 'contextMeter': 'utf8Estimate'},
                }
                publish('instances', native)
                selected = {
                    **brain,
                    'id': 'mcp-brain',
                    'revision': 1,
                    'instance': {'id': 'mcp-native', 'revision': 1},
                    'maxOutputTokens': 512,
                    'recipe': {'version': '1', 'profile': 'agent'},
                    'parameters': {
                        **brain['parameters'],
                        'temperature': 0,
                        'stream': True,
                        'chat_template_kwargs': {'enable_thinking': False},
                    },
                }
                publish('bindings', selected)
                chatRoute = publishChatRoute(publish, 'fixtureChat', 'mcp-brain', selected['instance']['id'], 'agent')
                publish(
                    'prompts',
                    dict(
                        id='mcp-acceptance',
                        revision=1,
                        content='You are verifying real configured tools. When asked to observe a service, call the named available tool first and use only its result. Never invent observations. Use the exact input schema. After a successful result, answer briefly without calling the tool again.',
                        variables=[],
                    ),
                )
                prompts = {'system': {'mode': 'reference', 'reference': {'id': 'mcp-acceptance', 'revision': 1}}}
                sessions = []
                dataset_id = None
                for index, (tool, prompt) in enumerate(cases):
                    if tool == 'knowledge.retrieve':
                        assert dataset_id, 'Actual dataset lookup returned no ID for retrieval'
                        arguments = dict(
                            dataset_ids=[dataset_id],
                            question='技术文档',
                            page=1,
                            page_size=1,
                            top_k=5,
                            similarity_threshold=0,
                            vector_similarity_weight=0.3,
                            force_refresh=False,
                        )
                        prompt = (
                            'Call knowledge.retrieve exactly once with these arguments: '
                            + json.dumps(arguments, ensure_ascii=False)
                            + '. Briefly report whether the configured source returned a result.'
                        )
                    recipe = dict(
                        id=f'mcp-case-{index}',
                        revision=1,
                        modelRoute=chatRoute,
                        prompts=prompts,
                        permissions={'allowedTools': [tool], 'requireApproval': []},
                        budget={'maxTurns': 4, 'maxOutputTokens': 2048, 'timeoutSeconds': 120},
                    )
                    publish('recipes', recipe)
                    session = cli('session', 'create', '--recipe', recipe['id'], '--workspace', 'work')['id']
                    cli('run', 'start', session, prompt, '--key', 'real-mcp')
                    snapshot = cli('session', 'get', session)
                    path = root / (tool + '.json')
                    path.write_text(json.dumps(snapshot, ensure_ascii=False))
                    path.chmod(0o600)
                    assert snapshot['runs'][-1]['state'] == 'completed', f'{mode}: {tool} did not complete'
                    blocks = [b for m in snapshot['messages'] for b in m['blocks']]
                    assert any(b['kind'] == 'toolCall' and b['toolCall']['name'] == tool for b in blocks), (
                        f'{mode}: {tool} not called'
                    )
                    results = [b['toolResult'] for b in blocks if b['kind'] == 'toolResult']
                    successful = [r for r in results if not r.get('isError', False)]
                    rejected = [r for r in results if r.get('isError', False)]
                    assert successful and all(
                        r.get('content', {}).get('error', {}).get('code') == 'tool.invalidArguments' for r in rejected
                    ), f'{mode}: {tool} failed'
                    if tool == 'knowledge.datasets':
                        for block in successful[-1]['content'].get('content', []):
                            if block.get('type') == 'text':
                                try:
                                    dataset = json.loads(block['text'])
                                except ValueError:
                                    continue
                                if isinstance(dataset, dict) and isinstance(dataset.get('id'), str):
                                    dataset_id = dataset['id']
                                    break
                    if tool == 'knowledge.retrieve':
                        retrieval = [
                            json.loads(b['text'])
                            for b in successful[-1]['content'].get('content', [])
                            if b.get('type') == 'text'
                        ]
                        assert any(
                            isinstance(r, dict)
                            and isinstance(r.get('chunks'), list)
                            and 'pagination' in r
                            and 'query_info' in r
                            for r in retrieval
                        ), 'RAGFlow must return retrieval data rather than an error string'
                    native_messages = [m['native'] for m in snapshot['messages'] if m['role'] == 'assistant']
                    assert native_messages and all(
                        n['origin']['format'] == 'vllm.chat' and n['replay'] == 'exact' for n in native_messages
                    )
                    sessions.append(
                        {
                            'tool': tool,
                            'session': session,
                            'resultCount': len(successful),
                            'invalidArgumentsRejected': len(rejected),
                            'nativeReplay': 'exact',
                        }
                    )
                    print(json.dumps({'mode': mode, 'tool': tool, 'passed': True}), flush=True)
                for accepted in sessions:
                    cli('session', 'close', accepted['session'])
                assert all(item['activeConnections'] == 0 for item in cli('mcp', 'list')['items']), (
                    'Closing Sessions must release MCP connections'
                )
                if mode == 'remote' and a.browserScript:
                    publish(
                        'recipes',
                        dict(
                            id='mcp-browser',
                            revision=1,
                            modelRoute=chatRoute,
                            prompts=prompts,
                            permissions={'allowedTools': ['approvedTime'], 'requireApproval': ['approvedTime']},
                            budget={'maxTurns': 4, 'maxOutputTokens': 2048, 'timeoutSeconds': 120},
                        ),
                    )
                    subprocess.run(
                        ['node', '--experimental-strip-types', str(a.browserScript.resolve())],
                        env={
                            **env,
                            'MCP_TEST_URL': url,
                            'MCP_TEST_TOKEN': str(token),
                            'MCP_TEST_EVIDENCE': str(a.evidence.resolve()),
                        },
                        check=True,
                        timeout=180,
                    )
                if a.terminalScript:
                    subprocess.run(
                        [
                            'python3',
                            str(a.terminalScript.resolve()),
                            '--base',
                            json.dumps(base),
                            '--session',
                            sessions[0]['session'],
                            '--evidence',
                            str(a.evidence.resolve()),
                            '--mode',
                            mode,
                        ],
                        env=env,
                        check=True,
                        timeout=120,
                    )
                reports.append(
                    {
                        'mode': mode,
                        'sessions': sessions,
                        'discovery': True,
                        'localInference': True,
                        'probesCreateNoSessions': True,
                    }
                )
            finally:
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
    (a.evidence / ('mcp-retrieval-models.json' if a.retrievalOnly else 'mcp-real-models.json')).write_text(
        json.dumps(reports, indent=2) + '\n'
    )
    print(json.dumps(reports, indent=2))


if __name__ == '__main__':
    main()
