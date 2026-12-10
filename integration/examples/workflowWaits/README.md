# 持久等待示例

`catalog.json` 发布 `delayNote@1`、`awaitInput@1` 和 `escapementWaits@1`。
配方引用现有 `esmeralda@1`，允许的工具为 StartJob/GetJob/CancelJob，整单审批仍必需。

新建使用该配方的 Session，在对话中请求：

```text
只调用一次 StartJob，参数为 {"kind":"escapement","input":{"workflow":"signal","input":{}}}。收到接受回执后结束回复，不轮询。
```

批准整单后，Job 进入 waiting。网页的任务详情显示信号表单；输入数据并发送即可继续。
CLI 使用 `armillary workflow signal SESSION JOB --file signal.json`；TUI 使用
`/workflow-signal JOB /绝对路径/signal.json`。`signal.json` 是可修改的请求示例。
结果不确定时保留原投递标识和数据重试；同一等待只能接收一个结果。

将输入的 workflow 改成 `timer` 可测试三秒定时等待。定时结果返回原 input，信号结果返回 payload。
信号样例总期限一天，计时样例一小时；这些期限是上限，取消／关闭会立即使未完成等待失效。
等待不消耗执行槽位，但仍占 Session 的活动 Job 配额。暂停时可存信号，恢复 Session 后才派发。

本地 CLI/TUI 退出后保留等待数据，下一次启动 Host 才检查到期；持续运行由 Armillarium 承担。
本例没有日历 Cron 或新 Session 创建触发器，也不会批准后续效果工具。
