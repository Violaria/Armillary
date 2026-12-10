#!/usr/bin/env python3
"""Native Responses lifecycle through isolated embedded CLI and HTTP service binaries.
All provider traffic is a loopback fixture, never cloud-service acceptance.
"""

from fixtures.modelRoute import publishChatRoute
import argparse
import http.server
import json
import os
from pathlib import Path
import serverKey
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.request


def until(check, seconds=25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.025)
    raise AssertionError('Lifecycle condition timed out')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--serverBinary', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--cases', nargs='+', help='Run selected lifecycle cases')
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    reports = []
    for mode in ('local', 'remote'):
        for case in (
            'restart-json',
            'restart-stream',
            'unknown',
            'cancel',
            'expiry',
            'summary',
            'child',
            *(['workflow'] if mode == 'remote' else []),
        ):
            if args.cases and case not in args.cases:
                continue
            posts, gets, cancels = [], [], []
            gate = threading.Event()
            stream = case == 'restart-stream'
            tool = {
                'type': 'function_call',
                'id': 'fc',
                'call_id': 'read-one',
                'status': 'completed',
                'name': 'Read',
                'arguments': '{"path":"proof.txt"}',
            }

            def response(rid, status='completed', output=None):
                return {
                    'object': 'response',
                    'id': rid,
                    'status': status,
                    'output': output or [],
                    'usage': {'input_tokens': 100, 'output_tokens': 4},
                }

            def text_item():
                return {
                    'type': 'message',
                    'id': 'answer',
                    'role': 'assistant',
                    'content': [{'type': 'output_text', 'text': 'Original evidence retained.'}],
                }

            def event(n, kind, **fields):
                return {'type': kind, 'sequence_number': n, **fields}

            class Provider(http.server.BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def reply(self, value, frames=False):
                    data = (
                        ''.join('data: ' + json.dumps(f) + '\n\n' for f in value) if frames else json.dumps(value)
                    ).encode()
                    try:
                        self.send_response(200)
                        self.send_header('Content-Type', 'text/event-stream' if frames else 'application/json')
                        self.send_header('Content-Length', str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                    except (BrokenPipeError, ConnectionResetError):
                        pass

                def do_POST(self):
                    body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'{}')
                    if self.path.endswith('/cancel'):
                        cancels.append(self.path)
                        self.reply(response(self.path.split('/')[-2], 'cancelled'))
                        return
                    assert self.path == '/v1/responses'
                    posts.append(body)
                    rid = 'resp_' + str(len(posts))
                    seed = case == 'summary' and len(posts) == 1
                    if case == 'unknown':
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.connection.close()
                    elif seed or len(posts) > (2 if case == 'summary' else 1):
                        value = response(rid, output=[text_item()])
                        self.reply(
                            [
                                event(0, 'response.created', response=response(rid, 'queued')),
                                event(1, 'response.completed', response=value),
                            ]
                            if stream
                            else value,
                            stream,
                        )
                    elif stream:
                        self.reply(
                            [
                                event(0, 'response.created', response=response(rid, 'queued')),
                                event(
                                    1,
                                    'response.output_item.added',
                                    output_index=0,
                                    item={**tool, 'arguments': '', 'status': 'in_progress'},
                                ),
                                event(
                                    2,
                                    'response.function_call_arguments.delta',
                                    item_id='fc',
                                    output_index=0,
                                    delta='{"path":',
                                ),
                            ],
                            True,
                        )
                    else:
                        self.reply(response(rid, 'queued'))

                def do_GET(self):
                    gets.append(self.path)
                    gate.wait(20)
                    rid = self.path.split('?')[0].split('/')[-1]
                    value = response(rid, output=[text_item()] if case == 'summary' else [tool])
                    if stream:
                        assert 'starting_after=2' in self.path, self.path
                        self.reply(
                            [
                                event(
                                    3,
                                    'response.function_call_arguments.delta',
                                    item_id='fc',
                                    output_index=0,
                                    delta='"proof.txt"}',
                                ),
                                event(
                                    4,
                                    'response.function_call_arguments.done',
                                    item_id='fc',
                                    output_index=0,
                                    arguments=tool['arguments'],
                                ),
                                event(5, 'response.output_item.done', output_index=0, item=tool),
                                event(6, 'response.completed', response=value),
                            ],
                            True,
                        )
                    else:
                        self.reply(value)

            provider = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Provider)
            threading.Thread(target=provider.serve_forever, daemon=True).start()
            with tempfile.TemporaryDirectory(prefix=f'{mode}-{case}-', dir=args.evidence) as tmp:
                root = Path(tmp).resolve()
                (root / 'proof.txt').write_text('stellar-background-proof\n')
                cfg = root / 'host.json'
                config = {
                    'dataDir': str(root / 'data'),
                    'workspaces': {'work': str(root)},
                    'readDescription': 'Read a relative UTF-8 file.',
                }
                if case == 'workflow':
                    config['jobs'] = {
                        'workflowDescription': 'Run a workflow.',
                        'maxConcurrent': 2,
                        'maxActivePerSession': 4,
                        'descriptions': {'StartJob': 'Submit.', 'GetJob': 'Inspect.', 'CancelJob': 'Cancel.'},
                    }
                env = {**os.environ, 'XDG_CONFIG_HOME': str(root / 'prefs'), 'XDG_STATE_HOME': str(root / 'state')}
                children = []
                server = None
                log = (args.evidence / f'{mode}-{case}.log').open('w')
                token = root / 'token'
                if mode == 'remote':
                    with socket.socket() as s:
                        s.bind(('127.0.0.1', 0))
                        port = s.getsockname()[1]
                    config.update(
                        bind=f'127.0.0.1:{port}',
                        browserKeyFile=str(root / 'browser.key'),
                        allowLan=False,
                        allowedOrigins=[],
                    )
                    base = [
                        str(args.binary.resolve()),
                        '--server',
                        f'http://127.0.0.1:{port}',
                        '--keyFile',
                        str(token),
                    ]
                else:
                    base = [str(args.binary.resolve()), '--local', str(cfg)]
                cfg.write_text(json.dumps(config))
                cfg.chmod(0o600)

                def spawn(command):
                    p = subprocess.Popen(command, env=env, stdout=log, stderr=log)
                    children.append(p)
                    return p

                def start_server():
                    nonlocal server
                    serverKey.issue(args.serverBinary.resolve(), cfg, token)
                    server = spawn([str(args.serverBinary.resolve()), 'serve', '--config', str(cfg)])

                    def ready():
                        assert server.poll() is None, 'Service exited; inspect evidence log'
                        try:
                            req = urllib.request.Request(
                                f'http://127.0.0.1:{port}/api/v2/health',
                                headers={'Authorization': 'Bearer ' + token.read_text(), 'Armillary-Protocol': '2.0'},
                            )
                            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=1) as r:
                                return json.load(r)['storageReady']
                        except OSError:
                            return False

                    until(ready)

                def api(path, body=None):
                    req = urllib.request.Request(
                        f'http://127.0.0.1:{port}' + path,
                        data=None if body is None else json.dumps(body).encode(),
                        headers={
                            'Authorization': 'Bearer ' + token.read_text(),
                            'Armillary-Protocol': '2.0',
                            'Content-Type': 'application/json',
                            'Idempotency-Key': 'fixture-flow',
                        },
                    )
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
                        return json.load(r)

                def cli(*command):
                    result = subprocess.run(
                        base + ['--json', *command], env=env, capture_output=True, text=True, timeout=40
                    )
                    assert result.returncode == 0, (mode, case, command[0], result.stdout, result.stderr)
                    value = result.stdout.lstrip()
                    return json.JSONDecoder().raw_decode(value)[0] if value else None

                def publish(kind, value):
                    f = root / 'publish.json'
                    f.write_text(json.dumps(value))
                    return cli('config', 'publish', kind, '--file', str(f))

                def db(query, params=()):
                    with sqlite3.connect(f'file:{root}/data/armillarium.sqlite3?mode=ro', uri=True) as conn:
                        return conn.execute(query, params).fetchall()

                def state():
                    table = 'jobs' if case == 'workflow' else 'agentExecutions' if case == 'child' else 'runs'
                    return db('SELECT state FROM ' + table + ' ORDER BY rowid DESC LIMIT 1')[0][0]

                try:
                    if mode == 'remote':
                        start_server()
                    publish(
                        'instances',
                        {
                            'id': 'i',
                            'revision': 1,
                            'driver': 'OpenAI',
                            'endpoint': f'http://127.0.0.1:{provider.server_port}',
                            'resourceGroup': 'fixture',
                            'maxConcurrency': 2,
                            'parameters': {'contextMeter': 'utf8Estimate'},
                        },
                    )
                    binding = {
                        'id': 'b',
                        'revision': 1,
                        'instance': {'id': 'i', 'revision': 1},
                        'model': 'fixture',
                        'contextTokens': 32768,
                        'maxOutputTokens': 128,
                        'capabilities': ['chat', 'tools'],
                        'parameters': {'stream': stream, 'future': [False, None, 0]},
                        'recipe': {'version': '1', 'profile': 'background'},
                    }
                    publish('bindings', binding)
                    chatRoute = publishChatRoute(publish, 'fixtureChat', 'b', 'i', 'background')
                    recipe = {
                        'id': 'r',
                        'revision': 1,
                        'modelRoute': chatRoute,
                        'prompts': {'system': {'mode': 'none'}},
                        'permissions': {'allowedTools': ['Read'], 'requireApproval': []},
                        'budget': {
                            'maxTurns': 4,
                            'maxOutputTokens': 4096,
                            'timeoutSeconds': 3 if case == 'expiry' else 60,
                        },
                    }
                    if case == 'summary':
                        publish(
                            'prompts',
                            {
                                'id': 'compact',
                                'revision': 1,
                                'content': 'Summarize the original evidence.',
                                'variables': [],
                            },
                        )
                        recipe['prompts']['compact'] = {
                            'mode': 'reference',
                            'reference': {'id': 'compact', 'revision': 1},
                        }
                        recipe['compaction'] = {'keepRecentRounds': 0, 'maxSummaryTokens': 128}
                    if case == 'child':
                        child_budget = {
                            'maxTurns': 4,
                            'maxOutputTokens': 512,
                            'maxTokensPerTurn': 128,
                            'timeoutSeconds': 60,
                        }
                        publish(
                            'agents',
                            {
                                'id': 'helper',
                                'revision': 1,
                                'modelRoute': chatRoute,
                                'prompt': {'mode': 'none'},
                                'tools': ['Read'],
                                'delegates': [],
                                'budget': child_budget,
                            },
                        )
                        recipe['agents'] = {
                            'bindings': {'helper': {'id': 'helper', 'revision': 1}},
                            'maxAgents': 4,
                            'maxActiveExecutions': 2,
                            'maxDepth': 2,
                            'maxExecutions': 8,
                            'maxInboxMessages': 8,
                            'maxInboxBytes': 16384,
                            'maxTranscriptBytes': 65536,
                        }
                    if case == 'workflow':
                        publish(
                            'workflows',
                            {
                                'id': 'flow',
                                'revision': 1,
                                'inputSchema': {'type': 'object'},
                                'outputSchema': {},
                                'nodes': [
                                    {
                                        'id': 'review',
                                        'kind': 'agent',
                                        'config': {
                                            'model': 'reviewer',
                                            'tools': ['Read'],
                                            'maxTurns': 4,
                                            'maxOutputTokens': 512,
                                            'maxTokensPerTurn': 128,
                                        },
                                        'input': 'Read proof.txt.',
                                        'dependsOn': [],
                                        'timeoutSeconds': 60,
                                        'maxAttempts': 2,
                                    }
                                ],
                                'output': {'$step': 'review', 'pointer': ''},
                                'maxConcurrent': 1,
                                'timeoutSeconds': 120,
                            },
                        )
                        recipe['modelBindings'] = {'reviewer': {'id': 'b', 'revision': 1}}
                        recipe['modelRoutes'] = [{'modelBinding': {'id': 'b', 'revision': 1}, 'route': chatRoute}]
                        recipe['workflowBindings'] = {'flow': {'id': 'flow', 'revision': 1}}
                        recipe['permissions'] = {
                            'allowedTools': ['Read', 'StartJob', 'GetJob', 'CancelJob'],
                            'requireApproval': ['StartJob'],
                        }
                    publish('recipes', recipe)
                    sid = cli('session', 'create', '--recipe', 'r', '--workspace', 'work')['id']
                    if case == 'summary':
                        cli('run', 'start', sid, 'Original evidence. ' * 200)
                    command = (
                        ['session', 'compact', sid] if case == 'summary' else ['run', 'start', sid, 'Read proof.txt.']
                    )
                    if case == 'child':
                        request_file = root / 'agent.json'
                        request_file.write_text(
                            json.dumps(
                                {
                                    'agent': 'helper',
                                    'input': 'Read proof.txt.',
                                    'origin': {'kind': 'host'},
                                    'contextMode': 'empty',
                                    'mode': 'background',
                                    'budget': child_budget,
                                }
                            )
                        )
                        command = ['agent', 'start', sid, '--file', str(request_file)]
                    if case == 'workflow':
                        api(
                            '/api/v2/sessions/' + sid + '/runs',
                            {'input': 'Review evidence.', 'workflow': {'workflow': 'flow', 'input': {}}},
                        )
                        approvals = until(
                            lambda: [a for a in api('/api/v2/sessions/' + sid)['approvals'] if a['status'] == 'pending']
                        )
                        for approval in approvals:
                            cli(
                                'approval',
                                'decide',
                                approval['id'],
                                'approve',
                                '--digest',
                                approval['preview']['digest'],
                            )
                        command = ['session', 'watch', sid]
                    client = spawn(base + ['--json', *command])
                    until(lambda: len(posts) == (2 if case == 'summary' else 1))
                    if case != 'unknown':
                        until(
                            lambda: (
                                db('SELECT COUNT(*) FROM gatewayRemoteOperations')[0][0]
                                >= (2 if case == 'summary' else 1)
                            )
                        )
                        until(lambda: gets)
                    else:
                        until(lambda: state() in ('failed', 'interrupted'))
                    table = 'jobs' if case == 'workflow' else 'agentExecutions' if case == 'child' else 'runs'
                    run = db('SELECT id FROM ' + table + ' ORDER BY rowid DESC LIMIT 1')[0][0]
                    account = ('agent:' if case == 'child' else 'run:') + run

                    def original_deadline():
                        if case == 'workflow':
                            return db(
                                "SELECT modelDeadlineMs FROM workflowActivities WHERE jobId=? AND kind='model' ORDER BY sequence LIMIT 1",
                                (run,),
                            )[0][0]
                        return db('SELECT deadlineAt FROM agentBudgetAccounts WHERE id=?', (account,))[0][0]

                    before = original_deadline()
                    if case == 'expiry':
                        until(lambda: state() in ('failed', 'cancelled'))
                        if mode == 'local':
                            client.wait(timeout=15)
                            observer = spawn(base + ['--json', 'session', 'watch', sid])
                        until(lambda: cancels)
                    else:
                        if client.poll() is None:
                            client.kill()
                            client.wait(timeout=10)
                        if mode == 'remote':
                            server.kill()
                            server.wait(timeout=10)
                        if mode == 'remote':
                            start_server()
                        if case.startswith('restart'):
                            publish(
                                'bindings',
                                {
                                    **binding,
                                    'revision': 2,
                                    'parameters': {**binding['parameters'], 'future': ['changed']},
                                },
                            )
                        if case == 'cancel':
                            cli('run', 'cancel', run)
                        if case == 'workflow':
                            cli('workflow', 'resume', sid, run)
                        if case == 'child':
                            agent = db('SELECT agentId FROM agentExecutions WHERE id=?', (run,))[0][0]
                            observer = spawn(base + ['--json', 'agent', 'recover', sid, agent, run])
                        elif mode == 'local':
                            observer = spawn(base + ['--json', 'session', 'watch', sid])
                        if case not in ('unknown', 'cancel'):
                            gate.set()
                            until(lambda: state() == 'completed')
                        elif case == 'cancel':
                            until(lambda: cancels)
                        else:
                            time.sleep(0.5)
                    if mode == 'local':
                        for child in children:
                            if child.poll() is None:
                                child.terminate()
                                child.wait(timeout=15)
                    gate.set()
                    assert original_deadline() == before
                    expected = 2 if case.startswith('restart') or case in ('summary', 'child', 'workflow') else 1
                    assert len(posts) == expected, (mode, case, len(posts))
                    assert all(
                        p['background'] is True and p['stream'] == stream and p['future'] == [False, None, 0]
                        for p in posts
                    )
                    if case.startswith('restart') or case in ('child', 'workflow'):
                        assert tool in posts[-1]['input']
                        results = [i for i in posts[-1]['input'] if i.get('type') == 'function_call_output']
                        assert len(results) == 1 and 'stellar-background-proof' in results[0]['output']
                    if case == 'summary':
                        assert db('SELECT state FROM summaryPrograms WHERE runId=?', (run,)) == [('committed',)]
                    if case in ('unknown', 'cancel', 'expiry'):
                        assert not db('SELECT 1 FROM calls WHERE runId=?', (run,))
                    reports.append(
                        {
                            'host': mode,
                            'case': case,
                            'provider': 'loopback HTTP fixture',
                            'creates': len(posts),
                            'retrievals': len(gets),
                            'cancellations': len(cancels),
                            'originalDeadline': True,
                            'passed': True,
                        }
                    )
                    (args.evidence / (mode + '-' + case + '.json')).write_text(json.dumps(reports[-1], indent=2) + '\n')
                    print(json.dumps(reports[-1]), flush=True)
                finally:
                    gate.set()
                    for child in children:
                        if child.poll() is None:
                            child.terminate()
                            child.wait(timeout=15)
                    log.close()
                    provider.shutdown()
                    provider.server_close()
    (args.evidence / 'acceptance.json').write_text(json.dumps(reports, indent=2) + '\n')


if __name__ == '__main__':
    main()
