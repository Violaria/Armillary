# Armillarium 集成交付

`src/Protocol`、`src/Runtime`、`src/Server`、`src/Client` 是独立 Git 仓库，主仓以 gitlink 固定提交。各仓有自己的锁文件与本地检查命令；Server 与 Client 使用同 revision 的协议生成制品。主仓与四个子仓位于同一个组下。精确到发布 HEAD 的 Git bundle 随发布目录保存，供离线初始化。

```bash
git clone --recurse-submodules <主仓地址> Armillary
cd Armillary
python3 integration/bootstrap.py
git submodule status
```


四仓的 bundle 是发布制品，由 `integration/package.py` 写入发布目录的 `bundles/`。用 bundle 检出时，先运行 `git -c fetch.recurseSubmodules=false pull --ff-only`，再运行 `python3 integration/bootstrap.py --offline <发布目录>/bundles`。


五个仓库为同组的 `Armillary`、`Protocol`、`Runtime`、`Server`、`Client`；`.gitmodules` 使用同组相对地址。`bootstrap.py` 默认从主仓所在的远端初始化，使用 `--offline` 时从 bundle 初始化。

构建与测试在本地执行，各子仓 README 列出检查命令。源码维护与部署分开；更新固定提交不改写已部署版本的制品记录。

## 构建与安装


集成检出中的 `.cargo/config.toml` 将日常 dev／test 构建设为 2 个编译任务、关闭增量缓存与调试信息，避免重复链接的测试程序占满共享工作盘；release 配置与产物路径不变。需要源码级调试时可临时设置 `CARGO_PROFILE_DEV_DEBUG=1` 或 `CARGO_PROFILE_TEST_DEBUG=1`，结束后清理对应调试产物。单独检出的子仓不继承主仓设置，构建时需显式设置相同参数。运行测试前检查 target 所在文件系统的可用空间，禁止在磁盘不足时继续追加编译产物。

```bash
cd src/Client
npm ci --ignore-scripts
cd ../..
python3 integration/package.py --output <发行目录>
```

打包默认让 Server／Client 共用 `src/Server/target`，可用 `--targetDir` 指定已有共享目录；`--skipBuild` 也从该目录读取 Server、Client 和 `armillaryPty` 三个二进制。发布构建前检查剩余空间，并与其他 Cargo 构建串行执行。打包要求四个子仓工作区干净；可重复使用 `--checkout 名称=/path/to/clean-checkout` 选择已验证的独立检出；会验证协议与 Runtime 来源、构建 release 二进制和离线网页、生成 `release.json`。指定 `--skipBuild` 时，调用者负责先对相同提交运行上述构建与门禁。

### 平台要求

Server、Host 和嵌入式 Client 只在 Linux 上构建；为其他系统构建 Runtime 时编译直接停止并说明原因。其他系统上用 `--no-default-features` 构建的远程 Client 或网页连接 Linux Host。Host 启动时检查配置用到的系统功能，缺了就拒绝启动，`armillarium serve` 和 CLI 都打印故障参数：

| 功能 | 需要 | 不满足时 |
| --- | --- | --- |
| Host、Armillarium、嵌入式 Client | Linux | 构建停止 |
| 文件与搜索工具（每个工作区） | `openat2`：Linux 5.6+，未被 seccomp 拒绝 | 拒绝启动：`platform.unsupported`，`feature: files` |
| 命令、终端 Job、worktree、沙箱 worker（`execution`） | 固定的 bubblewrap 能建非特权 user namespace，支持 `--bind-fd`／`--ro-bind-fd` | 拒绝启动：`platform.sandbox`，带退出状态、bubblewrap 的错误输出和受影响的功能 |
| 进程 worker、MCP、模型驱动 | Linux Host | — |

沙箱探测在工具所用的沙箱里运行一次 `/bin/sh -c :`，限时 10 秒。`platform.sandbox` 的常见原因：关闭了非特权 user namespace（`kernel.unprivileged_userns_clone`、`user.max_user_namespaces`）、AppArmor 限制 user namespace 而没有 bubblewrap 的 profile、Host 本身运行在禁止嵌套 namespace 的沙箱里、bubblewrap 版本早于描述符绑定。

实际部署根目录固定 `/opt/Armillarium`。`examples/server.json` 是显式引导配置的示例；安装前按本机修改用户、工作区和凭据文件引用。初始提示词位于 `examples/config/prompts.json`，通过 API 导入后由数据库版本管理，二进制不含该行为指令。

