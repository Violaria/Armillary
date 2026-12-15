import { createHash } from 'node:crypto';
// Run with node integration/readmeScreenshots.mjs RELEASE_DIR OUTPUT_DIR
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { resolve, join, dirname } from 'node:path';
import { mkdir } from 'node:fs/promises';
import { once } from 'node:events';
const root = fileURLToPath(new URL('../', import.meta.url)),
  client = join(root, 'src/Client');
const req = createRequire(join(client, 'package.json'));
const { chromium } = req('playwright');
const GiB = 2 ** 30,
  MiB = 2 ** 20;
function inventory() {
  const now = new Date().toISOString();
  function node(
    n,
    Name,
    Icon,
    Model,
    sockets,
    Cores,
    Threads,
    ram,
    Kind,
    Module,
    gpu = '',
    cards = 0,
    memory = 0,
  ) {
    const Processors = Array.from({ length: sockets }, () => ({ Model, Cores, Threads }));
    const Gpus = Array.from({ length: cards }, () => ({
      Model: gpu,
      ...(memory ? { MemoryBytes: memory * MiB } : {}),
    }));
    const Platform = n === 4 ? 'Windows' : 'Linux';
    const Capabilities = {
      Platform,
      Cpus: sockets * Threads,
      Processors,
      Gpus,
      Programs: [],
      MemoryBytes: ram * GiB,
      ShellAccess: [1, 3, 5].includes(n),
    };
    if (Kind) Capabilities.Memory = { Kind, ...(Module ? { Module } : {}) };
    const Id = createHash('sha256').update(Name).digest('hex').slice(0, 8) + '-ff12-4e61-a42f-05d3776ef86' + n;
    const tools = [
      [],
      ['srun', 'mpirun', 'python3'],
      ['nvidia-smi', 'python3'],
      ['torchrun', 'python3', 'nvidia-smi'],
      [],
      ['python3', 'nvidia-smi'],
      [],
    ][n];
    const Programs = tools.map((Name, i) => ({
      Name,
      Path: '/usr/bin/' + Name,
      Sha256: createHash('sha256').update(Name).digest('hex'),
      Interpreter: Name === 'python3',
      Allowed: i !== 2,
    }));
    const Folders = ['training', 'benchmark', 'reports'].slice(0, [0, 3, 2, 2, 0, 1, 0][n]).map((dir, i) => ({
      Id: Id.slice(0, -1) + i,
      DeviceId: Id,
      Device: Name,
      Platform,
      Path: '/work/' + dir,
      Sessions: 0,
    }));
    return {
      Number: n,
      Id,
      Name,
      Platform,
      Icon,
      Online: true,
      Membership: 'Active',
      SeenAt: now,
      CapabilitiesAt: now,
      LeaseExpiresAt: new Date(Date.now() + 120000).toISOString(),
      Folders,
      Programs,
      Jobs: 0,
      Capabilities,
    };
  }
  return {
    Items: [
      node(1, 'CPU HPC · cn042', 'Cluster', 'AMD EPYC 9965', 2, 192, 384, 6144, 'DDR5', 'Rdimm'),
      node(
        2,
        'NVIDIA DGX B300',
        'Server',
        'Intel Xeon 6776P',
        2,
        64,
        128,
        4096,
        'DDR5',
        'Rdimm',
        'NVIDIA B300',
        8,
        275040,
      ),
      node(
        3,
        'H200 训练集群 · gpu08',
        'Cluster',
        'Intel Xeon 8592+',
        2,
        64,
        128,
        4096,
        'DDR5',
        'Rdimm',
        'NVIDIA H200',
        8,
        143771,
      ),
      node(
        4,
        'HTPC · Desktop',
        'Htpc',
        'AMD Ryzen 9 9950X3D2',
        1,
        16,
        32,
        256,
        'DDR5',
        'Udimm',
        'NVIDIA GeForce RTX 5090',
        1,
        32768,
      ),
      node(
        5,
        'NVIDIA DGX Spark',
        'MiniPc',
        'NVIDIA GB10 · Arm',
        1,
        20,
        20,
        128,
        'LPDDR5X',
        null,
        'NVIDIA GB10',
        1,
      ),
      node(6, '堡垒机 · bastion-01', 'Bastion', 'Intel Xeon 6975P-C', 2, 96, 192, 1536, 'DDR5', 'Rdimm'),
    ],
  };
}
// Optional site build input. This contains public sample data only.
if (process.argv[2] === '--inventory') {
  console.log(JSON.stringify(inventory()));
  process.exit(0);
}
// Optional, previously reviewed presentation data. Never fetch from a running Host here.
const showcase = process.argv[4] === '--showcase' ? JSON.parse(await new Response(process.stdin).text()) : null;
const [release, out] = process.argv.slice(2, 4).map((p) => resolve(p));
if (!release || !out) throw Error('Pass release and screenshot output directories');
await mkdir(out, { recursive: true });
const child = spawn('python3', ['-B', join(root, 'integration/readmeDemo.py'), release], {
  stdio: ['pipe', 'pipe', 'inherit'],
});
const exited = once(child, 'exit');
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
const read = async () => {
  const line = await lines.next();
  if (line.done) throw Error('Demo process exited');
  return JSON.parse(line.value);
};
let browser;
try {
  const { origin, password } = await read();
  if (new URL(origin).hostname !== '127.0.0.1') throw Error('Only a loopback demo is allowed');
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  const ctx = await browser.newContext({
    viewport: { width: 1600, height: 1000 },
    locale: 'zh-CN',
    serviceWorkers: 'block',
    deviceScaleFactor: 1,
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(7000);
  page.on('pageerror', (e) => console.error('page', e.message.slice(0, 150)));
  let useCatalog = false;
  const extra = showcase?.Devices ?? [];
  const hybridGroup = 'X25519MLKEM768';
  const samples = inventory().Items.map((d, i) => ({ ...d, Number: extra.length + i + 1 }));
  const gallery = { Items: [...extra, ...samples] };
  await page.route('**/*', (route) => {
    const u = new URL(route.request().url());
    if (u.origin !== origin) return route.abort();
    if (u.pathname === '/Api/V3/Devices' && route.request().method() === 'GET')
      return route.fulfill({ json: gallery });
    if (u.pathname === '/Api/V3/DeviceConnections' && route.request().method() === 'GET')
      return route.fulfill({
        json: {
          HostId: '6c7a8632-c6be-4b41-8215-12e11aa92f4d',
          Bind: '192.0.2.10:7443',
          Items: samples
            .slice(0, 3)
            .map(({ Id }, i) => ({
              DeviceId: Id,
              Carrier: i === 1 ? 'WebSocket' : 'Tcp',
              TlsVersion: '1.3',
              KeyExchange: hybridGroup,
              ProofSent: true,
            })),
        },
      });
    if (u.pathname === '/Api/V3/Mcp' && route.request().method() === 'GET')
      return route.fulfill({
        json: {
          Items: [
            ['Git', 'Stdio', ['status', 'diff', 'log']],
            ['Metrics', 'StreamableHttp', ['list_experiments', 'compare_runs', 'get_metrics']],
            ['Browser', 'Stdio', ['navigate', 'snapshot', 'screenshot']],
          ].map(([Id, Transport, Tools], i) => ({
            Id,
            Transport,
            Tools,
            ProtocolVersion: '2025-06-18',
            Workspaces: ['InferenceLab'],
            ActiveConnections: i === 1 ? 1 : 0,
            MaxConnections: 4,
            TimeoutSeconds: 30,
            State: i === 1 ? 'Connected' : 'Idle',
          })),
        },
      });
    if (route.request().method() === 'GET' && u.pathname === '/Api/V3/Sandboxes')
      return route.fulfill({
        json: {
          Items: ['Build Linux', 'Test CUDA', 'Docs Preview'].map((Name, i) => ({
            Name,
            Id: 'node' + i,
            PrincipalId: ['builder', 'research', 'docs'][i],
            Connection: ['Online', 'Online', 'Offline'][i],
          })),
        },
      });
    if (route.request().method() === 'GET' && u.pathname === '/Api/V3/SandboxControls')
      return route.fulfill({
        json: {
          Items: ['build-linux', 'review-pr', 'docs-preview'].map((Id, i) => ({
            Id,
            Generation: i + 1,
            Mode: i === 1 ? 'Exclusive' : 'Resident',
            State: i === 2 ? 'Stopped' : 'Ready',
            Online: i !== 2,
            ProbeAllowed: i !== 2,
            Actions: i === 2 ? ['Start', 'Reset', 'Destroy'] : ['Stop'],
            Discard: i === 1,
          })),
        },
      });

    if (useCatalog && u.pathname.startsWith('/Api/V3/Config/') && route.request().method() === 'GET') {
      const kind = u.pathname.split('/').at(-1);
      const values = showcase.catalog[kind];
      if (Array.isArray(values)) return route.fulfill({ json: values });
    }
    if (
      useCatalog &&
      u.pathname === '/Api/V3/Gateway/Configurations/List' &&
      route.request().postDataJSON().Kind === 'Routes'
    ) {
      return route.fulfill({
        json: { Items: showcase.catalog.Routes.map((Value) => ({ Kind: 'Routes', Value })) },
      });
    }
    return route.continue();
  });
  const shot = async (name) => {
    await page.mouse.move(0, 0);
    await page.waitForTimeout(480);
    await page.evaluate(() => document.fonts.ready);
    const text = await page.locator('body').innerText();
    if (
      text.includes(password) ||
      /arm_sk_|arm_pair_|\/(?:home|Users|mnt|opt)\/|Settings.Conflict|参数无效|命令或参数无效/i.test(text)
    )
      throw Error('Private data in ' + name);
    await page.screenshot({ path: join(out, name + '.png'), animations: 'disabled' });
    console.log(name);
  };
  await page.goto(origin);
  await page.locator('[name=username]').fill('demo');
  await page.locator('[name=password]').fill(password);
  await page.locator('[name=password]').press('Enter');
  await page.waitForTimeout(1150);
  const modulePage = async (name) => {
    await page.locator('nav').getByRole('button', { name, exact: true }).first().click();
    await page.waitForTimeout(400);
  };
  const click = async (name) => {
    await page.getByText(name, { exact: true }).filter({ visible: true }).first().click();
    await page.waitForTimeout(450);
  };
  await click('服务端');
  await click('推理并发基准分析');
  await page.getByText('批量推理对照结果', { exact: true }).first().waitFor();
  await shot('session');
  await page.locator('button').filter({ hasText: '读取文件' }).first().click();
  await page
    .getByText(/tokens_per_second/)
    .first()
    .waitFor();
  await shot('receipt');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: '会话详情', exact: true }).first().click();
  await shot('inspector');
  await page.keyboard.press('Escape');
  await click('复核推理并发基准');
  await page.getByText('等待授权', { exact: true }).first().waitFor();
  await shot('decision');
  await page.setViewportSize(extra.length ? { width: 1780, height: 1240 } : { width: 1410, height: 805 });
  await modulePage('设备');
  for (const { Name } of gallery.Items) await page.getByText(Name, { exact: true }).waitFor();
  const cards = page.locator('.device-gallery .device-card:not(.new)');
  if ((await cards.count()) !== gallery.Items.length) throw Error('Unexpected gallery count');
  const box = await page.locator('main.devices').boundingBox();
  await page.setViewportSize({ width: page.viewportSize().width, height: Math.ceil(box.y + box.height) + 44 });
  await shot('devices');
  const card = page.locator('.device-card').filter({ hasText: 'CPU HPC' }).first();
  for (const [key, id] of [
    ['程序', 'programs'],
    ['工作区', 'folders'],
  ]) {
    await card.getByText(key, { exact: true }).first().click();
    await shot(id);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(380);
  }
  if (extra.length) {
    const device = extra.find((d) => d.Number === 3) ?? extra[0];
    await click(device.Name);
    await page.locator('dialog.device-details').waitFor();
    await shot('hardware');
    await page.keyboard.press('Escape');
  }
  if (showcase) {
    useCatalog = true;
    await page.setViewportSize({ width: 1750, height: 1270 });
    await modulePage('配置');
    await page.getByText('ChatGPT', { exact: true }).first().waitFor();
    await click('ROOT');
    await page.locator('.composition-map svg').waitFor();
    await page.waitForTimeout(650);
    if ((await page.locator('.composition-map .missing').count()) || (await page.locator('.banner.bad').count()))
      throw Error('Unresolved recipe');
    await shot('composition');
    const tabs = page.locator('.recipe-parts button');
    for (const [label, name, height] of [
      ['工具', 'config', 1850],
      ['能力', 'binding', 1000],
      ['Subagent', 'agents', 915],
      ['记忆', 'memory', 1640],
      ['调研', 'research', 820],
      ['预算', 'budget', 1130],
      ['模型', 'switching', 800],
    ]) {
      await page.setViewportSize({ width: 1660, height });
      await tabs.filter({ hasText: label }).first().click();
      // End the tool view just after the custom tools, before the driver catalogue.
      if (name === 'config') {
        const box = await page.locator('.tool-add').boundingBox();
        if (box) await page.setViewportSize({ width: 1660, height: Math.ceil(box.y + box.height) + 12 });
      }
      await shot(name);
    }
    await page.setViewportSize({ width: 1660, height: 1140 });
    await page.getByRole('combobox', { name: '配置类别' }).first().click();
    await page.getByRole('option', { name: '工作流' }).click();
    await click('ConditionalDelivery');
    await page.locator('.workflow-node').first().waitFor();
    await shot('workflow');
    await modulePage('推理网关');
    await page.getByText('Local OCR', { exact: true }).first().waitFor();
    await shot('backends');
    useCatalog = false;
    await page.goto(origin);
    await page.locator('nav').first().waitFor();
  }
  await page.setViewportSize({ width: 1500, height: 925 });
  await modulePage('模型路由');
  await click('Analysis');
  await shot('routes');
  await modulePage('推理网关');
  await click('Orion');
  await page.getByText('可以连接', { exact: true }).first().waitFor();
  await shot('gateway');
  await click('用量');
  await shot('ledger');
  await click('后端实例');
  await click('Lyra');
  await page.getByText('路由与策略', { exact: true }).last().click();
  await page
    .getByText(/本月.*Monthly/)
    .first()
    .waitFor();
  await shot('quota');
  if (!showcase) {
    await modulePage('配置');
    await click('Benchmark');
    await shot('config');
    await click('Summary');
    await shot('composition');
    await click('预算');
    await shot('budget');
  }
  await modulePage('权限');
  await shot('grants');
  await page.setViewportSize({ width: 1560, height: 800 });
  await modulePage('沙箱');
  await page.locator('.sandbox-card').first().waitFor();
  await shot('guests');
  await page.setViewportSize({ width: 1620, height: 1430 });
  await modulePage('星空舞台');
  await shot('sky');
  await modulePage('推理网关');
  if (await page.getByText('价目库', { exact: true }).count()) {
    await page.setViewportSize({ width: 1620, height: 1200 });
    await click('价目库');
    await click('按公开价试算');
    await page.locator('.price-book .book-total strong').first().waitFor();
    await shot('pricing');
  }
  await page.setViewportSize({ width: 1330, height: 810 });
  const button = async (name) => page.getByRole('button', { name, exact: true }).first().click();
  await modulePage('邮箱');
  await button('添加邮箱');
  await page.locator('dialog[open] input').first().fill('Research');
  await page.locator('dialog[open] input[type=url]').fill('https://mail.example.org/.well-known/jmap');
  await shot('mail');
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 1460, height: 1510 });
  await modulePage('服务触发器');
  const grid = page.locator('.trigger-grid').first();
  await grid.locator('input').first().fill('MorningReport');
  for (const [i, value] of ['Benchmark', 'InferenceLab'].entries()) {
    await grid.getByRole('combobox').nth(i).click();
    await page.getByRole('option', { name: value, exact: true }).click();
  }
  await page.getByLabel('五字段 Cron 表达式').fill('0 9 * * 1-5');
  await page.getByLabel('IANA 时区').fill('Asia/Shanghai');
  await page
    .locator('main textarea')
    .first()
    .fill('读取 benchmark.csv，汇总前一日的吞吐量与 P95 首字延迟，标出超过 400 ms 的测试。');
  await button('预览后续触发时间');
  await page.waitForTimeout(450);
  await shot('trigger');
  await page.setViewportSize({ width: 1430, height: 900 });
  await modulePage('设备');
  await button('设备连接');
  await page.locator('.device-switch summary').click();
  await shot('connections');
  await page.keyboard.press('Escape');
  await click('配对设备');
  await shot('pair');
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 1460, height: 840 });
  await modulePage('MCP 工具');
  await shot('mcp');
  await page.setViewportSize({ width: 1480, height: 1140 });
  await modulePage('Hook');
  await click('保护敏感文件');
  await shot('hook');
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 1400, height: 765 });
  await modulePage('权限规则');
  await click('只读命令');
  await page.waitForTimeout(2800);
  await shot('rules');
  await page.setViewportSize({ width: 1450, height: 1030 });
  await modulePage('权限');
  await click('编辑权限');
  await shot('access');
  await page.keyboard.press('Escape');
  const terminal = await ctx.newPage();
  const lib = dirname(req.resolve('@xterm/xterm'));
  await terminal.setViewportSize({ width: 1520, height: 850 });
  await terminal.setContent('<style>body{background:#10151d;margin:25px 28px}</style><div id="term"></div>');
  await terminal.addStyleTag({ path: resolve(lib, '../css/xterm.css') });
  await terminal.addScriptTag({ path: join(lib, 'xterm.js') });
  await terminal.evaluate(() => {
    const t = (window.t = new window.Terminal({
      cols: 126,
      rows: 36,
      fontSize: 18,
      fontFamily: '"DejaVu Sans Mono", "Droid Sans Fallback", monospace',
      lineHeight: 1.25,
      allowProposedApi: true,
      theme: { background: '#10151d', foreground: '#d5dae1', cursor: '#82d9b2' },
    }));
    t.open(document.querySelector('#term'));
    t.focus();
  });
  const size = await terminal.locator('.xterm-screen').boundingBox();
  await terminal.setViewportSize({ width: Math.ceil(size.width) + 56, height: Math.ceil(size.height) + 50 });
  const send = async (write = '', wait = 0.5) => {
    child.stdin.write(JSON.stringify({ write, wait }) + '\n');
    const { data } = await read();
    await terminal.evaluate(
      (s) =>
        new Promise((r) =>
          window.t.write(
            Uint8Array.from(atob(s), (c) => c.charCodeAt(0)),
            r,
          ),
        ),
      data,
    );
  };
  const tty = async (name) => {
    await terminal.waitForTimeout(130);
    const text = await terminal.evaluate(() =>
      Array.from({ length: 36 }, (_, i) =>
        window.t.buffer.active.getLine(i + window.t.buffer.active.viewportY)?.translateToString(true),
      ).join('\n'),
    );
    if (
      text.includes(password) ||
      /arm_sk_|arm_pair_|\/(?:home|Users|mnt|opt)\/|Settings.Conflict|参数无效|命令或参数无效/i.test(text)
    )
      throw Error('Private data in terminal');
    const expected = {
      terminal: '读取文件',
      lobby: '会话',
      context: '上下文用量',
      settings: '会话设置',
      approval: '全部批准',
      sessions: '审阅批处理脚本',
      compression: '110K',
    };
    if (!text.includes(expected[name])) throw Error('Unexpected CLI view: ' + name);
    console.log(name);
    await terminal.screenshot({ path: join(out, name + '.png') });
  };
  await send('', 1.1);
  await tty('lobby');
  const command = async (value) => {
    await send(value, 0.26);
    await send('\r', 0.75);
  };
  const escape = async () => await send('\x1b', 0.32);
  await command('/session select .');
  await send('\x7f'.repeat(32), 0.3);
  await tty('terminal');
  for (const [c, name] of [
    ['/session context', 'context'],
    ['/settings', 'settings'],
    ['/approve all', 'approval'],
    ['/session list', 'sessions'],
    ['/autocompact 110k', 'compression'],
  ]) {
    await command(c);
    await tty(name);
    await escape();
    await send('\x7f'.repeat(32), 0.3);
  }
} finally {
  child.stdin.end();
  await browser?.close();
  const [code] = await exited;
  if (code !== 0 && !process.exitCode) process.exitCode = 1;
}
