# 远程执行配置

控制端 Host 持有会话、审批和 Job。节点运行自己的 Armillarium，并持有工作区、程序白名单和执行回执。两端可使用不同的工作区 ID。

## 节点

在节点配置中启用 `execution` 和 `ExecutionNode`。使用既有 `bubblewrap` 配置固定 launcher、可执行文件及其 SHA-256。以下字段将节点工作区 `buildWork` 的权限收窄到两个已注册程序。

```json
{
  "ExecutionNode": {
    "Id": "buildNode",
    "MaxConcurrent": 2,
    "Workspaces": {
      "buildWork": ["formatter", "interpreter"]
    }
  }
}
```

给控制端签发独立 Key。Key 具有 `executions:run`，工作区授权只包含 `buildWork`。在另一台机器连接时使用受信任的 HTTPS 入口。隔离测试可用环回 HTTP。

## 控制端

在控制端的 `secrets` 中登记仅所有者可读的节点 Key 文件。启用 `jobs`，提供 `StartJob`、`GetJob` 和 `CancelJob` 的工具描述。配方允许 `StartJob`，作业审批以节点生成的预览为准。

```json
{
  "ExecutionTargets": {
    "build": {
      "NodeId": "buildNode",
      "Origin": "https://build.example.org",
      "SecretRef": "buildNodeKey",
      "Workspaces": {
        "project": "buildWork"
      },
      "Programs": ["formatter"],
      "interpreters": ["interpreter"]
    }
  }
}
```

模型可申请 `StartJob`，审批后由控制端发送已冻结的执行票据。

```json
{
  "Kind": "RemoteCommand",
  "Input": {
    "Target": "build",
    "Program": "formatter",
    "Arguments": ["--check"],
    "TimeoutSeconds": 30
  }
}
```

使用 `armillary Job Get SESSION JOB` 查看结果，用 `armillary Job Cancel SESSION JOB` 发送取消。节点记录接收的票据身份及保留结果。运行租约每次续约至接下来最多 30 秒，且受原执行截止时间限制。连接失效时控制端查原票据。节点重启后无法确认的效果进入待核实状态。

`remoteInterpreter` 使用独立的 `interpreters` 白名单。配置独立程序时应提供绝对路径和 SHA-256。系统目录以外的程序以单个只读文件挂入沙箱，程序所在的目录与账户凭据不会继承。该沙箱关闭外网。依赖模型调用的 Runner 需要一种明确授权、兼容该隔离配置的模型入口。

外部 CLI 可通过已配置的 `terminal` 运行。支持的 OSC 7501 状态以外部自报呈现。终端的审批、取消和完成状态仍由 Job 管理。

外部程序可输出 `ESC ] 7501;state=working:app=my-agent BEL`。帧也可用 `ESC \` 结束。`state` 接受 `idle`、`working`、`blocked`、`done`、`error` 和清除上次状态的 `clear`。终端控件将这条信息显示在 Host 作业状态下方。
