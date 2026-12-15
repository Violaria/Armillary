"""Run a throwaway release instance for readmeScreenshots.mjs. Only stdin/stdout control it."""

import base64
import fcntl
import http.server
import json
import os
import pty
import secrets
import select
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
from contextlib import ExitStack
from pathlib import Path

from testServiceClient import service


class Inference(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = json.dumps(
            {
                'object': 'list',
                'data': [
                    {'id': name, 'object': 'model', 'owned_by': 'InferenceLab', 'created': 0}
                    for name in ['Qwen3-32B', 'Qwen3-8B']
                ],
            }
        ).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        messages = json.loads(self.rfile.read(int(self.headers['Content-Length'])))['messages']
        if messages[-1]['role'] == 'tool':
            delta = {
                'content': '## 批量推理对照结果\n\n将并发从 **8** 提到 **16** 后，吞吐量从 1,280 增至 1,856 tokens/s，提升 **45%**。P95 首字延迟从 310 ms 增至 480 ms。\n\n- 交互请求要求 P95 低于 400 ms，建议保留并发 8。\n- 离线任务可使用并发 16，单独设置队列。\n\n数据来自工作区的 `benchmark.csv`，两轮测试使用相同的输入集。'
            }
            finish = 'stop'
        else:
            delta = {
                'tool_calls': [
                    {
                        'index': 0,
                        'id': 'ReadBench',
                        'type': 'function',
                        'function': {'name': 'Read', 'arguments': json.dumps({'Path': 'benchmark.csv'})},
                    }
                ]
            }
            finish = 'tool_calls'
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        chunk = json.dumps(
            {
                'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}],
                'usage': {'prompt_tokens': 1586, 'completion_tokens': 184, 'total_tokens': 1770},
            }
        )
        self.wfile.write(f'data: {chunk}\n\ndata: [DONE]\n\n'.encode())


def main():
    release = Path(sys.argv[1]).resolve()
    server = release / 'bin/armillarium'
    binary = release / 'client/armillary'
    with tempfile.TemporaryDirectory(prefix='arm-readme-') as path, ExitStack() as stack:
        root = Path(path)
        env = {
            'HOME': path,
            'XDG_CONFIG_HOME': path + '/config',
            'XDG_STATE_HOME': path + '/state',
            'PATH': '/usr/bin:/bin',
            'LANG': 'C.UTF-8',
            'TERM': 'xterm-256color',
            'COLORTERM': 'truecolor',
            'RUST_LOG': 'error',
        }
        work = root / 'work'
        work.mkdir()
        (work / 'benchmark.csv').write_text('concurrency,tokens_per_second,ttft_p95_ms\n8,1280,310\n16,1856,480\n')
        config = root / 'server.json'
        key = root / 'access'
        with socket.socket() as port:
            port.bind(('127.0.0.1', 0))
            address = f'127.0.0.1:{port.getsockname()[1]}'
        origin = 'http://' + address
        config.write_text(
            json.dumps(
                {
                    'Bind': address,
                    'AllowLan': False,
                    'AllowedOrigins': [origin],
                    'WebDirectory': str(release / 'web'),
                    'BrowserKeyFile': str(root / 'browser.key'),
                    'DataDir': str(root / 'data'),
                    'ReadDescription': 'Read a workspace file.',
                    'CapabilityDescription': 'Call a capability.',
                    'Workspaces': {'InferenceLab': str(work)},
                    'Triggers': {'MaxActive': 4},
                }
            )
        )
        config.chmod(0o600)
        password = secrets.token_urlsafe(30)

        def admin(*args, stdin=None):
            r = subprocess.run(
                [server, *args, '--config', config],
                env=env,
                cwd=root,
                input=stdin,
                text=True,
                capture_output=True,
                timeout=20,
                check=False,
            )
            if r.returncode:
                raise RuntimeError((args[:2], r.stderr[:220]))
            return r.stdout

        admin('principal', 'create', '--id', 'owner', '--name', 'Inference Lab')
        issued = admin('key', 'create', '--principal', 'owner', '--name', 'Workbench').strip().splitlines()
        key.write_text(issued[-1])
        key.chmod(0o600)
        identifier = issued[0].split()[-1]
        admin('login', 'set', '--account', 'demo', '--key', identifier, stdin=password + '\n')
        stack.enter_context(service(server, config, env))
        model = stack.enter_context(http.server.ThreadingHTTPServer(('127.0.0.1', 0), Inference))
        threading.Thread(target=model.serve_forever, daemon=True).start()
        stack.callback(model.shutdown)
        cli = [str(binary), '--server', origin, '--key-file', str(key), '--lang', 'zh-Hans']

        def client(*args, stream=False):
            r = subprocess.run(
                [*cli, '--json', *args], cwd=root, env=env, capture_output=True, text=True, timeout=25, check=False
            )
            if r.returncode:
                raise RuntimeError((args[:2], r.returncode))
            return [json.loads(l) for l in r.stdout.splitlines()] if stream else json.loads(r.stdout)

        def publish(kind, **values):
            doc = root / (kind + '.json')
            doc.write_text(json.dumps(dict(Revision=1, **values)))
            return client('config', 'publish', kind, '--file', doc)

        publish(
            'Quotas',
            Id='Research',
            Enabled=True,
            Limits=[
                {
                    'Id': 'Monthly',
                    'Metric': 'Cost',
                    'Unit': 'Currency',
                    'Limit': '200',
                    'PeriodSeconds': 2678400,
                    'PeriodAnchorUnixMs': 0,
                    'TimeZone': 'UTC',
                    'Currency': 'USD',
                    'Calendar': 'Month',
                }
            ],
        )
        for i, (name, provider) in enumerate([('Orion', 'Qwen3-32B'), ('Lyra', 'Qwen3-8B')]):
            instance = {'Id': name}
            publish(
                'Instances',
                **instance,
                Driver='vLLM',
                Endpoint=f'http://127.0.0.1:{model.server_port}',
                ResourceGroup=name,
                MaxConcurrency=8 if not i else 16,
                Parameters={'ContextMeter': 'Utf8Estimate'},
            )
            publish(
                'InstancePolicies',
                **instance,
                Instance=instance,
                Enabled=True,
                **({'QuotaGroup': {'Id': 'Research'}} if i else {}),
            )
            publish(
                'Bindings',
                Id=name + 'Chat',
                Instance=instance,
                ProviderModel=provider,
                ContextTokens=131072,
                MaxOutputTokens=4096,
                Capabilities=['Chat', 'Tools'],
                Parameters={},
                Recipe={'Version': '1', 'Profile': 'Agent'},
            )
        publish(
            'Policies',
            Id='Interactive',
            Retry={'MaxAttempts': 1, 'AllowFallback': False},
            MaxQueueMs=3000,
            MaxQueued=16,
        )
        for route, modelname in [('Analysis', 'OrionChat'), ('Summary', 'LyraChat')]:
            publish(
                'Routes',
                Id=route,
                Enabled=True,
                Aliases=[],
                Strategy='Priority',
                Policy={'Id': 'Interactive'},
                Requirements={'Capabilities': ['Chat'], 'Profiles': ['Agent'], 'ContinuationFormats': []},
                Candidates=[
                    {
                        'Id': modelname,
                        'Target': {'Kind': 'Model', 'Reference': {'Id': modelname}},
                        'Priority': 0,
                        'Weight': 1,
                    }
                ],
            )
        for recipe in ['Reviewer', 'Benchmark']:
            publish(
                'Recipes',
                Id=recipe,
                ModelRoute={'Id': 'Analysis'},
                Prompts={'System': {'Mode': 'None'}},
                Permissions={'AllowedTools': ['Read'], 'RequireApproval': ['Read'] if recipe == 'Reviewer' else []},
                Budget={'MaxTurns': 6, 'MaxOutputTokens': 8192, 'TimeoutSeconds': 90},
            )
        publish(
            'RecipeFamilies',
            Id='Inference',
            Root={
                'ModelRoute': {'Id': 'Analysis'},
                'Prompts': {'System': {'Mode': 'None'}},
                'Permissions': {'AllowedTools': ['Read', 'Glob', 'Grep'], 'RequireApproval': []},
                'Budget': {'MaxTurns': 6, 'MaxOutputTokens': 8192, 'TimeoutSeconds': 90},
            },
            Branches={'Summary': {'ModelRoute': {'Id': 'Summary'}}},
        )
        for recipe, title in [
            ('Reviewer', '审阅批处理脚本'),
            ('Reviewer', '复核推理并发基准'),
            ('Benchmark', '显存占用与吞吐量'),
            ('Benchmark', '推理并发基准分析'),
        ]:
            session = client('session', 'create', '--recipe', recipe, '--workspace', 'InferenceLab')['Id']
            client('session', 'rename', session, '--name', title)
            if title == '复核推理并发基准':
                pending = session
        question = (
            '请读取 benchmark.csv，对比两组并发的吞吐量和 P95 首字延迟。交互请求的延迟预算为 400 ms，应该怎样分配负载？'
        )
        client('run', 'start', session, question, '--key', 'Compare', '--detach')
        for _ in range(90):
            snap = client('session', 'get', session)
            state = snap['Runs'][0]['State']
            if state == 'Completed':
                break
            if state not in ['Running', 'Pending', 'Queued', 'Active', 'Accepted', 'InProgress']:
                raise RuntimeError(state)
            time.sleep(0.1)
        else:
            raise RuntimeError('Demo run did not finish')
        client('run', 'start', pending, '请先读取 benchmark.csv，核对推理并发基准。', '--key', 'Audit', '--detach')
        client('session', 'select', session)
        print(json.dumps({'origin': origin, 'password': password}), flush=True)
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 36, 126, 0, 0))
        proc = subprocess.Popen(cli, env=env, cwd=root, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        stack.callback(os.close, master)

        def stop_terminal():
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

        stack.callback(stop_terminal)
        for line in sys.stdin:
            msg = json.loads(line)
            if msg.get('write'):
                os.write(master, msg['write'].encode())
            deadline = time.monotonic() + msg.get('wait', 1)
            data = bytearray()
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.08)[0]:
                    data.extend(os.read(master, 65536))
            print(json.dumps({'data': base64.b64encode(data).decode()}), flush=True)


if __name__ == '__main__':
    main()
