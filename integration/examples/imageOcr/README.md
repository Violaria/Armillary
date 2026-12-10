# 图片附件与 OCR

OCR 使用已有的 `CallCapability` 或 `capability` Job。两种入口都读取会话内的图片引用，完整结果按产物保存。本例接入现有 MiniCPM-OCR 服务。OCR 适配器向配置的 vLLM 实例发送一张 PNG 和固定的文字识别提示，输出文字和图片来源。文件中的例子只用本机地址。

## 配置

1. 管理员确认 OCR 服务地址和模型 ID，使用现有凭据管理方式为实例声明 `secretRef`。创建实例时填写与其他同卡实例一致的资源组和并发配置。
2. 发布能力定义和绑定，并在 Agent Recipe 的 `capabilityBindings` 中加入 `"ocr": {"id":"imageOcr","revision":1}`。给配方授权 `CallCapability`。如需使用后台任务，沿用配方的 Job 审批配置。
3. 新建会话以冻结配置版本。此后可从当前会话导入图片并调用已固定的 OCR 绑定。

```bash
armillary config publish capabilities --file src/Protocol/capabilities/vision.ocr.v1.json
armillary config publish instances --file /path/to/ocr-instance.json
armillary config publish capabilityBindings --file integration/examples/imageOcr/binding.json
armillary --json artifact import SESSION --file /path/to/image.png
```

实例的 `id` 使用 `ocrLocal`，驱动使用 `miniCpmOcr`。若服务暴露的模型 ID 不是 `ocr`，在绑定中填写现场值。

使用返回的 `id` 构造工具输入 `{"binding":"ocr","input":{"artifactId":"ARTIFACT"}}`。工具结果给出文字预览和完整 JSON 产物引用。

```bash
armillary artifact export SESSION OCR_RESULT --file recognized.json
```

图片导入支持 PNG 和 JPEG，文件最多 8 MiB，每边最多 4096 像素。同一会话重传相同的图片会返回已有引用。对其他会话的附件引用会在调用 OCR 服务前被拒绝。OCR 结果包含完整文字、来源附件 ID 和 SHA-256。OCR 服务返回截断结果时，任务返回故障。

嵌入式 Host 使用相同命令和配置格式，每条命令增加 `--local /path/to/host.json`。
