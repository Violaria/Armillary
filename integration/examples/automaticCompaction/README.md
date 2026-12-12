# 自动摘要压缩配置

先导入 contextMetering、Skills 与 contextCompaction 的依赖。以下两个配方均使用外部 `contextSummary@1`，不会改变旧 Session 的冻结配置。

```bash
python3 integration/importCapabilities.py --catalog integration/examples/automaticCompaction/catalog.json
python3 integration/importCapabilities.py --server http://127.0.0.1:8642 --keyFile /path/to/key --catalog integration/examples/automaticCompaction/catalog.json
armillary Session Create --Recipe automatic --Revision 1 --Workspace project
```

`automatic@1` 沿用 compactable 的模型、权限、技能与 8192 token Run 预算，设置输入余量 13000、每 Run 最多 2 次、连续失败最多 3 次。在 esmeralda@2 的 131072 窗口／8192 输出预留下，触发输入阈值为 109880；后端窗口较小或 Run 剩余输出较少时按实际计量调整。

`automaticDemo@1` 供短会话验收：同一模型下输入阈值 4000，Run 输出预算 16000，只允许 Read，无技能或其他工具。新建该配方会话，发送较长项目背景并要求 Read 文件，可看到工具结果后的自动摘要和原任务继续。正常使用选择 automatic，避免频繁压缩。

策略必须显式启用，keepRecentRounds 至少 1；整个工具组保留。摘要输出最多 4096，且受绑定和 Run 剩余预算减 1 限制。成功扣实际用量，失败／未知退出扣预留上限。计数持久保存；达到上限后，手动 `/compact` 成功会重置计数。本配方未启用分块；源请求超窗口需使用相邻 chunkedCompaction 示例的新配方。长期记忆仍待实施。