```bash
sudo python3 integration/install.py --release /path/to/release --bootstrap integration/examples/server.json --serviceUser <服务用户>
python3 integration/installClient.py --release /path/to/release
python3 integration/seed.py
armillary --lang zh-Hans session create --recipe local --workspace project
```

安装器每次运行输出 `releases/` 与 `backups/` 中由它创建的条目数。加上 `--retainReleases 3 --retainBackups 5` 时，服务就绪后保留当前版本、被替换的版本和最新的 3 个发布目录，以及最新的 5 份 `before-*` 升级前备份，其余由安装器删除并列出路径。手工创建的备份与基线归档由运维者管理。


`integration/examples/server.json`、旧 seed 和本页后续早期功能示例保留其原交付语法；Protocol 2.0 部署使用经过校验的引导配置及配置重新发布流程，不直接对当前生产重放早期 seed。标准 Escapement 配置与当前命令见[流程指南](examples/workflowOrchestration/README.md)。


## 交付入口

- 服务：`/opt/Armillarium/current/bin/armillarium`。
- 服务配置：`/opt/Armillarium/config/server.json`。
- 数据：`/opt/Armillarium/data`，SQLite WAL 和产物。
- 网页：本机 `http://127.0.0.1:8642`，或在 `server.json` 中配置的对外地址，使用私有 `auth.token` 登录。
四个源码仓的固定提交见 integration/sourceLock.json。

当前部署沿用显式内网监听 `0.0.0.0:8642`、Origin 和 HTTPS 入口；引导样例仍默认回环，仅在配置明确启用时开放 LAN。安装器不修改推理服务和网络基础设施。



## 历史功能操作（Protocol 1.0）

本节起保留各阶段原始用法。Protocol 2.0 使用名词在前的 CLI，例如 `session create`、`terminal open`、`job get`；版本化配置以当前目录和 `--help` 为准。

## 启用文件修改

引导配置中的 `toolDescriptions` 显式注册 InspectFile、Write、Edit。升级安装器保留已有配置；已有部署需要把 `examples/server.json` 的该对象合入 `/opt/Armillarium/config/server.json`，确认没有活动 Run 后重启服务。本地 Host 对应合入 `~/.config/armillary/host.json`，数据目录继续独立。

`local@1` 配方继续只读。使用单独的 `files@1` 配方启用版本检查、差异审批和文件回执：

```bash
armillary config publish recipes --file integration/examples/filesRecipe.json
armillary --lang zh-Hans session create --recipe files --workspace project
armillary --lang zh-Hans session open
```

本地模式分别导入和创建：

```bash
armillary --local ~/.config/armillary/host.json config publish recipes --file integration/examples/filesRecipe.json
armillary --local ~/.config/armillary/host.json --lang zh-Hans session create --recipe files --workspace project
armillary --local ~/.config/armillary/host.json --lang zh-Hans session open
```


## 启用搜索与隔离命令

样例 `toolDescriptions` 包含 Glob/Grep。Exec 由机器级 `execution` 单独注册；先在目标机器核实 bubblewrap 支持 `--bind-fd` 与用户命名空间，再生成包含程序 SHA-256 的配置片段，审阅后合入服务／本地 Host JSON。

```bash
python3 integration/executionConfig.py
```

默认登记 `/usr/bin/bwrap`、`/usr/bin/bash`、`/usr/bin/python3`，上限 60 秒、每路输出 65536 字节。支持 `--program ID=绝对路径`、`--timeout`、`--outputLimit`。程序升级导致摘要变化时明确更新配置，重新启动 Host 并创建 Session；不能绕过身份校验继续旧审批。Exec 目前需要 Linux，工作区可写、系统库只读、网络禁用，stdin 不提供交互。

加 `--worktreeGit /usr/bin/git` 同时生成 `worktrees` 片段，启用 Session 工作树（storage schema 8）：新建 Session 可在 git 工作区上取一个工作树，分支为 `armillary/<名字>`，目录在数据目录的 `worktrees/<工作区>/<名字>`。可选 `root` 改放工作树的目录，`maxPerWorkspace` 为每个工作区的上限（默认 16）。Host 侧的 git 也在命令沙箱里运行，仓库的钩子和过滤器与模型命令同等受限。

