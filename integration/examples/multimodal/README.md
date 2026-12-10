# B13 多模态智能体

这些配置将读图、看图、听音、发音、音色转换和绘画接到同一个 Armillary Session。Runtime 冻结能力、实例、模型及工作流版本。Escapement 组织处理顺序，背景绘图使用独立的持久 Job。

| 能力别名 | 定义 | 驱动 | 输入 | 完整结果 |
| --- | --- | --- | --- | --- |
| `ocr` | `vision.ocr@1` | `miniCpmOcr` | PNG 或 JPEG 引用 | 文字和来源 |
| `vision` | `vision.describe@1` | `vllmVision` | 图像引用和问题 | 视觉回答和来源 |
| `transcribe` | `audio.transcribe@1` | `qwenAsr` | WAV 引用 | 文字、后端报告的语种和来源 |
| `synthesize` | `audio.synthesize@1` | `gptSoVits` | 文字和语种 | WAV 引用 |
| `convertVoice` | `audio.convertVoice@1` | `rvcVoice` | WAV 引用 | 转换后的 WAV 引用和来源 |
| `render` | `image.render@1` | `comfyUi` | 描述 | 经绑定 Job 核对的图片产物 |

## 配置和权限

Host 配置提供 `capabilityDescription`、`jobs.capabilityDescription` 和 `jobs.workflowDescription`，并设置 `jobs.descriptions` 中的作业操作说明。启用证据检索时，配置 `toolDescriptions.WebSearch` 和 Recipe 的 `research.search` 绑定。

先发布 Protocol 仓 `capabilities/` 中对应的定义，再发布实例和能力绑定。实例保存管理员选择的服务地址、凭据引用、资源组和并发上限。使用同一设备的实例在同一个 Host 里须使用相同资源组和并发值。真实设备共用时，部署方还须按该设备的资源预算设置各后端的容量，并核验与其他进程同时运行的情况。

发音绑定的 `parameters` 包含后端服务器上的参考文件 `referenceAudio`、参考文字 `referenceText` 和语种 `referenceLanguage`。支持具有相同 `POST /tts` 契约的 GPT-SoVITS 或 Qwen3-TTS。音色绑定的 `parameters` 固定 `voice` 文件名和 `pitch`，两者由配置管理员选择。RVC 服务取用该声音前须已有使用许可。 发音和换音色绑定的 `maxOutputBytes` 按实际 WAV 时长与采样率配置，单件上限为 8 MiB。40 kHz 单声道 16 位 WAV 每秒约 80 kB。

[绘图绑定示例](renderBinding.json)固定 Qwen-Image 2.1 的 API 图，并由 `promptNode` 指定描述入口、`outputNode` 指定受管理的输出节点。根据现场模型路径选定实例和工作流。发布者审阅图内所有节点和资产。运行输入只提供提示词。ComfyUI 服务须支持外部指定 UUID、按 UUID 的查询及取消 API。

导入本目录的[工作流目录](catalog.json)。在 Agent Recipe 中固定上述能力别名，将 `narrate`、`narrateWithVoice` 和 `transcribeRecording` 分别绑定到 `imageNarrate@1`、`imageNarrateWithVoice@1` 和 `transcribeRecording@1`。将 `narrator` 提示词别名绑定到 `b13Narrator@1`。叙述 Agent 的 `WebSearch` 使用该 Session 已授权的联网调研配置。配方授予 `CallCapability`、`WebSearch`、`StartJob`、`GetJob` 和 `CancelJob`，并保留 `StartJob` 审批。

## 运行

```sh
armillary --json artifact import SESSION --file screenshot.png
armillary artifact list SESSION
armillary workflow start SESSION --file narration.json
armillary artifact export SESSION AUDIO_ARTIFACT --file narration.wav
```

`narration.json` 使用 `{"workflow":"narrate","input":{"artifactId":"IMAGE","question":"图里写了什么？","language":"zh"}}`。需要音色转换时选择 `narrateWithVoice`。录音走 `transcribeRecording`，输入只有 `artifactId`。浏览器的会话媒体面板可导入、浏览、预览和下载。

绘图用 `StartJob` 的 `mediaRender` 执行器，输入示例为 `{"binding":"render","input":{"prompt":"A diagram of an armillary sphere"}}`。使用 Armillary Job ID 查看 `job get`、`job output` 或执行 `job cancel`。后台的 ComfyUI UUID 在派发前保存，失联后查询原 UUID。未知状态留给 Job 对账。

## 产物保留

媒体文件与拥有它们的会话按现有备份、恢复和保留机制保存。原图、原音频及生成产物各有独立引用。两条引用可以共用相同 SHA-256 的存储内容，拥有权仍按会话检查。Store 的孤立产物维护入口只清理经过宽限期、没有引用的内容。当前策略随 Session 保留引用。
