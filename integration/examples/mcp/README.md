# 显式配置 MCP 工具

Armillarium 使用 `McpServers`。连接配置由机器管理员维护，模型只能调用 Recipe 允许且已固定描述符的工具。配置不通过发现结果自动扩权。

先在 Host JSON 的 `McpServers` 中加入条目，探测时 `tools` 可以为空：

```json
{
  "Id": "knowledge",
  "ProtocolVersion": "2025-11-25",
  "Transport": {"Kind": "StreamableHttp", "Endpoint": "http://127.0.0.1:9382/mcp"},
  "Workspaces": ["work"],
  "TimeoutSeconds": 30,
  "MaxConnections": 4,
  "Tools": []
}
```

本地执行 `armillary --server http://127.0.0.1:8642 --key-file /path/to/key --Json Mcp Probe knowledge`；服务模式执行 `armillary --Server http://127.0.0.1:8642 --TokenFile /absolute/token --Json Mcp Probe knowledge`。输出包含完整远端描述符与摘要。选择需要的工具，将其原始 `descriptor` 原样复制到条目的 `tools`：

```json
{
  "Name": "knowledge.datasets",
  "description": "List datasets from the explicitly configured knowledge service.",
  "Descriptor": {"Name": "REPLACE_WITH_EXACT_DISCOVERED_DESCRIPTOR"},
  "SideEffect": "None"
}
```

上面的 descriptor 是占位符，不能直接启动；必须使用探测到的完整对象。`name` 和 `description` 由管理员定义，远端注解不能改权限。修改 Host 后重启，再在新 Recipe 的 `Permissions.AllowedTools` 中允许本地工具名并创建新 Session。已有 Session 保留旧定义；描述符变化会拒绝新调用，不会自动接受新版本。

有副作用的工具使用 `sideEffect: reconcile`，并在 `Permissions.RequireApproval` 中列出同一个本地名称。调用预览固定服务、版本、工作区及参数摘要，审批后再核验描述符。收到有效响应会记录回执；超时、取消或断线导致结果不明时必须走原有核对流程。

HTTP 凭据通过 `HeaderSecrets` 引用 Host 顶层 `secrets` 中的绝对文件路径；凭据文件仅所有者可读。URL 不放凭据、query 或 fragment。连接视图不会暴露端点、环境或秘密路径。

stdio 条目使用 `transport.kind: stdio`，配置 `program: {path, sha256}`、绝对 `directory`、`arguments`、相对路径到 SHA-256 的 `files`，以及可选 `environment`／`SecretEnvironment`。源文件、配置文件和程序都应固定。三个旧服务工具的适配器与完整配置说明见 `src/Server/core/workers/service-helpers/README.md`；它们通过 MCP 直接运行，不调用 Letta。

CLI：`Mcp List`、`mcp probe ID`。终端：`/mcp List`、`/mcp Probe ID`。网页的 MCP 工具页使用同一组只读管理操作，支持中英拉三语。探测不会执行工具或修改 Session 权限。