```bash
python3 integration/executionConfig.py --worktreeGit /usr/bin/git
armillary session create --recipe tools --workspace project --worktree feature
armillary worktree list --workspace project
armillary worktree remove <工作树 ID> --discard
```

安装器保留旧引导配置，先用旧程序与旧配置完成升级前备份，再合入新字段并重启。导入独立的 tools 配方；已有相同 revision 时先读取核对，跳过重复导入。

```bash
armillary config publish recipes --file integration/examples/toolsRecipe.json
armillary --lang zh-Hans session create --recipe tools --workspace project
armillary --lang zh-Hans session open
armillary --local ~/.config/armillary/host.json config publish recipes --file integration/examples/toolsRecipe.json
```



## 启用 Session 后台任务

先安装支持 schema 2 的发布包。机器配置已有 execution 时，把 `examples/jobsConfig.json` 的 jobs 对象合入服务／本地 Host 配置，再重新启动 Host。maxConcurrent 控制执行中作业数，maxActivePerSession 控制每会话排队／执行／待核实作业数，可选的 maxRunningPerSession、maxRunningPerPrincipal 分别限制每会话、每主体同时执行的作业数（1 至 maxConcurrent，缺省等于 maxConcurrent），descriptions 为模型看到的三项工具描述。命令和终端作业在工作区空闲时才开始执行，等待期间不占执行位，原因记在作业摘要的 admission；同一工作区按提交顺序执行，执行中前台的写入和命令等它结束。command 另受 execution 时间／输出上限约束。

首次导入独立 jobs@1 配方后新建会话；已有版本先读取确认。旧配方继续保留原工具范围。

```bash
armillary config publish recipes --file integration/examples/jobsRecipe.json
armillary --local ~/.config/armillary/host.json config publish recipes --file integration/examples/jobsRecipe.json
armillary --lang zh-Hans session create --recipe jobs --workspace project
armillary --lang zh-Hans session open
```


## 启用版本化能力

本机两种 Host 已启用能力调用。首次配置先合入 `examples/capabilities/hostPatch.json`：顶层 capabilityDescription 启用 CallCapability，jobs.capabilityDescription 仅补充能力会话的 StartJob 文案；保留原 jobs.descriptions，避免旧 Session 工具摘要改变。配置仍为 0600，重启 Armillarium 前按上文备份并确认没有活动工作。

```bash
python3 integration/importCapabilities.py
python3 integration/importCapabilities.py --local ~/.config/armillary/host.json
armillary --lang zh-Hans session create --recipe capabilities --workspace project
armillary --lang zh-Hans session open SESSION_ID
```


## 使用配置表单

进入网页“配置”，选择类型和基准版本，或使用“新建配置”。实例、聊天绑定、配方、提示词、能力及能力绑定共用 schema 编辑器；参数随所选驱动／能力变化，版本引用显式选择。复杂字段保留 JSON 模式。secretRef 填主机已有凭据引用名称。


## 启用 Escapement DAG

先完成能力配置导入，并保留既有 jobs 三条描述和 capabilityDescription。
把 `examples/workflows/hostPatch.json` 中的 jobs.workflowDescription 合入
服务和本地 Host 配置，重启服务。使用版本导入器发布首个 research 流程及
escapement 配方，原配方和 Session 不改变：

```bash
python3 integration/importCapabilities.py --catalog integration/examples/workflows/catalog.json
python3 integration/importCapabilities.py --local ~/.config/armillary/host.json --catalog integration/examples/workflows/catalog.json
armillary --lang zh-Hans session create --recipe escapement --workspace project
armillary --lang zh-Hans session open SESSION_ID
```

在对话中请求 StartJob，参数为 `{"kind":"escapement","input":{"workflow":"research","input":{"query":"机械钟如何控制节拍？","documents":["擒纵机构按节拍释放能量。","苹果是一种水果。"]}}}`。
审核整单计划后批准，F7 查看 embed、rerank 与 result 步骤。故障后使用
`resume-workflow SESSION_ID JOB_ID`；本地命令持有 Host 到流程结束。
此示例总预算为 300 秒，从最初接受起计算；达到截止点需新建并重新审批任务。
部署前保留 schema 2 备份，旧程序不得直接打开已升级的 schema 3 数据。

## 内置子流程与集合执行

