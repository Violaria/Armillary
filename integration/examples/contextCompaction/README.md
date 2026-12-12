# 手动摘要压缩配置

先导入 contextMetering 的 `vllmLocal@2`、`esmeralda@2` 及其依赖。这里仅新增 `contextSummary@1` Prompt 与 `compactable@1` Recipe；沿用 metered 的原权限、技能及系统提示词。摘要指令是可版本化的 Host 数据，Rust 没有内置摘要指令。

```bash
python3 integration/importCapabilities.py --catalog integration/examples/contextCompaction/catalog.json
python3 integration/importCapabilities.py --server http://127.0.0.1:8642 --keyFile /path/to/key --catalog integration/examples/contextCompaction/catalog.json
armillary Session Create --Recipe compactable --Revision 1 --Workspace project
armillary Session Compact SESSION_ID --Instructions "保留文件路径、已验证结果和下一步"
```

替换 SESSION_ID。终端或网页对话可输入 `/compact [要求]`；网页另有独立表单，不覆盖聊天草稿。策略保留 1 个近期 API round，摘要输出最多 4096 tokens（含推理用量，且受绑定与 Run 预算限制）。保留轮数为 0 时允许压缩全部历史。

现有 Session 配方冻结，不自动切换。空历史、无可压缩前缀、源请求超窗口、无效摘要、未节省输入或新上下文仍超窗口时明确失败，保留旧投影。需要新的策略时发布 Recipe 新版本并新建 Session；自动压缩与长期记忆尚未启用。中断后显式 attemptOf 保留原请求；状态不明时使用 pending/retry-submission，不能生成替代键。
