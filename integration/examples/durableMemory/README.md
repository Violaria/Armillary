# 跨 Session 长期记忆

本例的 `memory` 配方让 Agent 把需要长期保留的事实写成记忆条目，存进配方绑定的记忆库 `projectOriginals`。每条条目用几句话写一件事，最多 2048 字节；条目和导入的文档一样切片、建索引，每一轮按混合检索召回与对话最相关的部分。早先会话的原话用 HistorySearch 查找。

## 导入和使用

先按 [sourceMemory](../sourceMemory/README.md) 建立记忆库 `projectOriginals` 并等索引就绪，再导入本项目已有的模型、Skills、contextSummary 和 contextChunkSummary 等依赖。将 [toolDescriptions.json](toolDescriptions.json) 的三项合并到 Host 配置的 ToolDescriptions：服务配置为 `/opt/Armillarium/config/server.json`，修改后重启 `armillarium.service`；嵌入配置为 `~/.config/armillary/host.json`，下次打开时读取。随后导入提示词和配方：

```bash
python3 integration/importCapabilities.py --catalog integration/examples/durableMemory/catalog.json
armillary Session Create --Recipe memory --Workspace project
armillary Session Open SESSION_ID
```

`SESSION_ID` 替换为 create 返回的 ID。要求 Agent 记住一项以后需要的事实，然后在同一配方的新 Session 中询问该事实。网页的「记忆」页默认列出记忆条目，可新增、修改和删除，并列出写下每条条目的 Session。

## 工具与提示词

| 工具 | 作用 |
| --- | --- |
| MemoryWrite | 写一条条目；`Replaces` 给出旧条目及其修订号时，在同一步中删除旧条目。同样的文字只存一条，追加一条出处 |
| MemoryForget | 按条目和修订号删除 |
| MemorySearch | 按词语或短语检索条目，返回条目全文、修订号和写下它的 Session |

条目 ID 为 `Entry:` 加正文的 SHA-256，种类为 CuratedNote；模型写入的条目记录 Session、Run 和工具调用，网页写入的条目记录为使用者所写。配方的 `Prompts.Memory` 引用 `memoryGuidance`，其中规定记忆的四种类型（user、feedback、project、reference）、不应保存的内容，以及先检索、过时则替换的写法。提示词只在配方绑定了记忆库时注入。
