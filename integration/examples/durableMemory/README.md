# 跨 Session 长期记忆

本例使用独立的 MemoryStore 和 MemoryRetriever：`sqliteMemory` 持久保存 Markdown 文档，`textMemory` 做有界文本匹配。没有固定嵌入模型。后续存储或检索实现通过 `Host::open_with_memory_extensions` 注册独立版本 ID，仍须满足条件修改、幂等和取消契约。

`projectMemory@1` 仅授权工作区 `project`，namespace 为 `project`。`memory@1` 在 chunked@2 的模型、工具、Skills 和压缩配置上增加记忆绑定；新建 Session 后生效。跨工作区共享需要空间的 workspaceIds 和 Recipe 的绑定同时显式授权。服务 Host 与嵌入 Host 使用各自的数据目录，同名 namespace 不会自动同步。

## 导入和使用

先导入本项目已有的模型、Skills、contextSummary 和 contextChunkSummary@2 等依赖。将 [toolDescriptions.json](toolDescriptions.json) 的五项合并到目标 Host 配置的 toolDescriptions。服务配置为 `/opt/Armillarium/config/server.json`，嵌入配置为 `~/.config/armillary/host.json`；服务修改后重启 `armillarium.service`，嵌入 Host 下次打开时读取。随后导入版本配置：

```bash
python3 integration/importCapabilities.py --catalog integration/examples/durableMemory/catalog.json
python3 integration/importCapabilities.py --local ~/.config/armillary/host.json --catalog integration/examples/durableMemory/catalog.json
armillary session create --recipe memory --revision 1 --workspace project
armillary session open SESSION_ID
```

`SESSION_ID` 替换为 create 返回的 ID。要求 Agent 保存一项明确确认、以后需要的事实，然后在同配方的新 Session 中询问该事实。Agent 应先读当前文档版本，再写专题和 MEMORY.md 索引。可以用 `armillary --json session get SESSION_ID` 查看 memoryContext；网页和终端显示本次加载时间、Run、空间版本、索引版本、原文字节数和截断状态。内容在下一次 Run 重新加载，既有 Run 的冻结证据不变。

## 配置含义

| 字段 | 示例 | 含义 |
| --- | --- | --- |
| store / retriever | sqliteMemory / textMemory | 分别选择持久化和检索实现 |
| namespace | project | 同一存储内的数据集合；不同空间版本可绑定同一集合 |
| workspaceIds | project | 空间允许访问的工作区 ID |
| maxDocumentBytes | 131072 | 单文档 UTF-8 字节上限 |
| maxTotalBytes | 16777216 | 集合内有效文档总字节上限 |
| maxDocuments | 1024 | 文档键数量上限，含删除墓碑 |
| memory.bindings.project | projectMemory@1，writable=true | Recipe 内的别名、冻结版本和写权限 |
| indexMaxLines / indexMaxBytes | 200 / 25000 | 每个 MEMORY.md 的加载行数和实际 UTF-8 字节上限 |
| prompts.memory | memoryGuidance@1 | 外部记忆行为指令；必需，不在内核中提供 fallback |

最多绑定四个空间。MemoryRead 返回全文及版本、digest、来源和更新时间；MemoryList 返回有界元数据（含墓碑）；MemorySearch 默认字面匹配，不代表语义检索。MemoryWrite 要求 expectedRevision；0 只表示从未存在，写冲突应先读取新版本再决定合并。MemoryForget 使用当前版本生成空墓碑，清除主动召回内容，原会话审计和已有备份保留。索引链接需同步维护。

`memoryDemo@1` 使用单独的 `acceptance-memory-demo` namespace、五个记忆工具和独立预算，仅用于验收，避免把测试内容写入实际项目记忆。服务和本地已通过保存、全新 Session 召回、检索与遗忘测试。会话摘要不会自动转存为长期记忆，后台抽取／整理需另行实现。

SQLite schema 15 的完整备份包含文档、收据和冻结索引。回退到 schema 14 程序时恢复对应旧备份，并从 Host 配置移除这五项新增描述；不能仅切换二进制。
