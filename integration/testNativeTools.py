#!/usr/bin/env python3
"""Exercise hosted tools/media through isolated embedded and HTTP Hosts.
The provider is an HTTP fixture; this is not cloud service acceptance.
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

PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
ITEMS = [
    {'type': 'web_search_call', 'id': 'ws1', 'status': 'completed', 'action': {'type': 'search', 'query': 'source'}},
    {
        'type': 'file_search_call',
        'id': 'fs1',
        'status': 'completed',
        'queries': ['source'],
        'results': [{'text': 'private hosted evidence', 'score': 0.9}],
    },
    {'type': 'image_generation_call', 'id': 'img1', 'status': 'completed', 'result': PNG, 'output_format': 'png'},
    {
        'type': 'function_call',
        'id': 'fc1',
        'call_id': 'read1',
        'status': 'completed',
        'name': 'Read',
        'arguments': '{"path":"proof.txt"}',
    },
]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binary', type=Path, required=True)
    p.add_argument('--serverBinary', type=Path, required=True)
    p.add_argument('--evidence', type=Path, required=True)
    args = p.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    reports = []
    for mode in ('local', 'remote'):
        requests = []

        class Provider(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                assert self.path == '/v1/responses'
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append(body)
                output = (
                    ITEMS
                    if len(requests) == 1
                    else [
                        {
                            'type': 'message',
                            'id': 'msg1',
                            'role': 'assistant',
                            'content': [{'type': 'output_text', 'text': 'Read stellar-native-729.'}],
                        }
                    ]
                )
                value = {
                    'object': 'response',
                    'id': 'resp_fixture',
                    'status': 'completed',
                    'output': output,
                    'usage': {'input_tokens': 100, 'output_tokens': 8},
                }
                data = (
                    'data: '
                    + json.dumps({'type': 'response.completed', 'sequence_number': 0, 'response': value})
                    + '\n\n'
                ).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        provider = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Provider)
        threading.Thread(target=provider.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory(prefix='native-tools-', dir=args.evidence) as tmp:
            root = Path(tmp).resolve()
            (root / 'proof.txt').write_text('stellar-native-729\n')
            config = {
                'dataDir': str(root / 'data'),
                'workspaces': {'work': str(root)},
                'readDescription': 'Read the relative UTF-8 file.',
            }
            cfg = root / 'host.json'
            env = {**os.environ, 'XDG_CONFIG_HOME': str(root / 'preferences'), 'XDG_STATE_HOME': str(root / 'state')}
            process = None
            log = (args.evidence / f'{mode}-server.log').open('w')
            if mode == 'local':
                base = [str(args.binary.resolve()), '--local', str(cfg)]
            else:
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1', 0))
                    port = sock.getsockname()[1]
                token = root / 'token'
                config.update(
                    bind=f'127.0.0.1:{port}',
                    browserKeyFile=str(root / 'browser.key'),
                    allowLan=False,
                    allowedOrigins=[],
                )
                base = [str(args.binary.resolve()), '--server', f'http://127.0.0.1:{port}', '--keyFile', str(token)]
            cfg.write_text(json.dumps(config))
            cfg.chmod(0o600)

            def start():
                nonlocal process
                serverKey.issue(args.serverBinary.resolve(), cfg, token)
                process = subprocess.Popen(
                    [str(args.serverBinary.resolve()), 'serve', '--config', str(cfg)], env=env, stdout=log, stderr=log
                )
                for _ in range(200):
                    assert process.poll() is None, 'HTTP Host stopped'
                    try:
                        req = urllib.request.Request(
                            f'http://127.0.0.1:{port}/api/v2/health',
                            headers={'Authorization': 'Bearer ' + token.read_text(), 'Armillary-Protocol': '2.0'},
                        )
                        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=1) as r:
                            if json.load(r)['storageReady']:
                                return
                    except OSError:
                        time.sleep(0.05)
                raise AssertionError('Host readiness timeout')

            def stop():
                nonlocal process
                if process:
                    process.terminate()
                    process.wait(timeout=30)
                    process = None

            def cli(*command):
                r = subprocess.run(base + ['--json', *command], env=env, capture_output=True, text=True, timeout=120)
                assert r.returncode == 0, (command[0], r.stdout, r.stderr)
                text = r.stdout.lstrip()
                values = []
                decoder = json.JSONDecoder()
                while text:
                    value, end = decoder.raw_decode(text)
                    values.append(value)
                    text = text[end:].lstrip()
                return values[0] if len(values) == 1 else values

            def publish(kind, value):
                path = root / 'config.json'
                path.write_text(json.dumps(value))
                cli('config', 'publish', kind, '--file', str(path))

            try:
                if mode == 'remote':
                    start()
                publish(
                    'instances',
                    {
                        'id': 'provider',
                        'revision': 1,
                        'driver': 'OpenAI',
                        'endpoint': f'http://127.0.0.1:{provider.server_port}',
                        'resourceGroup': 'fixture',
                        'maxConcurrency': 1,
                        'parameters': {'contextMeter': 'utf8Estimate'},
                    },
                )
                tools = [
                    {'type': 'web_search', 'filters': {'allowed_domains': ['example.org']}},
                    {'type': 'file_search', 'vector_store_ids': ['vs_private']},
                    {'type': 'image_generation', 'output_format': 'png'},
                ]
                binding = {
                    'id': 'brain',
                    'revision': 1,
                    'instance': {'id': 'provider', 'revision': 1},
                    'providerModel': 'fixture',
                    'contextTokens': 32768,
                    'maxOutputTokens': 128,
                    'capabilities': ['chat', 'tools'],
                    'parameters': {'stream': True, 'tools': tools, 'future': [False, None, 0]},
                    'recipe': {'version': '1', 'profile': 'media'},
                }
                publish('bindings', binding)
                chatRoute = publishChatRoute(
                    publish, 'fixtureChat', binding['id'], binding['instance']['id'], binding['recipe']['profile']
                )
                recipe = {
                    'id': 'agent',
                    'revision': 1,
                    'modelRoute': chatRoute,
                    'prompts': {'system': {'mode': 'none'}},
                    'permissions': {
                        'allowedTools': ['Read'],
                        'requireApproval': [],
                        'nativeTools': [{'driver': 'OpenAI', 'tool': t['type']} for t in tools],
                    },
                    'budget': {'maxTurns': 4, 'maxOutputTokens': 1024, 'timeoutSeconds': 60},
                }
                publish('recipes', recipe)
                session = cli('session', 'create', '--recipe', 'agent', '--workspace', 'work')['id']
                cli('run', 'start', session, 'Read proof.txt and create evidence.')
                assert len(requests) == 2
                binding['revision'] = 2
                binding['parameters']['future'] = ['changed']
                publish('bindings', binding)
                if mode == 'remote':
                    stop()
                    start()
                assert len(requests) == 2
                cli('run', 'start', session, 'Continue from the original evidence.')
                assert len(requests) == 3
                for request in requests:
                    assert request['future'] == [False, None, 0]
                    assert request['tools'][1:] == tools
                for request in requests[1:]:
                    assert all(item in request['input'] for item in ITEMS)
                    results = [i for i in request['input'] if i.get('type') == 'function_call_output']
                    assert len(results) == 1 and 'stellar-native-729' in results[0]['output']
                with sqlite3.connect(f'file:{root}/data/armillarium.sqlite3?mode=ro', uri=True) as db:
                    artifacts = [
                        json.loads(row[0])
                        for row in db.execute('SELECT body FROM artifacts WHERE sessionId=?', (session,))
                    ]
                    media = [a for a in artifacts if a['mediaType'] == 'image/png']
                    assert len(media) == 1 and media[0]['ownerSessionId'] == session
                    image = (root / 'data/artifacts' / media[0]['sha256']).read_bytes()
                    assert image.startswith(b'\x89PNG\r\n\x1a\n')
                    calls = [
                        json.loads(r[0])
                        for r in db.execute("SELECT body FROM gatewayAttempts WHERE consumer='deferent.generate'")
                    ]
                    assert len(calls) == 3 and all(a['state'] == 'settled' for a in calls)
                reports.append(
                    {
                        'host': mode,
                        'provider': 'HTTP fixture',
                        'inferenceCalls': len(requests),
                        'nativeContinuation': True,
                        'sessionMedia': len(media),
                        'frozenRecipe': True,
                        'settledCalls': len(calls),
                    }
                )
            finally:
                stop()
                log.close()
                provider.shutdown()
                provider.server_close()
    (args.evidence / 'acceptance.json').write_text(json.dumps(reports, indent=2) + '\n')
    print(json.dumps(reports, indent=2))


if __name__ == '__main__':
    main()
