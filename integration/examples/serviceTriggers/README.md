# 服务触发器示例

要求已安装 schema 8，并在 Armillarium 的 server.json 中显式配置
`"triggers": {"maxActive": 8}`。重启服务后 `GET /api/meta` 应包含
`serviceTriggers`。本地前台 CLI 不启用常驻服务调度。

先按相邻 `workflowWaits/README.md` 发布 `escapementWaits` 配方与工作流。
本目录的 publish 文件固定该配方修订和 project 工作区；使用前按实际配置核对。

```sh
armillary trigger publish --file integration/examples/serviceTriggers/cron.json
armillary trigger publish --file integration/examples/serviceTriggers/event.json
armillary trigger list
armillary trigger get weekdayNote
```

发布后状态为 paused。网页“服务触发器”提供时区预览、启用／暂停、版本编辑、
事件投递、触发历史及 Session 跳转；CLI 使用各协议请求的 JSON 文件操作。
启用文件内容为 `{"expectedVersion":1,"state":"enabled"}`：

```sh
armillary trigger state readyNote --file /path/to/enable.json
armillary trigger event readyNote --file integration/examples/serviceTriggers/delivery.json
armillary trigger history readyNote
```

每次接受触发后创建新 Session。到对应 Session 审批 StartJob，Job 完成后核对
结果产物。submitted 只表示 Run 接受；查看 `fire ID FIRE` 可读取 Run／Job 状态。
失去事件回执时保留原投递键和数据重试；修改数据必须使用新的投递键。
trigger.busy 表示前一次任务／容量阻止了接受，稍后使用原键重试。

Cron 示例在 Europe/London 的工作日 09:00 触发，夏令时缺失时刻跳过、重复时刻
取第一次；超过 60 秒宽限后等待人工决定，之前任务尚未结束则延后。jitterSeconds=0
表示没有附加延迟。expiresAtUnixMs=0 明确表示不过期；非零值是 UTC Unix 毫秒。
所有默认值都写入定义，运行时不猜测进程时区。循环补漏会合并，不补跑整个积压区间。

暂停／删除只停止后续接受，已创建的 Session 由自身生命周期管理。修改定义需先
暂停并使用当前状态 version 作为 expectedVersion，同时递增定义 revision。
历史分页使用响应 nextCursor；不通过修改时间或事件键来重跑未知效果。
