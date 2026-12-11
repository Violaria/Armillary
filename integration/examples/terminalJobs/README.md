# Session 终端任务

`recipe.json` 提供终端配方，使用本机既有的 `esmeralda@1` 模型绑定。移植时替换该引用。Host 必须先配置 `Jobs.Terminal.Holder` 的绝对路径及 SHA-256、`InteractionDescription`，并启用既有执行沙箱。持有器程序和数据目录必须位于命令工作区之外。

```bash
armillary Config Publish recipes --File integration/examples/terminalJobs/recipe.json
armillary Session Create --Recipe terminal --Workspace project
armillary Session Open <会话 ID>
```

请模型使用 `StartJob`，`kind` 为 `terminal`，`input` 包含 `command` 和 `size`；确认完整命令预览后批准。浏览器在任务详情打开终端面板；TUI 在任务详情按 `t`。人工输入需要 `jobs:interact`，Agent 的 `InteractJob` 始终要求审批。粘贴不会自动发送，关闭面板不会取消任务。

命令时限由机器执行配置决定，当前部署为 60 秒，协议最大 300 秒。`Jobs.Terminal.Supervised` 为 `true` 时，持有器由 `armillarium-terminals.service` 中的 `armillaryPty supervise` 启动，不在主服务的 cgroup 里：`armillarium.service` 重启后，新进程认领仍在运行的终端。未启用监督，或监督服务本身重启时，终端进程随之结束，原任务进入 `reconcileRequired`；核实实际效果后使用既有 `Job Reconcile`，不会自动重放命令。

