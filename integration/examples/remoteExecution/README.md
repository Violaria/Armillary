# 远程命令

会话可以在操作者的另一台设备上运行登记过的程序，例如在有显卡的计算服务器上跑一段计算。设备以 `arml` 加入 Host，调用、审批与结果都经 Host 的设备调用流。

## 设备端

在要运行命令的设备上加入 Host，并登记程序。客户端保存程序的路径与 SHA-256，并在每次运行前核对文件。

```bash
arml device join
arml device add-program python3 /usr/bin/python3
arml device add-program solver /opt/solver/bin/solver
arml device programs
```

保持连接：`arml device connect`，或 `arml device background on` 交给后台进程。设备随连接向 Host 报告 CPU 线程数、内存、GPU（经 `nvidia-smi`）、网卡地址与登记的程序。

## Host 端

1. 在网页「设备」页打开程序旁的开关，允许会话运行它。允许记下的是当时的摘要；程序文件改变后需重新登记、重新允许。
2. 在 Host 配置的 `Jobs` 中写远程命令的说明，并为 `ListDevices` 写工具说明：

```json
{
  "Jobs": {
    "DeviceDescription": "For RemoteCommand, Input runs a program registered on one of the user's devices: Program, Arguments, optional Cwd, TimeoutSeconds, Folder, and Device (#number, name or ID) or Needs.",
    "ListDevicesDescription": "List the user's devices that remote commands can run on, with their hardware and allowed programs."
  }
}
```

3. 配方的 `AllowedTools` 包含 `StartJob`，需要时再加 `ListDevices`。

## 会话的请求

指定设备：

```json
{
  "Kind": "RemoteCommand",
  "Input": {
    "Device": "#3",
    "Program": "python3",
    "Arguments": ["train.py", "--epochs", "10"],
    "TimeoutSeconds": 7200
  }
}
```

按需求选择：Host 在会话主体的设备中选在线、已允许该程序且满足需求的一台，运行中的远程命令最少者优先，相同时取编号小的。没有候选时以 `Device.NoneAvailable` 失败，参数 `Reasons` 列出各设备缺少的条件。

```json
{
  "Kind": "RemoteCommand",
  "Input": {
    "Needs": { "Gpu": true, "MinGpuMemoryBytes": 24000000000 },
    "Program": "solver",
    "Arguments": ["case.nml"]
  }
}
```

`Folder` 指定设备上已允许的文件夹作为工作目录；没有时设备在状态目录下为这个 Job 建一个目录。审批卡片写明运行的设备与命令。批准后设备离线超过 60 秒，Job 以 `Workspace.Offline` 结束。

结果用 `arml job get SESSION JOB` 查看，`arml job cancel SESSION JOB` 取消。设备对同一 Job 只启动一次；连接断开后 Host 重发时得到记下的结果。

## 权限规则

规则的 `Device` 条件只对指定的设备生效，取值为 `#编号`、名称、ID 或 `*`：

```bash
arml permission allow Exec --command "python3 train.py" --more --device "#3"
```
