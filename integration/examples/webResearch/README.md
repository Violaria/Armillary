# 网页调研配置示例

这些文件供新 Host 管理员按机器参数调整。SearXNG 是搜索提供方之一，网页抓取、权限、预算和证据管理在共享 Runtime 中执行。Brave 使用独立原生适配器；凭据与参数按 `research providers` 返回的 schema 配置。

`hostFragment.json` 合并到服务器或嵌入式 Host 配置，保留原字段：

- `internal` 只用于显式授权的本机搜索服务；示例端点为 `http://127.0.0.1:7888/search`。
- `proxy` 强制经过所填 HTTP 代理，`proxySecretRef` 指向保存原始 `用户名:密码` 的私有文件，文件不能带换行。
- `resolver` 指向管理员已有的真实 DNS TCP 监听。示例 `127.0.0.1:6053` 必须按实际环境替换。Fake-IP 不可用于目的地址验证；解析／代理故障停止请求。
- 工具描述由 Host 配置。把模型、提示词和权限组合进 Recipe 后才在新 Session 开放。

`configs.json` 按依赖顺序列出两个 ResearchScope、一个 WebSearchInstance 和一个 WebSearchRecipe。先修改本地搜索端口及对应 allowedOrigins／allowedPorts，再逐项将 body 保存为独立文件并发布：

```bash
armillary config publish researchScopes --file localSearch.json
armillary config publish researchScopes --file publicWeb.json
armillary config publish searchInstances --file local.json
armillary config publish searchRecipes --file web.json
```

`revision: 1` 与 `--expected 0` 表示新配置。更新已存在配置时明确选择新版本；不覆盖旧会话的冻结引用。`allowedOverrides` 只允许模型修改列出的原生参数路径，示例允许页码；完整管理员原生参数保存在 nativeParameters。`maxResults` 控制标准结果数量，原生响应另存 Session 产物。

给已有 AgentRecipe 发布一个新版本，保留它的模型／路由、外部 prompts、预算及已有权限。在 `permissions.allowedTools` 增加 WebSearch／WebFetch，并加入以下 `research` 字段，然后用该版本创建 Session：

```json
{
  "search": {"web": {"id": "web", "revision": 1}},
  "fetchScope": {"id": "publicWeb", "revision": 1},
  "budget": {"maxRequests": 6, "maxTotalBytes": 8388608}
}
```

search 的键是模型可选择的绑定别名。预算由主循环、子 Agent 和工作流共同使用；已发送而结果未知的调用保留预算，先核对原调用。Scope 的 maxWireBytes／maxDecodedBytes／maxTextBytes 分别限制传输实体、解压后数据和抽取正文；timeoutMs 覆盖等待及网络请求，maxRedirects 限制逐跳重新验证的跳转。

