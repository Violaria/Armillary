# Session 通用子 Agent

要求 Host 广告 `sessionAgents`，数据库 schema 19。示例使用已配置的 `esmeralda@2` 聊天绑定；换模型时先发布 Binding，再修改 Agent／Recipe 中的版本引用。提示词和五项工具描述均在本目录配置，不编入内核。

把 `toolDescriptions.json` 合入 Host 的 `ToolDescriptions` 后重启 Host，按 `catalog.json` 的顺序发布 prompts、agents、recipes。每次发布带 `If-Match: 0`；已有同名定义时发布新的 revision 并更新引用。用 `sessionAgents` 配方创建新 Session，旧 Session 保持原配置。

```bash
armillary Session Create --Recipe sessionAgents --Revision 1 --Workspace project
armillary Agent Start SESSION --File integration/examples/sessionAgents/start.json
armillary Agent List SESSION
armillary Agent Execution SESSION AGENT EXECUTION
armillary Agent Activities SESSION AGENT EXECUTION --After 0
armillary Agent Transcript SESSION AGENT EXECUTION --After 0
armillary Agent Send SESSION AGENT '下一步请核对 README 的部署说明。'
armillary Agent Inbox SESSION AGENT --After 0
```

`SESSION`、`AGENT`、`EXECUTION` 替换为回执中的 ID。本地模式加 `--local /绝对路径/host.json`；该进程持有运行权，单次 start／continue／recover 会持续观察直到执行结束。远程模式退出 CLI 只解除观察。

`budget` 限制模型轮次、总输出 token、每轮最大 token 和持续秒数。模型委派从父账户预留；确认费用、未确认采样和后代预留分别记账。foreground 只决定有界等待，`WaitMs` 最多 30000；background 立即返回持久身份。`ContextMode` 为 empty 或 fork，fork 复制完整已提交轮次并保留来源摘要。

已完成 Agent 收到消息只排队。显式续跑需要如下请求文件，然后执行 `agent continue SESSION AGENT --file continue.json`。先前排队消息排在本次新指令之前；旧执行的账单与期限保持原值，新执行使用显式预算。

```json
{
  "Input": "按新要求继续，给出结论和证据。",
  "Origin": {"Kind": "Host"},
  "Mode": "Background",
  "Budget": {
    "MaxTurns": 8,
    "MaxOutputTokens": 8192,
    "MaxTokensPerTurn": 2048,
    "TimeoutSeconds": 180
  }
}
```

```bash
armillary Agent Continue SESSION AGENT --File continue.json
armillary Agent Stop SESSION AGENT
armillary Agent Pending SESSION
armillary Agent Retry SESSION
armillary Agent Recover SESSION AGENT EXECUTION
```

stop 收拢目标及后代，兄弟执行继续。暂停 Session 阻止新派发，关闭收拢全部后代。未知响应使用 pending／retry 保留原请求与幂等键；中断恢复保持原期限。若状态为 reconcile_required，先核查活动的真实效果，使用 `agent reconcile ... --file result.json` 保存 `ActivityId`、`note` 和准确的 Protocol `ToolResult`，再 recover。不能用新执行覆盖未知效果。

网页 Session 内“子 Agent”面板提供定义、启动、历史、消息、续跑、停止、核实及审批；TUI 从 `/agents` 进入，详见 Client README。定义表单和交互共用中英拉文案，模型原文保持不变。
