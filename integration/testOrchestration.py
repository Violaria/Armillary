#!/usr/bin/env python3
"""Run the published orchestration example through both Hosts with a fixture provider."""

from fixtures.modelRoute import publishChatRoute
import argparse
import hashlib
import http.server
import json
import os
from pathlib import Path
import serverKey
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/Client/tools'))
from ptyTerminal import Screen


class Provider(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        messages = body['messages']
        system = next((m['content'] for m in messages if m['role'] == 'system'), '')
        user = next(m['content'] for m in messages if m['role'] == 'user')
        tool = None
        if system.startswith('根据用户任务'):
            if messages[-1]['role'] == 'tool':
                text = 'README.md: Armillary coordinates agents and tools through Escapement.'
            else:
                tool = ('Read', {'path': 'README.md'})
        elif system.startswith('输入是 JSON，含 task、evidence、draft'):
            value = json.loads(user)
            old = re.search(r'Draft (\d+)', value['draft'])
            text = f'Draft {int(old[1]) + 1 if old else 1}: Armillary coordinates agents and tools.'
        elif system.startswith('输入是 JSON，含 task、evidence 和 draft'):
            value = json.loads(user)
            case = value['task'].split('case=')[1].split()[0]
            approved = case == 'first' or case == 'second' and 'Draft 2:' in value['draft']
            text = json.dumps(
                {'approved': approved, 'revisionRequests': [] if approved else ['Clarify the workflow entry point.']}
            )
            if case == 'invalid':
                text = '{"approved":true,"approved":false,"revisionRequests":[]}'
        elif messages[-1]['role'] == 'tool':
            text = 'Accepted.'
        else:
            task = json.loads(user)
            tool = (task['tool'], task['arguments'])
        if tool:
            delta = {
                'tool_calls': [
                    {
                        'index': 0,
                        'id': uuid.uuid4().hex,
                        'type': 'function',
                        'function': {'name': tool[0], 'arguments': json.dumps(tool[1])},
                    }
                ]
            }
        else:
            delta = {'content': text}
        data = (
            'data: '
            + json.dumps(
                {
                    'choices': [{'index': 0, 'delta': delta, 'finish_reason': 'tool_calls' if tool else 'stop'}],
                    'usage': {'completion_tokens': 7},
                }
            )
            + '\n\ndata: [DONE]\n\n'
        ).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--serverBinary', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--browser', action='store_true')
    parser.add_argument(
        '--realModel',
        action='store_true',
        help='Read the configured local model endpoint and credential reference without changing the service.',
    )
    parser.add_argument('--hosts', nargs='+', choices=['local', 'remote'], default=['local', 'remote'])
    parser.add_argument(
        '--cases',
        nargs='+',
        choices=['first', 'second', 'exhausted', 'invalid'],
        default=['first', 'second', 'exhausted', 'invalid'],
    )
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    provider = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Provider)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    reports = []
    try:
        for mode in args.hosts:
            run_host(args, mode, f'http://127.0.0.1:{provider.server_port}', reports)
    finally:
        provider.shutdown()
        provider.server_close()
        (args.evidence / 'orchestration.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2) + '\n')


def run_host(args, mode, endpoint, reports):
    with tempfile.TemporaryDirectory(prefix=f'orchestration-{mode}-', dir=args.evidence) as temporary:
        root = Path(temporary)
        (root / 'README.md').write_text('Armillary coordinates agents and tools through Escapement.\n')
        config = {
            'dataDir': str(root / 'data'),
            'workspaces': {'project': str(root)},
            'readDescription': 'Read workspace documentation.',
            'jobs': {
                'workflowDescription': 'Submit an approved escapement workflow.',
                'maxConcurrent': 2,
                'maxActivePerSession': 4,
                'descriptions': {
                    'StartJob': 'Start a workflow.',
                    'GetJob': 'Inspect a Job.',
                    'CancelJob': 'Cancel a Job.',
                },
            },
        }
        instance = {
            'id': 'fixture',
            'revision': 1,
            'driver': 'vLLM',
            'endpoint': endpoint,
            'resourceGroup': 'fixture',
            'maxConcurrency': 2,
            'parameters': {'contextMeter': 'utf8Estimate'},
        }
        model = 'fixture'
        if args.realModel:
            deployed = json.loads(Path('/opt/Armillarium/config/server.json').read_text())
            with sqlite3.connect(f'file:{deployed["dataDir"]}/armillarium.sqlite3?mode=ro', uri=True) as database:
                binding = json.loads(
                    database.execute(
                        "SELECT body FROM configs WHERE kind='bindings' AND id='esmeralda' ORDER BY revision DESC LIMIT 1"
                    ).fetchone()[0]
                )
                selected = json.loads(
                    database.execute(
                        "SELECT body FROM configs WHERE kind='instances' AND id=? AND revision=?",
                        (binding['instance']['id'], binding['instance']['revision']),
                    ).fetchone()[0]
                )
            instance['endpoint'] = selected['endpoint']
            model = binding['providerModel']
            if selected.get('secretRef'):
                instance['secretRef'] = 'model'
                config['secrets'] = {'model': deployed['secrets'][selected['secretRef']]}
        env = {
            **os.environ,
            'XDG_CONFIG_HOME': str(root / 'settings'),
            'XDG_STATE_HOME': str(root / 'state'),
            'TERM': 'xterm-256color',
        }
        path = root / 'host.json'
        server = None
        log = None
        token = root / 'auth.token'
        url = None
        if mode == 'local':
            base = [str(args.binary.resolve()), '--local', str(path)]
        else:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            url = f'http://127.0.0.1:{port}'
            config.update(
                bind=f'127.0.0.1:{port}',
                browserKeyFile=str(root / 'browser.key'),
                allowLan=False,
                allowedOrigins=[],
                webDirectory=str(ROOT / 'src/Client/dist/web'),
            )
            base = [str(args.binary.resolve()), '--server', url, '--keyFile', str(token)]
        path.write_text(json.dumps(config))
        path.chmod(0o600)

        def cli(*arguments, okay=True, human=None):
            command = base + (['--json'] if human is None else ['--lang', human]) + list(arguments)
            result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
            if not okay:
                assert result.returncode != 0
                return
            assert result.returncode == 0, result.stdout + result.stderr
            return json.loads(result.stdout) if human is None else result.stdout

        def publish(kind, body):
            file = root / 'publish.json'
            file.write_text(json.dumps(body))
            cli('config', 'publish', kind, '--file', str(file))

        def rows(session, table):
            assert table in ['runs', 'jobs', 'approvals']
            with sqlite3.connect(f'file:{root}/data/armillarium.sqlite3?mode=ro', uri=True) as database:
                database.row_factory = sqlite3.Row
                return [
                    dict(row)
                    for row in database.execute(f'SELECT * FROM {table} WHERE sessionId=? ORDER BY rowid', (session,))
                ]

        try:
            if mode == 'remote':
                log = (args.evidence / 'orchestration-server.log').open('w')
                serverKey.issue(args.serverBinary.resolve(), path, token)
                server = subprocess.Popen(
                    [str(args.serverBinary.resolve()), 'serve', '--config', str(path)], stdout=log, stderr=log
                )
                for _ in range(200):
                    assert server.poll() is None, 'Isolated server stopped; see orchestration-server.log'
                    try:
                        request = urllib.request.Request(
                            url + '/api/v2/health',
                            headers={'Authorization': 'Bearer ' + token.read_text(), 'Armillary-Protocol': '2.0'},
                        )
                        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                            request, timeout=1
                        ) as response:
                            assert json.load(response)['storageReady']
                        break
                    except (OSError, AssertionError):
                        time.sleep(0.05)
                else:
                    raise AssertionError('Readiness timeout')
            publish('instances', instance)
            publish(
                'bindings',
                {
                    'id': 'esmeralda',
                    'revision': 1,
                    'instance': {'id': 'fixture', 'revision': 1},
                    'providerModel': model,
                    'contextTokens': 65536,
                    'maxOutputTokens': 4096,
                    'capabilities': ['chat'],
                    'parameters': {},
                    'recipe': {'version': '1', 'profile': 'agent'},
                },
            )
            publishChatRoute(publish, 'exampleChat', 'esmeralda', 'fixture', 'agent')
            for item in json.loads((ROOT / 'integration/examples/workflowOrchestration/catalog.json').read_text()):
                publish(item['kind'], item['body'])
            kinds = {node['kind'] for node in cli('workflow', 'nodes')['items']}
            assert {'loop', 'transform', 'validateResult'} <= kinds
            cases = (
                [('real', 'zh-Hans')]
                if args.realModel
                else [('first', 'en'), ('second', 'zh-Hans'), ('exhausted', 'la'), ('invalid', 'zh-Hans')]
            )
            for case, language in cases:
                if not args.realModel and case not in args.cases:
                    continue
                session = cli(
                    'session',
                    'create',
                    '--recipe',
                    'escapementOrchestrator',
                    '--revision',
                    '3',
                    '--workspace',
                    'project',
                )['id']
                frozen = cli('session', 'get', session)['configSnapshot']
                request = json.loads((ROOT / 'integration/examples/workflowOrchestration/request.json').read_text())
                if not args.realModel:
                    request['input']['input']['task'] = f'case={case} Read README.md and introduce Armillary.'
                terminal = Screen(base + ['--lang', language, 'session', 'open', session], env)
                try:
                    terminal.until(lambda: session.encode() in terminal.output)
                    prompt = json.dumps({'tool': 'StartJob', 'arguments': request})
                    if args.realModel:
                        prompt = (
                            'Call StartJob exactly once with these arguments, then briefly acknowledge acceptance. Do not poll or retry: '
                            + json.dumps(request)
                        )
                    terminal.paste(prompt, shown='StartJob')
                    terminal.send(b'\x13')
                    terminal.until(
                        lambda: any(row['state'] == 'pending' for row in rows(session, 'approvals')),
                        timeout=180 if args.realModel else 45,
                    )
                    approval = json.loads(
                        next(row for row in rows(session, 'approvals') if row['state'] == 'pending')['body']
                    )
                    assert approval['preview']['job']['prepared']['workflowBudget'] == {
                        'maxTurns': 10,
                        'maxOutputTokens': 32768,
                    }
                    terminal.drain(0.4)
                    terminal.send(b'\x1b[17~')
                    terminal.drain(0.4)
                    terminal.send('a')
                    terminal.until(
                        lambda: rows(session, 'jobs') and rows(session, 'jobs')[0]['state'] in ['completed', 'failed'],
                        timeout=600 if args.realModel else 60,
                    )
                    terminal.until(
                        lambda: rows(session, 'runs')[-1]['state'] == 'completed',
                        timeout=120 if args.realModel else 30,
                    )
                    terminal.finish()
                finally:
                    (args.evidence / f'{mode}-{case}-{language}.ansi').write_bytes(terminal.output)
                    terminal.close()
                job = cli('job', 'get', session, rows(session, 'jobs')[0]['id'])
                (args.evidence / f'{mode}-{case}-job.json').write_text(
                    json.dumps(job, ensure_ascii=False, indent=2) + '\n'
                )
                assert cli('session', 'get', session)['configSnapshot'] == frozen
                if case == 'invalid':
                    assert job['summary']['state'] == 'failed', job
                    assert any(
                        step.get('error', {}).get('code') == 'workflow.resultJson' for step in job['workflowSteps']
                    ), job
                else:
                    assert job['summary']['state'] == 'completed', f'{mode}-{case}: see saved Job observation'
                    iterations = (
                        len(job['workflowIterations'])
                        if args.realModel
                        else {'first': 1, 'second': 2, 'exhausted': 3}[case]
                    )
                    assert 1 <= iterations <= 3
                    assert len(job['workflowIterations']) == iterations
                    assert len(job['workflowSteps']) == 6 + 5 * iterations
                    assert all(step['attempt'] == 1 for step in job['workflowSteps'])
                    if not args.realModel:
                        assert job['workflowBudget']['turns'] == 2 + 2 * iterations
                        assert job['workflowBudget']['chargedTokens'] == 7 * (2 + 2 * iterations)
                    assert job['workflowBudget']['turns'] <= 10
                    assert job['workflowBudget']['chargedTokens'] <= 32768
                    result = job['outcome']['artifacts'][0]
                    destination = args.evidence / f'{mode}-{case}-result.json'
                    cli('artifact', 'export', session, result['id'], '--file', str(destination))
                    assert hashlib.sha256(destination.read_bytes()).hexdigest() == result['sha256']
                    output = json.loads(destination.read_text())
                    assert output['status'] in ['completed', 'exhausted']
                    if not args.realModel:
                        assert output['status'] == ('exhausted' if case == 'exhausted' else 'completed')
                    assert (output['approvedResult'] is None) == (output['status'] == 'exhausted')
                    other = cli(
                        'session',
                        'create',
                        '--recipe',
                        'escapementOrchestrator',
                        '--revision',
                        '3',
                        '--workspace',
                        'project',
                    )['id']
                    cli('job', 'get', other, job['summary']['id'], okay=False)
                    cli('workflow', 'activity', other, job['summary']['id'], 'refine/iterations/0/write', okay=False)
                    cli('artifact', 'export', other, result['id'], '--file', str(root / 'foreign.json'), okay=False)
                    for lang in ['en', 'zh-Hans', 'la']:
                        text = cli('job', 'get', session, job['summary']['id'], human=lang)
                        assert {
                            'en': 'Shared Workflow Budget',
                            'zh-Hans': '工作流共同预算',
                            'la': 'Sumptus Communes Ordinis Operum',
                        }[lang] in text
                    if args.browser and mode == 'remote' and case == 'second':
                        subprocess.run(
                            ['node', str(ROOT / 'src/Client/tools/testOrchestrationBrowser.mjs')],
                            env={
                                **env,
                                'CAP_TEST_URL': url,
                                'CAP_TEST_TOKEN': str(token),
                                'CAP_TEST_SESSION': session,
                                'CAP_TEST_EVIDENCE': str(args.evidence),
                                'FLOW_TEST_JOB': job['summary']['id'],
                            },
                            check=True,
                        )
                reports.append(
                    {
                        'host': mode,
                        'case': case,
                        'language': language,
                        'state': job['summary']['state'],
                        'iterations': len(job['workflowIterations']),
                        'budget': job['workflowBudget'],
                        'provider': model if args.realModel else 'isolated HTTP fixture',
                        'passed': True,
                    }
                )
                print(mode, case, 'passed', flush=True)
        finally:
            if server:
                server.terminate()
                server.wait(timeout=20)
            if log:
                log.close()


if __name__ == '__main__':
    main()
