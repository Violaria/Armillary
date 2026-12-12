# Escapement 效果节点

`agentWithEffects` 和 `toolWithEffects` 在共享 Runtime 中执行。这个目录使用已部署的
`esmeralda@1`，通过独立 `escapementEffects@1` 配方授权文件工具。
`writer` 绑定可在新配方版本改指其他模型实例；提示词内容也来自版本配置。

```sh
python3 integration/importCapabilities.py --catalog integration/examples/workflowEffects/catalog.json
python3 integration/importCapabilities.py --server http://127.0.0.1:8642 --keyFile /path/to/key --catalog integration/examples/workflowEffects/catalog.json
armillary Session Create --Recipe escapementEffects --Workspace project
```

`writer` 流程以 task 字符串驱动 Agent，允许 Read、InspectFile、Write、Edit。
`write` 流程直接调用 Write，输入 path、expectedVersion、content。
path 必须在授权工作区内；创建新文件时 expectedVersion 为 `missing`，
替换文件时使用 InspectFile 返回的完整版本。父目录必须已经存在。
Agent 每轮最多预留 2048 token，最多八轮、累计 8192 输出 token。
Job 从接受开始总计最多 300 秒，节点最多三次尝试；等待审批也计入截止时间。

先试不改文件的请求：让 Agent 调用 StartJob，参数如下，再批准完整计划。

```json
{"Kind":"Escapement","Input":{"Workflow":"writer","Input":{"Task":"Use Read to inspect README.md. Return its first Markdown heading exactly. Do not change files."}}}
```

需要写入时，在 task 中给出具体文件和修改要求，或向 write 流程提供完整
输入。整单批准后，每次效果调用仍会单独显示实际文件差异并等待批准。
审批显示 Job、完整节点路径、尝试次数；批准确认的是当前预览摘要。
文件在等待期间变化会使写入失败，不能用旧批准覆盖新版本。

```sh
armillary Workflow Activity SESSION JOB writer
armillary Workflow Activity SESSION JOB write
armillary Approval Decide APPROVAL approve --Digest DIGEST
```

TUI 使用 `/activity JOB writer`，按 A 打开该路径的待审批调用；网页在
后台任务的步骤详情中打开节点活动。两处都显示文件预览和执行收据。

如果 Job 为 `reconcileRequired`，先核对实际文件或外部系统，再准备
核实 JSON。result 必须保留活动中的 callId 和工具 name，content 填入
已调查的结果，isError 表示实际结果是否失败，artifacts 只引用该 Session
已有的产物。若提供 receipt，它必须对应原始预览。下面展示结构，值需
根据调查填写；不要把示例当成执行成功的证据。

```json
{"Result":{"CallId":"node","Name":"Write","Content":{"investigated":"Explain observed state"},"IsError":false,"Artifacts":[]},"Note":"Explain which file, version or external receipt was checked"}
```

```sh
armillary Workflow Reconcile SESSION JOB SEQUENCE --File investigation.json
armillary Workflow Resume SESSION JOB
```

核实只保存调查结论；所有未确认效果解决后才允许显式恢复。恢复复用
已保存的结果，仍受原截止点、尝试次数及 Session 生命周期约束。
TUI 可发送 `/workflow-reconcile JOB SEQUENCE investigation.json`；网页
在对应活动中填写核实说明和 ToolResult。已取消或关闭的任务不会恢复。