Escapement 内置在共享 Runtime，由 Armillarium 与本地 CLI 的 Host 承载。
`subflow` 使用 Session 固定别名调用子流程；`foreach` 将有限数组逐项传入子流程，按顺序收集结果。
节点类型及参数通过 `armillary workflow nodes` 或 `GET /api/v2/workflowNodes` 发现，网页按注册 schema 编辑。
组合示例、参数含义和导入命令见[workflowComposition](examples/workflowComposition/README.md)。

本阶段数据库升至 schema 4，路径区分嵌套调用及集合项，旧步骤迁移后仍保留原标识。
恢复复用已完成子步骤，根截止点与尝试预算继续生效。升级前执行备份；旧版回退使用 schema 3 备份隔离恢复。


## 持久等待与信号

持久等待阶段的 schema 7 在两种 Host 中提供 wait；使用 `escapementWaits` 配方的 timer／signal 别名。
导入方式及 JSON 请求见[等待示例](examples/workflowWaits/README.md)。等待释放执行槽位，
CLI/TUI 退出后保留记录；Armillarium 持续运行时自动处理时间与信号唤醒。
新配置可将工作流、等待和组合节点期限设至 30 天，普通执行节点仍最多 300 秒。
原始截止点、所有权、逐次效果审批及未知效果核实继续适用。

部署前保留 schema 6 备份；新版 restore 可迁移 1–7，回退使用升级前备份和匹配旧程序。

## 服务触发器


## Session 输入队列

输入队列在 schema 9 引入，持久保存主 Agent 的文本输入和派发阻塞原因。Runtime 在本地与服务模式共用 now／next／later 逻辑，机器配置沿用已有值。
升级前安装器用旧程序备份服务数据；本地 Host 数据另做备份。schema 8 回退需要旧程序恢复升级前备份到独立目录，不能用旧程序直接打开 schema 9 数据。

## Session 定时工具

当前发布使用 schema 10，增加原 Session 的定时任务、发生记录、通知来源和取消意图。配置片段和请求示例见 [sessionCron](examples/sessionCron/README.md)。安装后服务及本地 Host 的 sessionCron 描述已配置，新增 `scheduled@1` 配方供试用，既有 Session 继续固定原配方。


## 启用内联 Skills

将 `examples/inlineSkills/hostPatch.json` 中的 `toolDescriptions.Skill` 合并进 Host／Server 配置的同名对象，然后重启该 Host。保留已有工具描述。先用 CLI `config publish skills --file integration/examples/inlineSkills/reviewChange.json` 发布定义，再用 `config publish recipes --file integration/examples/inlineSkills/recipe.json` 发布 `skilled@1`；运行 CLI 时同时选择实际 `--local` 或 `--server` 和认证文件。示例绑定本机 `esmeralda@1`，其他环境按实际模型绑定修改。

浏览器“配置”中的技能表单提供相同操作。新建 `skilled@1` Session 后，可要求模型调用别名 `review` 并传入工作区相对文件路径。正文和版本随 Session 冻结。技能和系统提示词分别配置；本示例 system 明确为 none。slash 命令入口尚待迁移。


## 手动摘要压缩

`contextCompaction` 使用共享 Runtime，配置和命令见[示例说明](examples/contextCompaction/README.md)。原文消息不删除；Snapshot 返回当前 compaction 检查点，模型读取摘要加保留尾部。新的 schema 12 将检查点、事件及 Run 完成状态原子提交；升级前备份，回滚必须恢复旧备份，不能让 schema 11 程序读取新库。自动触发见下节；长期记忆尚未实现。

## 启用自动摘要压缩

配置与操作见 [automaticCompaction](examples/automaticCompaction/README.md)。`automatic@1` 使用正常余量，`automaticDemo@1` 提供较低触发阈值的只读验收配方。两个 Host 均由共享 Runtime 执行；原任务内结算预算，连续失败状态跨重启保留。

## 超窗口分块摘要

配置与限制见 [chunkedCompaction](examples/chunkedCompaction/README.md)。新策略显式限制调用次数、总输出和序列化源大小，完整源分块完成后才发布最终投影。`chunkedDemo@2` 使用独立小窗口绑定和零保留的手动恢复模式；实际模型服务保持原配置。


## 长期记忆空间


## Session 通用子 Agent

schema 19 发布 `sessionAgents`。Agent 定义、外部提示词／工具描述、前后台启动、消息、显式续跑与恢复命令见 [sessionAgents](examples/sessionAgents/README.md)。同一 Runtime 服务两种 Host；本地进程退出收拢执行，远程观察者退出保持服务任务运行。


