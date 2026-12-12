# 超长上下文分块摘要

先导入已有的 contextMetering、Skills 与 contextCompaction 依赖，再导入本目录 catalog。所有 Prompt 来自 Host 配置，旧 Session 的冻结配置不变。

```bash
python3 integration/importCapabilities.py --catalog integration/examples/chunkedCompaction/catalog.json
python3 integration/importCapabilities.py --server http://127.0.0.1:8642 --keyFile /path/to/key --catalog integration/examples/chunkedCompaction/catalog.json
armillary Session Create --Recipe chunked --Revision 2 --Workspace project
```

`chunked@2` 保留 automatic 的权限、技能和自动策略，增加外部 `contextChunkSummary@2`、最多 16 次摘要调用、24576 总输出 token、1 MiB 序列化源上限；Run 预算 32768、截止时间 600 秒。每次摘要上限仍为 4096。只有单次摘要输入超窗口才分块；成功扣实际累计输出，自动失败／未知退出扣整次预留。

`chunkedDemo@2` 是只允许 Read 的手动恢复示例：独立绑定 `esmeraldaChunkDemo@1` 将有效窗口限制为 16384，输出 4096，不修改底层 vLLM 服务；保留轮数为 0、未启用自动压缩。发送过大的背景会先明确报上下文超限并保留原文，然后执行 `/compact`。成功后可以继续提问或调用 Read，CLI／Web 显示分块数、源字节数和累计摘要输出。

自动配方至少保留一轮；近期后缀本身超大时仍然失败。不要用本例的零保留配置启用自动压缩。达到调用、总预算、源字节或截止时间上限会失败，不会发布部分摘要或自动重放；修正配置应新建 Session，已有 Session 的配置仍冻结。摘要有模型语义损失风险，原始历史始终可审计。

目录保留第 1 版发布历史，再按顺序导入第 2 版。第 2 版外部 Prompt 要求逐项保留前摘要的标识符；安装验收曾发现第 1 版丢失早期标记，原会话和失败样本保留，后续新建请选择 revision 2。导入器按前一版本做条件发布，重复导入仅接受内容完全一致的版本。
