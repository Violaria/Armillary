# Escapement：调研、写作、审核和有限返工

此目录是 Protocol 2.0 的可导入配置。目录按顺序保留第一至第三版配置；导入后创建 Session 时显式传入 `--revision 3`；未指定 revision 的 CLI 仍选择第一版，已有执行继续使用其原预算与定义。第二版给实际项目文档的写作推理增加输出额度；第三版把每个步骤的 `MaxAttempts` 设为 2，Host 重启中断正在执行的步骤后，可以显式恢复一次。三个角色使用各自发布的提示词，由 Escapement 交接结果、推进轮次并控制共同预算。默认引用 `esmeralda@1` 模型绑定；使用其他模型时，在导入前修改配方的 `ModelBinding`，或发布新的配方版本。

## 在隔离 Host 中运行

先准备包含工作区与模型绑定的本地 Host 配置。工作区内应有供调研读取的 `README.md`。使用本次构建的客户端，导入时显式指定该隔离配置，避免写入正在使用的服务：

```bash
python3 integration/importCapabilities.py \
  --cli /path/to/armillary \
  --server http://127.0.0.1:8642 --key-file /path/to/key \
  --catalog integration/examples/workflowOrchestration/catalog.json

/path/to/armillary --server http://127.0.0.1:8642 --key-file /path/to/key \
  session create --recipe escapementOrchestrator --revision 3 --workspace project
```

向新 Session 提交任务，让主 Agent 按 `request.json` 调用一次 `StartJob`。确认准备计划中的工作流版本、三个提示词、`Read` 权限、最大轮次和整单预算后批准。`StartJob` 返回 Job 标识；后续进度由 Job 管理。

```bash
/path/to/armillary --server http://127.0.0.1:8642 --key-file /path/to/key Job Get SESSION JOB
/path/to/armillary --server http://127.0.0.1:8642 --key-file /path/to/key \
  workflow activity SESSION JOB refine/iterations/0/write
```

终端和网页的任务详情展示相同的轮次、尝试和预算。`iteration` 从 0 开始，表示第几轮业务返工；`attempt` 从 1 开始，表示同一具体步骤的执行尝试。

## 流程和结果

外层依次执行调研、构造初始状态、反馈循环、判断完成状态、条件交付和汇总。每轮含五个节点：构造写作输入、写作、构造审核输入、审核、严格校验审核结果。最多展开 `6 + 3 × 5 = 21` 个步骤，低于 32 个上限。

循环状态显式保存任务、证据、草稿和修改意见。下一轮只能读取上一轮已提交的状态。审核必须返回 `approved` 布尔值与 `revisionRequests` 字符串数组；重复 JSON 键、代码围栏、尾随文字或错误类型会导致校验失败。

- 审核通过：`status` 为 `completed`，`approvedResult` 包含通过审核的结果。
- 三轮仍未通过：`status` 为 `exhausted`，`approvedResult` 为 `null`；`latestResult` 保留最后的草稿和修改意见，供用户处理。
- 预算、期限、权限或执行错误：Job 失败，保留已完成步骤；不会把错误改成审核通过或轮数耗尽。

这里的“交付”是将通过审核的结果纳入 Job 输出产物。修改文件、发送消息或发布内容应添加相应效果节点及其审批配置。

根预算为 10 次模型采样、32,768 个输出令牌；循环各轮、所有子步骤及模型选择器共同使用这份额度。调研节点最多 4 次采样，写作和审核每轮各 1 次。写作与审核每次各允许 4,096 个输出令牌，给带推理的模型留下生成最终 JSON 的空间；推理令牌也会消耗额度。未确定的调用继续占用预留额度。

本样例默认遇到执行故障即停止。`MaxAttempts` 同时约束自动重试和显式恢复：恢复被中断的步骤也计一次尝试，第三版的 2 次即一次恢复。

需要自动重试时，只能给可以只读重试的叶子节点添加 `FailurePolicy`：不带工具、只调用模型的 Agent 节点（本样例的写作与审核）；或所用工具都在属性中声明 `retrySafety: readOnly` 的节点。调研节点使用 `Read`，内置工具目前都未声明，因此不能自动重试。业务审核不通过仍由循环处理。

```json
{
  "MaxAttempts": 3,
  "FailurePolicy": {
    "Mode": "Retry",
    "RetryOn": ["upstream", "unavailable"],
    "InitialDelayMilliseconds": 1000,
    "MaxDelayMilliseconds": 4000
  }
}
```

重试需要已知执行结果；丢失模型响应等未知状态不能自动重采样。退避记录和原始期限持久保存，等待期间释放执行名额。修改配置草稿不会改变已接受 Job 的冻结计划。
