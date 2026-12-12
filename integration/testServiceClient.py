"""Run the packaged client against an isolated Armillarium, including a restart."""

import argparse
import http.server
import threading
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager, ExitStack

import serverKey


@contextmanager
def service(binary, config, environment):
    with config.with_suffix('.log').open('a') as log:
        process = subprocess.Popen([binary, 'serve', '--config', config], env=environment, stdout=log, stderr=log)
        try:
            address = json.loads(config.read_text())['Bind']
            host, port = address.split(':')
            for _ in range(200):
                if process.poll() is not None:
                    raise RuntimeError(config.with_suffix('.log').read_text())
                try:
                    with socket.create_connection((host, int(port)), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                raise TimeoutError('Armillarium did not start')
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                    raise


class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/embed':
            self.server.embeddings.append(body['input'])
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(dict(embeddings=[[0.5, 0.25]], prompt_eval_count=1)).encode())
            return
        self.server.requests.append(body)
        if body.get('n') == 2:
            return self.replyCandidates(body['messages'][-1]['role'] == 'tool')
        if body['messages'][-1]['role'] == 'tool':
            delta = {'content': 'Read completed.'}
            finish = 'stop'
        else:
            if body['messages'][-1]['content'] == 'Embed one word':
                name, arguments = 'CallCapability', dict(Binding='embed', Input=dict(Texts=['cold']))
            else:
                name, arguments = 'Read', dict(Path='value.txt')
            delta = {
                'tool_calls': [
                    {
                        'index': 0,
                        'id': name + '1',
                        'type': 'function',
                        'function': {'name': name, 'arguments': json.dumps(arguments)},
                    }
                ]
            }
            finish = 'tool_calls'
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        message = json.dumps({'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]})
        self.wfile.write(f'data: {message}\n\ndata: [DONE]\n\n'.encode())

    def replyCandidates(self, finished):
        choices = []
        for index, path in enumerate(['unselected.txt', 'value.txt']):
            message = {'role': 'assistant', 'content': f'finished branch {index}' if finished else ''}
            if not finished:
                message['tool_calls'] = [
                    dict(
                        id=f'Read{index}',
                        type='function',
                        function=dict(name='Read', arguments=json.dumps(dict(Path=path))),
                    )
                ]
            choices.append(dict(index=index, message=message, finish_reason='stop' if finished else 'tool_calls'))
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(
            json.dumps(
                dict(model='fixture', choices=choices, usage=dict(prompt_tokens=64, completion_tokens=8))
            ).encode()
        )


def chooseAfterRestart(client, restart, model):
    session = client('session', 'create', '--recipe', 'Picker', '--workspace', 'Test')['Id']
    run = client('run', 'start', session, 'Read selected source', '--key', 'Initial', '--detach')['Id']

    def selection(after):
        for _ in range(20):
            items = client('candidate', 'list', session, '--after', str(after))['Items']
            if items:
                return items[0]
            time.sleep(0.1)
        raise AssertionError(client('session', 'get', session)['Runs'])

    item = selection(0)
    restart()
    client(
        'candidate',
        'recover',
        session,
        run,
        item['AttemptId'],
        '--digest',
        item['ResultDigest'],
        '--key',
        'RecoverOnce',
    )
    for turn in range(2):
        if turn:
            item = selection(item['Sequence'])
        attempt = item['AttemptId']
        detail = client('candidate', 'get', session, attempt)
        chosen = next(c['Id'] for c in detail['Candidates'] if c['Index'] == 1)
        client('candidate', 'choose', session, attempt, chosen, '--digest', item['ResultDigest'])
    for _ in range(20):
        snapshot = client('session', 'get', session)
        if snapshot['Runs'][0]['State'] == 'Completed':
            break
        time.sleep(0.1)
    else:
        raise AssertionError(snapshot['Runs'])
    messages = json.dumps(snapshot['Messages'])
    assert 'finished branch 1' in messages and 'finished branch 0' not in messages
    assert len(model.requests) == 4
    history = model.requests[-1]['messages']
    results = [m for m in history if m['role'] == 'tool']
    assert len(results) == 1 and 'service-test-evidence' in results[0]['content']
    assert 'unselected.txt' not in json.dumps(history)


def coldCapability(client, publish, restart, model):
    # A fresh Host exercises lazy gateway validation on the session worker.
    instance = dict(Id='Ollama')
    publish(
        'Instances',
        **instance,
        Driver='Ollama',
        Endpoint=f'http://127.0.0.1:{model.server_port}',
        ResourceGroup='Embed',
        MaxConcurrency=1,
        Parameters={'ContextMeter': 'Utf8Estimate'},
    )
    publish('InstancePolicies', **instance, Instance=instance, Enabled=True)
    publish(
        'Capabilities',
        Id='Text.Embedding',
        Version='1.0.0',
        Streaming=False,
        SideEffect='None',
        InputSchema={'type': 'object'},
        ParametersSchema={'type': 'object'},
        OutputSchema={'type': 'object'},
    )
    publish(
        'CapabilityBindings',
        Id='Embed',
        Instance=instance,
        Capability=dict(Id='Text.Embedding'),
        Model='fixture',
        TimeoutSeconds=15,
        MaxOutputBytes=4096,
        Parameters={},
    )
    publish(
        'Recipes',
        Id='Embedder',
        ModelRoute=dict(Id='Chat'),
        CapabilityBindings=dict(embed=dict(Id='Embed')),
        Prompts=dict(System=dict(Mode='None')),
        Permissions=dict(AllowedTools=['CallCapability'], RequireApproval=[]),
        Budget=dict(MaxTurns=3, MaxOutputTokens=4096, TimeoutSeconds=45),
    )
    model.embeddings = []
    restart()
    session = client('session', 'create', '--recipe', 'Embedder', '--workspace', 'Test')['Id']
    client('run', 'start', session, 'Embed one word', '--key', 'Cold', stream=True)
    snapshot = client('session', 'get', session)
    assert snapshot['Runs'][0]['State'] == 'Completed', snapshot['Runs']
    assert model.embeddings == [['cold']], model.embeddings
    results = [b['ToolResult'] for m in snapshot['Messages'] for b in m['Blocks'] if 'ToolResult' in b]
    assert len(results) == 1 and results[0]['Name'] == 'CallCapability' and not results[0]['IsError'], results


def readWithApproval(root, client, restart):
    def publish(kind, **value):
        path = root / (kind + '.json')
        path.write_text(json.dumps(dict(Revision=1, **value)))
        return client('config', 'publish', kind, '--file', path)

    with http.server.ThreadingHTTPServer(('127.0.0.1', 0), Model) as model:
        model.requests = []
        thread = threading.Thread(target=model.serve_forever, daemon=True)
        thread.start()
        try:
            (root / 'work/value.txt').write_text('service-test-evidence')
            instance = {'Id': 'Fixture'}
            publish(
                'Instances',
                **instance,
                Driver='vLLM',
                Endpoint=f'http://127.0.0.1:{model.server_port}',
                ResourceGroup='Test',
                MaxConcurrency=2,
                Parameters={'ContextMeter': 'Utf8Estimate'},
            )
            publish(
                'Bindings',
                Id='Brain',
                Instance=instance,
                ProviderModel='fixture',
                ContextTokens=32768,
                MaxOutputTokens=1024,
                Capabilities=['Chat', 'Tools'],
                Parameters={},
                Recipe={'Version': '1', 'Profile': 'Agent'},
            )
            publish('InstancePolicies', **instance, Instance=instance, Enabled=True)
            publish(
                'Policies', Id='Policy', Retry=dict(MaxAttempts=1, AllowFallback=False), MaxQueueMs=1000, MaxQueued=16
            )
            publish(
                'Routes',
                Id='Chat',
                Enabled=True,
                Aliases=[],
                Strategy='Priority',
                Policy={'Id': 'Policy'},
                Requirements=dict(Capabilities=['Chat'], Profiles=['Agent'], ContinuationFormats=[]),
                Candidates=[
                    dict(Id='Brain', Target=dict(Kind='Model', Reference={'Id': 'Brain'}), Priority=0, Weight=1)
                ],
            )
            publish(
                'Recipes',
                Id='Reader',
                ModelRoute={'Id': 'Chat'},
                Prompts=dict(System=dict(Mode='None')),
                Permissions=dict(AllowedTools=['Read'], RequireApproval=['Read']),
                Budget=dict(MaxTurns=4, MaxOutputTokens=4096, TimeoutSeconds=60),
            )
            session = client('session', 'create', '--recipe', 'Reader', '--workspace', 'Test')['Id']

            def submit():
                return client('run', 'start', session, 'Read the file', '--key', 'Once', '--detach')

            events = client('run', 'start', session, 'Read the file', '--key', 'Once', stream=True)
            assert events[-1]['Type'] == 'Approval.Requested' and events[-1]['Payload']['Status'] == 'Pending'
            run = submit()
            pending = client('approval', 'list', session)
            assert len(pending) == 1 and len(model.requests) == 1, pending
            assert pending[0]['Id'] == events[-1]['Payload']['Id']
            client('approval', 'decide', pending[0]['Id'], 'approve')
            for _ in range(12):
                snapshot = client('session', 'get', session)
                if snapshot['Runs'][0]['State'] == 'Completed':
                    break
                time.sleep(0.1)
            else:
                raise AssertionError(snapshot['Runs'])
            assert submit()['Id'] == run['Id']
            assert len(model.requests) == 2
            assert 'service-test-evidence' in model.requests[1]['messages'][-1]['content']
            publish(
                'Bindings',
                Id='Pair',
                Instance=instance,
                ProviderModel='fixture',
                ContextTokens=32768,
                MaxOutputTokens=1024,
                Capabilities=['Chat', 'Tools'],
                Parameters={'n': 2, 'stream': False},
                Recipe={'Version': '1', 'Profile': 'Candidates', 'CandidateSelection': {'Kind': 'Manual'}},
            )
            publish(
                'Routes',
                Id='Choose',
                Enabled=True,
                Aliases=[],
                Strategy='Priority',
                Policy={'Id': 'Policy'},
                Requirements=dict(Capabilities=['Chat'], Profiles=['Candidates'], ContinuationFormats=[]),
                Candidates=[dict(Id='Pair', Target=dict(Kind='Model', Reference={'Id': 'Pair'}), Priority=0, Weight=1)],
            )
            publish(
                'Recipes',
                Id='Picker',
                ModelRoute={'Id': 'Choose'},
                Prompts=dict(System=dict(Mode='None')),
                Permissions=dict(AllowedTools=['Read'], RequireApproval=[]),
                Budget=dict(MaxTurns=4, MaxOutputTokens=4096, TimeoutSeconds=60),
            )
            chooseAfterRestart(client, restart, model)
            coldCapability(client, publish, restart, model)
            return session
        finally:
            model.shutdown()
            thread.join(timeout=5)


def access(root, client):
    assert client('model', 'list')['Items'] == []
    drivers = client('driver', 'list')['Items']
    # The HTTP catalog presents the family's chat and media drivers together.
    seed = next(d for d in drivers if d.get('Family') == 'Seed' and d['Id'] == 'Seed')
    assert {'Chat', 'Image.Generate', 'Video.Generate'}.issubset(seed['Capabilities'])
    client(
        'principal',
        'create',
        'Reader',
        '--name',
        'Reader',
        '--scope',
        'Models:Read',
        '--models',
        'none',
        '--recipes',
        'none',
        '--workspaces',
        'none',
    )
    issued = client('key', 'create', 'Reader', '--name', 'Fixture')
    identifier = issued['Key']['KeyId']
    token = root / 'reader.key'
    token.write_text(issued['Secret'])
    token.chmod(0o600)
    assert client('auth', 'whoami', credential=token)['Principal']['Id'] == 'Reader'
    assert client('key', 'list', 'Reader')['Items'][0]['KeyId'] == identifier
    assert client('key', 'revoke', 'Reader', identifier)['Status'] == 'Revoked'
    client('auth', 'whoami', credential=token, error='Auth.KeyRevoked')
    client(
        'key',
        'create',
        'Reader',
        '--name',
        'Excess',
        '--scope',
        'Sessions:Write',
        '--models',
        'none',
        '--recipes',
        'none',
        '--workspaces',
        'none',
        error='Auth.DelegationExceeded',
    )
    assert client('principal', 'disable', 'Reader')['Status'] == 'Disabled'


def research(root, client):
    assert 'Test' in client('research', 'providers')['EgressRefs']
    # Only publish and inspect the configuration. No search request leaves the fixture.
    definitions = [
        (
            'ResearchScopes',
            dict(
                Id='Scope',
                PublicWeb=False,
                AllowedOrigins=['http://127.0.0.1:9999'],
                AllowedPorts=[9999],
                EgressRef='Test',
                MaxRedirects=2,
                TimeoutMs=1000,
                MaxWireBytes=4096,
                MaxDecodedBytes=8192,
                MaxTextBytes=4096,
            ),
        ),
        (
            'SearchInstances',
            dict(
                Id='Engine',
                Provider='Searxng',
                Endpoint='http://127.0.0.1:9999/search',
                Scope={'Id': 'Scope'},
                MaxConcurrency=2,
            ),
        ),
        (
            'SearchRecipes',
            dict(
                Id='Native',
                Instance={'Id': 'Engine'},
                NativeParameters={'Query': {'language': 'la', 'engines': 'wikipedia', 'pageno': 2}},
                AllowedOverrides=['/Query/pageno'],
                AllowedDomains=[],
                BlockedDomains=[],
                MaxResults=10,
            ),
        ),
    ]
    for kind, definition in definitions:
        path = root / (kind + '.json')
        definition['Revision'] = 1
        path.write_text(json.dumps(definition))
        client('config', 'publish', kind, '--file', path)
        assert client('config', 'get', kind, definition['Id'], '--revision', '1') == definition


def memory(root, client):
    settings = root / 'archive.json'
    settings.write_text(
        json.dumps(
            dict(
                Id='Archive',
                Revision=1,
                Identity=dict(Authority=(root / 'data/host-id').read_text().strip(), SpaceId='Personal'),
                Scope=dict(Kind='Personal', Key='owner'),
                WorkspaceIds=['Test'],
                MaxSourceBytes=4096,
                MaxTotalBytes=65536,
                MaxVersions=100,
            )
        )
    )
    client('config', 'publish', 'MemoryArchives', '--file', settings)

    def call(action, *args):
        return client('memory', action, '--archive', 'Archive', '--workspace', 'Test', *args)

    text = 'Observation 41871.'
    note = root / 'note.txt'
    note.write_text(text)

    def ingest():
        return call('import', '--file', note, '--source', 'Note', '--key', 'ImportOnce')

    assert ingest() == ingest()
    settings.write_text(
        json.dumps(dict(OperationId='BuildOnce', Chunking=dict(MaxBytes=256, OverlapBytes=32, MaxChunks=64)))
    )
    job = call('rebuild', '--file', settings)
    for _ in range(20):
        items = call('status')['Indexes']['Items']
        if any(item['Id'] == job['Id'] and item['State'] == 'Ready' for item in items):
            break
        time.sleep(0.15)
    else:
        raise AssertionError(items)
    page = call('search', '--query', '41871', '--key', 'RecallOnce')
    assert any('41871' in item['Content'] for item in page['Items'])
    assert call('read', '--source', 'Note')['Document']['Content'] == text
    call('delete', '--source', 'Note', '--expected', '1', '--key', 'DeleteOnce')
    assert not call('search', '--query', '41871', '--key', 'RecallAgain')['Items']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--serverBinary', type=Path, required=True)
    args = parser.parse_args()
    server = args.serverBinary.resolve()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        env = {
            **os.environ,
            'HOME': directory,
            'XDG_CONFIG_HOME': str(root / 'config'),
            'XDG_STATE_HOME': str(root / 'state'),
        }
        env.pop('RUST_MIN_STACK', None)
        (root / 'work').mkdir()
        config = root / 'server.json'
        key = root / 'owner.key'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            address = f'127.0.0.1:{sock.getsockname()[1]}'
        config.write_text(
            json.dumps(
                dict(
                    Bind=address,
                    AllowLan=False,
                    BrowserKeyFile=str(root / 'browser.key'),
                    DataDir=str(root / 'data'),
                    ReadDescription='Read a file.',
                    CapabilityDescription='Call a capability by alias.',
                    ResearchEgress={'Test': {'Mode': 'Direct'}},
                    McpServers=[
                        dict(
                            Id='Offline',
                            ProtocolVersion='2025-11-25',
                            Transport=dict(Kind='StreamableHttp', Endpoint='http://127.0.0.1:1/mcp'),
                            Workspaces=['Test'],
                            TimeoutSeconds=1,
                            MaxConnections=1,
                            Tools=[],
                        )
                    ],
                    Workspaces={'Test': str(root / 'work')},
                )
            )
        )
        config.chmod(0o600)
        serverKey.issue(server, config, key)

        def client(*command, error=None, credential=key, stream=False):
            result = subprocess.run(
                [args.binary.resolve(), '--json', '--server', 'http://' + address, '--key-file', credential, *command],
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if error:
                assert result.returncode != 0 and json.loads(result.stdout)['Error']['Code'] == error, (
                    result.returncode,
                    result.stderr,
                )
            else:
                assert result.returncode == 0, (command[:3], result.returncode, json.loads(result.stdout).get('Error'))
                if stream:
                    return [json.loads(line) for line in result.stdout.splitlines()]
                return json.loads(result.stdout)

        client('--local', 'unused', 'session', 'list', error='Argument.Usage')
        client(
            'memory',
            'relay',
            '--from-local',
            'unused',
            '--archive',
            'Target',
            '--workspace',
            'Test',
            '--from-archive',
            'Source',
            '--from-workspace',
            'Work',
            '--grant',
            'Grant',
            '--key',
            'Relay',
            error='Argument.Usage',
        )
        with ExitStack() as stack:

            def restart():
                stack.close()
                stack.enter_context(service(server, config, env))

            restart()
            identity = client('auth', 'whoami')
            assert identity['Principal']['Id'] == 'owner' and identity['Credential']['Kind'] != 'LocalOwner'
            assert client('session', 'list') == []
            (connection,) = client('mcp', 'list')['Items']
            assert connection['Id'] == 'Offline' and 'Endpoint' not in connection
            client('mcp', 'probe', 'Missing', error='Mcp.Unknown')
            client('mcp', 'probe', 'Offline', error='Mcp.Transport')
            duplicate = subprocess.run([server, 'serve', '--config', config], capture_output=True, env=env, timeout=10)
            assert duplicate.returncode != 0
            assert client('session', 'list') == []
            research(root, client)
            access(root, client)
            memory(root, client)
            session = readWithApproval(root, client, restart)
            assert client('auth', 'whoami') == identity
            assert client('session', 'get', session)['Runs'][0]['State'] == 'Completed'
        print(
            'Client access, MCP, research, memory, approval, idempotency, candidate recovery and cold capability admission passed.'
        )


if __name__ == '__main__':
    main()
