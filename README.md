# Armillary

**Armillary 是面向自有服务器和计算集群的分布式智能体运行环境（Agent Runtime）。** 推理服务、常驻服务 Armillarium 和执行设备可部署在同一台机器上，也可分布在不同网络。

- **会话状态**　Armillarium 持有会话，通过智能体配方（Agent Recipe）组合主模型、专用推理服务、知识库、工具与设备。切换主模型后，长期记忆和知识索引仍可用。
- **推理与执行**　各地工作站共用模型网关，云端 API 凭据由 Armillarium 保管。项目和工具链可留在本机。
- **断线恢复**　客户端断开后，Armillarium 继续调度任务。其他获准的客户端可续接事件并处理审批。执行设备断线后，服务端按原调用标识核对回执。

**技术导航**　[应用场景](#应用场景) · [Android 移动终端](#android-移动终端) · [系统架构](#系统架构) · [故障恢复](#状态一致性与故障恢复) · [跨网络部署](#跨网络部署) · [应用接口](#应用接口) · [源码组合](#运行平台与源码组织)

**界面速览**　[工具回执](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#网页控制台) · [设备授权](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#设备卡片与硬件详情) · [配方全图](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#智能体配方) · [多模态](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#多模态与专用推理) · [记忆召回](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#记忆条目与原文追溯) · [审批规则](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#授权审批与执行记录) · [定时触发](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#定时任务与事件触发) · [终端大厅](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#星空时钟与虚拟伙伴)

| 仓库 | 负责的边界 | 从哪里读起 |
| --- | --- | --- |
| [Protocol](src/Protocol) | HTTP、事件流、消息结构与跨语言绑定 | [原生调用契约](https://gitlab.rothmary.com/Armillary/Protocol/-/blob/main/README.md#从-openapi-核对调用契约) · [设备身份](https://gitlab.rothmary.com/Armillary/Protocol/-/blob/main/README.md#身份核验与一次性配对) |
| [Kernel](src/Kernel) | 服务端与设备端共同遵守的执行规则 | [授权交集](https://gitlab.rothmary.com/Armillary/Kernel/-/blob/main/README.md#授权与资源范围) · [回执与重放](https://gitlab.rothmary.com/Armillary/Kernel/-/blob/main/README.md#写入成功但未收到回执) |
| [Server](src/Server) | Armillarium、会话调度、模型网关与持久化 | [执行周期](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#会话与执行周期) · [模型路由](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#模型网关) · [工作流](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#escapement-工作流) |
| [Client](src/Client) | 网页、终端、编辑器、设备节点、移动连接与本机工作区 | [工作台](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#工作台) · [设备接入](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#异地设备接入) · [移动连接](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#android-移动终端) · [断线恢复](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#地址切换与断线恢复) |

---

## 应用场景

**模型推理、任务执行与人工操作可以分别在不同设备上进行。** 同一套部署可供多个智能体、团队和应用共享。

### 本地推理与模型共享

![推理网关中并列的本地推理实例和云端供应商](docs/images/readme/backends.png)

Armillarium 按用途管理[服务连接](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/服务目录与推理计费.md)。推理网关分别列出对话模型与专用推理服务，主模型可以按任务调用语音识别、嵌入、重排和图像生成服务。知识源与邮箱账户分别在知识库和邮箱中管理。检索文档或读取邮件后，只有实际调用的推理服务适用模型价目。

推理网关可同时接入集群上的 vLLM、SGLang、TensorRT-LLM，工作站上的 Ollama、llama.cpp、LM Studio，以及 Apple 芯片设备上的 MLX-LM。DeepInfer 的离线引擎可通过[本机适配器](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/本地推理引擎与Muse.md)提供文本对话。智能体通过[专用模型](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#多模态与专用推理)提供文本嵌入、重排、文字识别（OCR）和语音合成。共用同一块 GPU 的服务可统一设置并发上限。

- **替换本地模型**　智能体通过能力别名调用服务。只要输入输出契约不变，更换 OCR 模型只需调整绑定，原有工作流无须修改。
- **调用云端模型**　[模型网关](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#模型网关)统一管理 OpenAI、Gemini、DeepSeek、Seed、Grok 和 Muse 的凭据、路由和用量，保留各自的原生参数与工具协议。
- **按用途选择模型**　同一会话可为主推理、上下文摘要和外部咨询分别指定本地或云端模型，逐次核对选择依据与费用。
- **多实例共享 GPU**　服务器通过[模型 API](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#原生协议与跨实例调用)向其他实例开放指定模型。各实例独立管理会话、工具权限与预算，无须重复部署或分发上游凭据。

### 多设备管理与跨设备协作

![七台实际设备与六种示例节点同屏，逐台显示 CPU、内存、显卡和授权情况](docs/images/readme/devices.png)

前 7 张卡片来自实际设备，包括 Prism、软路由和 VPS（FRP）。后 6 张用于展示不同硬件配置，两张集群卡片各代表一台节点。处理器与显卡按单机汇总，具体选型见 [Client 的硬件配置说明](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#设备卡片与硬件详情)。

- **服务器推理，工作站执行**　[同一智能体](#分布式执行与责任归属)调用服务器上的模型，在工作站的授权目录中使用现有编译器和依赖。项目无须整体复制到服务器，工作站也无须部署大模型。
- **设备选择**　智能体可查询[已授权设备](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#设备登记与跨设备执行)的在线状态、硬件和程序。远程任务可指定设备，也可按系统、程序、内存和显存筛选。审批前即可核对目标。
- **跨网络接入**　[异地设备](#异地设备接入)可主动连接 Armillarium，无须先加入同一 VPN。管理入口可留在可信网络，智能体按授权访问文件、程序和终端。
- **共享模型**　家中或办公室的 Armillarium 为各地节点[统一调用模型](#跨设备推理与网络出口)。管理员可集中轮换云端 API 密钥、调整网络出口，无须逐台修改配置。
- **文件传输**　设备可直接互传文件和目录。两端无法直连时，Armillarium 可[实时转接或分块中转](#文件传输与完整性校验)，无须预先挂载共享文件系统。
- **共享终端**　智能体可在获准的设备上运行多个[交互式终端](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#设备登记与跨设备执行)。操作者可接入同一终端查看历史输出、输入命令，断开后程序仍可继续运行。
- **可恢复的操作系统环境**
  - 需要长期保留工具链时，多个会话可按授权复用[常驻沙箱](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#沙箱管理)。
  - 需要同时测试相互冲突的依赖时，各会话可从同一模板获得独立虚拟机。任务完成后可保留指定成果，将环境恢复至初始状态。

![沙箱列表显示常驻与独享模式、就绪状态和停机后的操作](docs/images/readme/guests.png)

示例中的 `build-linux` 可供多个会话使用，`review-pr` 由单个会话独享。已停止的 `docs-preview` 可以重新启动、重置或销毁。

### Android 移动终端

**智能体可以在获准的 Android 应用里操作控件，获授权的操作者可以在网页上观看并发起接管。** 例如，给智能体一台测试用模拟器，让它在 Google 时钟里切到「秒表」，确认页签切换后返回「时钟」。管理员在本机只登记两个页签，在[配方中只授权启动、观察和点按](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/android/controls/README.md#只授权时钟页签切换)。智能体可以切换页签。

网页「移动终端」单独列出 Android 模拟器和通过 USB 连接的真机。管理员可查看接入位置、在线状态、控制权和待核对结果，从终端列表进入配方设置应用权限。计算设备的文件、程序、Shell 和交互式终端有各自的授权。仅需操作 Android 的配方可以将 `Devices` 设为 `[]`。

| 使用者 | 能看到什么 | 能做什么 |
| --- | --- | --- |
| 智能体 | 获准的应用与动作、控件角色、可用状态、预设标签和短期引用 | 启动应用、观察页面，按引用点按、滚动或填写预置内容，使用获准的返回操作 |
| 只读观看者 | 点眼睛图标查看当前整屏 | 观看智能体操作，关闭窗口或隐藏页面即停止取图，控制权保持不变 |
| 人工操作者 | 控制状态、待核对的操作，接管后可加载单独配置的交互投屏 | 暂停、接管、交还。在观看窗口点「接管」，确认「结束接管」后可在原窗口继续观看 |

自有应用可提供专用桥。没有专用桥的应用可用[通用控件桥](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/android/controls/README.md)，由管理员逐个审核页面和控件。未配置适配器时只能登记和查看清单。普通安装无需 Android 环境。要开始使用，请看[接入与授权](#android-接入与授权)和[一次控件操作](#一次-android-控件操作)。

### 智能体协作与任务管理

![从主模型向下追踪工具、知识库、子智能体和专用推理实例](docs/images/readme/composition.png)

从中央的主模型往下读，可以看到这套配方开放的 36 个工具、16 项能力、子智能体、技能和工作流。沿 OCR、语音或图像分支继续往下，就能找到实际承载它的后端。

- **工具复用**　[智能体配方](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#智能体配方)限定自定义 MCP 服务、技能（Skills）与函数工具的使用范围及审批条件。主智能体和审核智能体可共用同一 MCP 服务，前者读写文件，后者只读。
- **跨设备通信**　同一 Armillarium 内，同一主体的会话可按配方授权[互发消息](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#会话间通信)，各自保留历史与权限。构建完成后，智能体可通知测试机上的智能体并接收结果。接收方可自动唤醒或等候人工输入。
- **多模型分工**　采用不同模型的智能体可以在各自的权限范围内协作。
  - 主智能体可将并行任务委派给[子智能体团队](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#父子任务与并发执行)，统一限定费用和执行时间。
  - 仅需一次独立判断时，可向其他模型发送指定问题与选定材料，无须授予工作区访问权限。
- **跨客户端接手**　终端与浏览器可同时管理多个会话、子智能体和后台作业。智能体在授权范围内读写代码仓库、执行命令和操作远程设备。
  - 发起端断开后，Armillarium 继续调度任务，其他获准的客户端可查看进度、处理审批并核对[执行回执](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#执行与审批)。
  - 结果不明时先核实原调用，避免重复执行。

### 知识管理、自动化与应用集成

![ConditionalDelivery 画布中三个上游节点向 deliver 提供输入](docs/images/readme/workflow.png)

选中 `deliver` 后，右侧列出它从哪些节点取值。沿连线可分别追到 `approval`、`content` 和 `checkpoint`，再检查交付条件和输出变换。

- **长期记忆与检索增强生成（RAG）**　项目文档、指定的对话和工具结果可按授权收录为原文，在本机建立索引并检索。更换主推理模型后，已有记忆与知识索引仍可使用。多个实例还可按授权[共享选定的记忆资料](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#记忆范围与跨实例共享)。
- **本地模型联网检索**　智能体可使用自建搜索服务查找资料，读取网页并保留[可核查的原文与引用](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#联网检索与网页取证)。更换推理模型时可以继续使用相同的搜索服务、访问规则和证据记录。
- **可重复运行的工作流**　[Escapement](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#escapement-工作流) 可编排调研、写作与审核，按审核结果决定返工或交付。
  - 多模态流程可并行调用图像理解与文字识别模型，再根据知识检索结果生成回答并合成语音。
  - 同一流程定义可按计划或由外部事件反复触发，沿用交互会话中的工具授权与审批机制。
- **多个应用共用推理服务**　应用可通过[模型 API 与 Agent API](#应用接口)分别调用指定模型或委派完整任务。各应用共用模型实例与计算资源，通过独立密钥分别限定可访问的模型路由、配方和工作区，并按应用核算用量。

---

## 系统架构

### 分布式执行与责任归属

同一智能体可以同时使用多台设备。下图中，GPU 服务器负责模型推理，工作站保留项目文件与构建环境，测试机提供另一种运行环境。移动连接负责操作 Android 应用。操作者从笔记本访问会话，Armillarium 负责组织上下文、调度工具并记录每次操作的结果。

```mermaid
flowchart TD
    U["笔记本 · 终端或浏览器"] <-->|任务、审批与进度| H["Armillarium · 会话与调度"]
    H <-->|推理请求与响应| M["GPU 服务器 · 大语言模型"]
    H <-->|文件操作与构建| A["工作站 · 项目目录与工具链"]
    H <-->|远程程序与回执| B["测试机 · 目标运行环境"]
    H <-->|本机私有连接| C["移动连接 · 控制与回执"]
    C <-->|ADB| D["Android 模拟器或 USB 真机"]
    A -.->|经审批传输构建产物| B
```

图中虚线表示文件传输。工作站和测试机可以直接传输构建产物，也可经 Armillarium 转接或中转。无论文件经由哪条路径传输，调用、审批和回执均由 Armillarium 管理。

### 四层架构

同一发行版的服务端与原生客户端采用相同的四层结构，共用同一版本的通用内核（Kernel）。

- **通用内核**　独立于数据库、网络协议、操作系统和界面框架。各端通过接口提供本机的存储与执行驱动，内核在执行端校验授权和预览、登记尝试并核对结果。
- **核心服务**　Server Core 管理会话、网关、存储和审批，Client Core 管理身份、连接与本机能力。
- **编排层**　组织任务的执行过程。
- **界面与程序层**　提供服务入口和交互界面。

```mermaid
flowchart BT
    K["① Kernel · 授权交集、预览校验、派发与回执"]
    S["② Server Core · 会话、网关、存储、审批"]
    C["② Client Core · 身份、连接、本机能力"]
    SO["③ 服务端编排 · 智能体、工作流、定时任务"]
    CO["③ 客户端编排 · 提交、观察、恢复、设备连接"]
    H["④ Armillarium · 服务入口"]
    UI["④ CLI、交互终端与设备程序"]
    W["④ 网页控制台与外部应用"]
    K --> S --> SO --> H
    K --> C --> CO --> UI
    H <-->|Protocol| UI
    H <-->|Protocol| W
```

图中单向箭头表示下层向上层提供的能力，双向箭头表示跨端通信。

- 服务端与客户端各自依赖本端的下层接口，通过 **Armillary Protocol** 交换请求、事件、审批决定和执行回执。
- 协议仓库统一定义数据结构、操作语义、权限范围与错误代码，生成 Rust 和 TypeScript 绑定。

| 层次 | 服务端职责 | 客户端职责 |
| --- | --- | --- |
| **通用内核** | 核验权限与审批记录，协调资源准入、操作派发和结果校验 | 在设备端采用相同规则，调用本机存储接口登记尝试并保存执行回执 |
| **核心服务** | Server Core 管理身份、配置、会话、审批、网关、存储、记忆、工作区、移动终端绑定与作业 | Client Core 管理协议访问、设备身份、连接状态、本机文件夹、程序能力与移动终端控制 |
| **编排** | 调度主循环、子智能体、Escapement、上下文压缩、触发器和后台维护任务 | 协调输入提交、事件续接、本机执行和设备重连 |
| **界面与程序** | Armillarium 装配服务，提供管理接口、设备入口和网页资源 | 网页控制台、CLI、交互终端和编辑器扩展提供操作入口与状态视图 |

### 执行方式与状态管理

![Reviewer 请求读取 benchmark.csv，审批卡展示路径与允许、拒绝操作](docs/images/readme/decision.png)

同一份 `benchmark.csv`，换成要求审批的 `Reviewer` 配方后，执行停在读取之前。操作者可以先核对路径，再决定是否放行这次调用。

Armillarium 启动时向 Server Core 注册主循环、子智能体循环、工作流引擎和定时调度器。各执行器通过相同的模型、工具与审批接口工作，Server Core 负责资源调度、结果记录和恢复。

| 执行方式 | 决策依据 | 保留的执行状态 |
| --- | --- | --- |
| 主循环 Deferent | 根据用户输入、模型响应与工具结果决定下一步 | 会话上下文、当前轮次、待处理输入和审批 |
| 子循环 Epicycle | 根据委派目标、独立上下文与获准工具决定下一步 | 子任务记录、收件箱、剩余预算和返回结果 |
| 工作流 Escapement | 按流程定义中的节点依赖、分支条件和结果契约执行 | 节点输入输出、重试次数、等待条件与流程版本 |

- **Rust 命令行与无界面客户端**共用客户端编排库，统一处理登录、会话切换、输入提交、审批和断线恢复。
- **网页控制台**通过同一协议独立订阅服务端事件。
- **多端审批**　多个客户端同时答复一项审批时，服务端只接受一次有效决定，并向各端同步结果。

### 一次跨设备文件写入

1. **确定目标并生成预览**　服务端根据会话的工作区绑定选定设备。执行端在已授权目录内定位文件，生成变更预览。
   - 需要人工审批时，操作者可在提交决定前核对设备、路径和文件差异。
   - 等待审批期间，系统释放工作区锁与执行槽。审批记录绑定本次预览。
2. **复核并写入**　恢复执行时，系统重新核验目标设备、权限、审批依据和文件版本。
   - 设备身份或文件版本发生变化时，原预览失效，系统中止本次操作并重新请求确认。
   - 复核通过后，设备登记执行尝试，写入数据，返回携带原调用标识的回执。
3. **记录结果**　服务端在同一事务中保存操作结果和对应事件，网页控制台与终端据此更新会话状态。

执行记录标明发起者、授权依据、核算账户和任务所有者。跨用户审批时，系统记录实际审批人，保留原任务的归属与费用核算关系。

### 一次 Android 控件操作

以[切换时钟页签](#android-移动终端)为例。服务端决定本次任务有权操作哪台终端，移动连接核验实际目标，Android 上的桥在动作发生前复查页面。

1. **选择终端**　`ListPhones` 只列出当前任务获准使用的终端、应用包和动作。配方用 `PhoneId` 标识终端，用 `BindingRevision` 指定经确认的接入版本。换接后即使名称和 ID 相同，旧授权也不能操作新绑定。
2. **取得控制权**　`PhoneLaunch` 启动时钟，应用已在前台时也可从 `PhoneObserve` 开始。Armillarium 为本次运行申请独占租约，移动连接核对目标身份、应用和桥的版本。同一台终端上的应用共用前台和输入焦点，两个任务不能各占一个应用同时操作。
3. **观察页面**　`PhoneObserve` 返回当前页面的观察编号 `ObservationId`。主模型找到标签为 `Stopwatch` 且可用的控件，取出它的短期引用 `Reference`。
4. **点按并复查**　`PhoneTap` 携带终端 ID、包名、观察编号和控件引用。配方要求审批时，服务端先等待决定。执行端再次检查连接、控制权、前台窗口和页面版本。观察已过期、页面已变、控件不唯一或窗口受保护时停止。点按后重新观察，确认「时钟」页签可用，再用新引用返回。

移动连接只接受约定的动作。滚动用 `PhoneSwipe`，输入用 `PhoneInput` 指向本地准备的 `ContentId`，通用桥的 `PhoneKey` 只触发预先指定的返回按钮。

**局部识别与人工观看分别授权。** 如果按钮需要视觉识别，`PhoneScreenshot` 只能按本次引用截取允许识别的按钮区域。服务端经配方的 `PhoneVision` 绑定交给本机视觉模型分类，主模型只收到固定词表中的标签和不可信标记。

### 人工接管与交还

网页「移动终端」、终端工作台 `/phones` 和 CLI `armillary phone control` 共用控制状态。**暂停**会阻止新操作。**接管**还要等待在途动作结束并核对结果，控制请求返回 `Human` 后才能开始人工操作。关闭投屏窗口仍保留人工控制权，须显式交还。

已列出或使用该终端的主任务会在下一轮推理前收到控制状态变更。人工控制期间，智能体仍能看到获授权的终端，操作请求会被拒绝。交还后，旧控件引用失效，智能体须重新观察。

### 状态一致性与故障恢复

| 事件 | 处理机制 |
| --- | --- |
| 输入提交后未收到确认 | 客户端保留原始内容和提交标识。相同请求返回原结果，复用同一标识提交不同内容时返回冲突。 |
| 事件流中断 | 客户端从已确认的事件游标续接。历史事件无法补齐时重新读取会话快照，并保留本地草稿。 |
| 工具已派发但未收到回执 | 按调用标识查询执行端记录。确认成功的操作复用原结果，状态不明的操作进入待核实列表。 |
| Android 点按后断线 | 移动连接保留原调用编号。重连后只查原回执。结果仍不明时阻止后续操作，避免重复点按。 |
| 工作流在等待期间中断 | 依据持久保存的节点状态、信号或定时条件恢复执行，唤醒后重新申请资源。 |
| 运行期间配置更新 | 已受理的调用保留各自的配置快照，新轮次读取最新生效的设置。 |

- **内部状态**　服务端通过存储服务统一访问 SQLite。涉及多个内部服务的状态变更在同一事务中提交。
- **外部操作**　模型调用、设备写入与邮件发送等操作通过调用标识关联请求和回执。执行结果不明时，系统保留待核实状态，直至完成对账。

当调用方只观察到超时，设备可能已保存回执，也可能在写入后、保存回执前退出。两种情况的处理见内核的[执行尝试与回执](https://gitlab.rothmary.com/Armillary/Kernel/-/blob/main/README.md#写入成功但未收到回执)。

遇到「结果待核对」，先在网页查询状态或执行 `armillary phone control PHONE_ID Inspect`。若仍无法判定，由移动连接所在机器的操作者用 `armillary phone review NAME` 查看完整调用编号，核实应用记录后用 `armillary phone reconcile` 登记已执行或未执行，再由服务端读取原回执。证据不足时保留阻断。详见[本机核对步骤](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#移动终端结果核对)。

---

## 跨网络部署

一条跨设备任务可能同时经过设备连接、推理请求和文件传输三条路径。

### 异地设备接入

异地节点主动连接 Armillarium，通过服务器发送事件（SSE）接收任务，并向服务端提交执行结果。位于网络地址转换（NAT）之后的设备也能提供文件访问、程序执行和交互式终端，无须为这些操作开放入站端口。

#### 管理入口与设备专用入口

![设备专用入口显示 TCP 和 WebSocket 连接、TLS 版本、密钥交换与地址迁移命令](docs/images/readme/connections.png)

上方显示设备专用监听地址，逐行可查承载方式、TLS 版本和密钥交换算法。展开底部说明可查看换址命令。

**只为异地节点提供接入时，公网只需转发设备专用端口。** 网页控制台、账号登录和管理 API 可以全部留在内网。设备端口默认不启用，需在 Armillarium 中单独配置。已经通过管理入口连接的节点可以逐台迁移，两个入口共用设备身份、权限和任务记录。

```mermaid
flowchart TD
    U["操作者 · 网页控制台或 CLI"] -->|登录、授权与任务调度| A["管理入口"]
    D["异地设备"] -->|加密 TCP 直连或透传| B["设备专用入口"]
    D -->|WSS| P["HTTPS 反向代理"]
    P -->|转发加密的设备连接| B
    A --> H["同一 Armillarium 实例"]
    B --> H
```

- **管理入口**　提供管理网页、账号登录、权限配置和任务发起等操作。
- **设备专用入口**　仅提供身份核验、配对、续约、接收调用、返回结果及参与已授权的文件传输等节点操作。

例如，路由器可将 `home.example:18643` 的 TCP 流量转发到 `192.168.10.100:8643`，管理入口 `8642` 不做公网映射。若改用 VPS 反代，可让设备通过 `wss://devices.example` 接入，代理只回源到设备监听。远程操作网页控制台仍需独立的管理访问路径。

节点地址和切换步骤见[客户端接入配置](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#异地设备接入)，连接认证见[设备协议](https://gitlab.rothmary.com/Armillary/Protocol/-/blob/main/README.md#身份核验与一次性配对)。

### Android 接入与授权

**操作者可以远程访问控制台，移动连接与 Armillarium 部署在同一台 Unix 主机上。** `armillary phone serve` 监听私有套接字，Armillarium 主动连接它。移动连接通过 Android 调试桥（ADB）访问本机模拟器或已授权调试的 USB 真机。它独立于计算设备的配对和专用端口，部署时无需向网络开放 ADB。

1. **配置连接**　在服务端的 [`PhoneConnectors`](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#可选的移动终端目录) 中将接入标识绑定到一个主体和私有套接字。用同一系统账号[启动移动连接](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#android-移动终端)，为它指定独立的状态目录。调试目标、终端身份校验材料和本机回执保存在连接端。
2. **选择接入方式**　只需清单时，在「移动终端」选择接入节点，扫描并确认目标。需要操作应用时，先按[应用适配说明](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#可选的-android-应用适配)准备登记文件，用 `armillary phone add phone.json` 在连接端登记，再在控制台核对候选。
3. **核对本地策略**　按包名固定应用、拆分包与桥的摘要，通用桥另列出允许的 Activity 和控件。专用测试环境可选 `Isolated`。保留人工输入的环境用 `Shared`，外部操作可能改变页面。共享 USB 终端上的每个应用都要配置通用控件桥。
4. **授权配方**　服务端用 `Jobs.ListPhonesDescription` 和 `Jobs.PhoneDescriptions` 启用相应工具。配方的 `Phones` 逐项指定终端 ID、绑定版本、包名和动作，`Permissions.AllowedTools` 开放工具，`Permissions.RequireApproval` 指定需要逐次批准的调用。
5. **换接或停用**　先核清未决操作并交还控制权。换接要由原连接确认停止，再为新绑定重新授权。原连接无法核实时保持冻结。永久停用时，先在服务端解除绑定，再移除本机登记。

智能体实际可用的范围取决于主体和凭据的授权、会话创建时的配方快照、当前配方与本机策略的交集。撤销权限后，旧会话不能凭快照继续操作。新增应用授权后，应在新会话验证。绑定沙箱的会话不能使用移动终端。

**观看与交互投屏可分别部署。** [`PhoneWatches`](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#只读观看移动终端) 指向同机只读采集器，服务端每次取图前后都核对权限和绑定。[`PhoneScreens`](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#可选的网页投屏) 指向受信的 HTTPS 投屏页面，浏览器在接管成功后才加载。投屏服务须自行限制直接访问。两项配置都绑定终端 ID 和版本，换接后要重新核实目标。

### 跨设备推理与网络出口

在一次异地构建中，**任务执行位置和模型请求的网络出口可以分别选择。**

- **笔记本**　操作者发起构建，查看进度并处理审批。
- **异地工作站**　运行编译器并返回日志，只需持有自己的设备凭据。
- **家中的 Armillarium**　保管云端 API 密钥，通过模型网关选择模型和服务商，调用模型分析报错。
  - **经代理访问**　服务商通常看到代理的最终出口 IP。
  - **直接访问**　服务商看到服务器所在网络的公网出口 IP。

模型请求由 Armillarium 发起，出口取决于服务器及其所在网络的路由和代理规则。工作站可以独立切换局域网和公网入口。

### 文件传输与完整性校验

同一 Armillarium 实例下，通过不同入口连接的设备可以互传文件和目录。每次传输均作为独立作业跟踪。无论文件经过哪条路径，服务端均负责授权、审批、进度记录和签收。

| 传输方式 | 数据路径 | 服务端职责 |
| --- | --- | --- |
| 直传（Direct） | 两台设备直接建立加密连接 | 协调连接，文件内容直接在设备间传送 |
| 实时转接（Bridge） | 两端分别连接 Armillarium，由服务端转发双方加密的数据流 | 仅转发密文，文件内容不落盘 |
| 分块中转（Relay） | 发送端分块上传，接收端下载并签收 | 按容量配额和保留期限暂存分块，断线后仅补传缺失部分 |

- **传输前**　审批预览列出源路径、目标路径、文件数、总大小和 SHA-256 摘要。覆盖已有文件时还须核对目标文件原有的摘要。
- **传输后**　接收端完成写入与校验后，文件才在目标路径可见。

---

## 应用接口

使用模型 API 时，应用自行组织推理过程。使用 Agent API 时，Armillarium 管理任务的执行周期。两类接口共用模型网关、凭据授权、资源配额与用量账本。

| 接口特性 | 模型 API | Agent API |
| --- | --- | --- |
| 调用对象 | 获准访问的模型路由 | 获准使用的智能体配方 |
| 应用提交 | 对话、媒体、工具定义、输出约定和可调参数 | 任务、会话设置、工作区与获准的模型选择 |
| 执行控制 | 调用方应用 | 服务端智能体循环或工作流 |
| 返回结果 | 文本增量、候选、工具调用、用量与完整结果 | 一次性运行结果，或可持续交互的会话及其事件与产物 |
| 授权目录 | `/Api/V3/Models` | `/Api/V3/Recipes` |
| 提交调用 | `POST /Api/V3/Models/{Model}/Calls` | `POST /Api/V3/Recipes/{Recipe}/Runs` |

### 移动终端管理接口

管理客户端通过以下[原生接口](https://gitlab.rothmary.com/Armillary/Protocol/-/blob/main/http/openapi.json)操作当前主体范围内的终端。调用方还需具备 `Grants.Phones` 中相应的终端范围。模型通过配方工具发起[控件操作](#一次-android-控件操作)。

| 用途 | Protocol 3.0 接口 | 授权条件 |
| --- | --- | --- |
| 查询目录与详情 | `GET /Api/V3/Phones`、`GET /Api/V3/Phones/{PhoneId}` | `Phones:Read` |
| 发现、登记与认领 | `POST /Api/V3/Phones/Scan`、`POST /Api/V3/Phones/Register`、`POST /Api/V3/Phones` | 读取和 `Phones:Manage`，候选尚无终端 ID，需全部终端范围 |
| 换接与解除绑定 | `POST /Api/V3/Phones/{PhoneId}/Rebind`、`POST /Api/V3/Phones/{PhoneId}/Retire` | 读取和管理权限，换接需全部终端范围 |
| 按需读取一帧 | `GET /Api/V3/Phones/{PhoneId}/Screen` | 读取权限和单独的观看授权 |
| 查询控制状态、暂停、接管与交还 | `POST /Api/V3/Phones/{PhoneId}/Handoff` | 读取、`Phones:Control` 和 `Approvals:Write`，远程切换还需登记时启用 `RemoteHandoff` |

- **终端标识**　Protocol 3.0 移动资源的 `Device` 字段保存移动连接的接入标识。配置配方时取 `Phone.PhoneId` 和 `BindingRevision`，不要填接入标识或 ADB 序列号。
- **控制版本**　先用 `Inspect` 查询状态，再用最近一次返回的 `Version` 请求 `Pause`、`Takeover` 或 `Return`。旧窗口持有的版本不能交还另一次接管。
- **工具授权**　智能体使用终端另需 `Phones:Use`。

### 作为上游模型供应商

Armillarium 可向外部应用或其他 Host 提供获准的模型路由。调用侧通过[原生模型接口](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/guides/原生模型接口与跨主机调用.md)发现模型，读取控制项、上下文与输出限制、供应商工具和候选价目。跨 Host 续接引用供应侧保存的原始调用记录，保留推理签名、媒体和工具活动。使用 OpenAI SDK 的应用可凭同一把密钥接入 [Chat Completions 兼容接口](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/guides/OpenAI兼容接口.md)。

### 从 OpenAPI 核对调用契约

两个创建接口都要求 `Armillary-Protocol` 和 `Idempotency-Key`。调用方应分别保存请求幂等键、返回的资源标识和事件游标。请求字段、响应类型、断线续读及可运行的查询见 [Protocol 的 OpenAPI 示例](https://gitlab.rothmary.com/Armillary/Protocol/-/blob/main/README.md#从-openapi-核对调用契约)。

## 运行平台与源码组织

- **服务端**　Armillarium 运行于 Linux，网页控制台随服务端发行。
- **客户端**　Rust 客户端覆盖 Linux x64、Linux ARM64 和 Windows x64。
- **Android**　模拟器与 USB 真机作为移动终端接入。移动连接由 Unix 上的 CLI 提供，应用操作另需在 Android 端安装审核过的桥。
- **集成仓库**　记录每个版本对应的协议、内核、服务端和客户端源码修订。

### 从协议追到执行端

以下路径相对于集成仓库根目录。核对跨仓行为时，先确认四个子模块与 [`integration/sourceLock.json`](integration/sourceLock.json) 一致。已有工作区可直接运行只读检查。

```sh
git submodule status
python3 integration/gates/pins.py
```

以一次远程工具调用为例，排查时可沿四个仓库追踪同一个调用标识。

1. [Protocol](https://gitlab.rothmary.com/Armillary/Protocol/-/blob/main/README.md#设备调用与事件流) 定义设备订阅、调用标识和应答格式。
2. [Server](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/README.md#设备调度与执行结果) 根据会话绑定和授权选定设备，派发调用并等待回执。
3. [Client](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/README.md#设备登记与跨设备执行) 在目标设备上解析工作区，核对本地授权与文件版本。
4. [Kernel](https://gitlab.rothmary.com/Armillary/Kernel/-/blob/main/README.md#工具派发与结果校验) 在执行端登记尝试、验证返回结果，并决定重复请求能否复用回执。

追踪一次 Android 点按时，从 [Kernel 的主体与凭据授权交集](https://gitlab.rothmary.com/Armillary/Kernel/-/blob/main/src/Authority.rs)和 [Server 的配方过滤](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/core/services/src/DeviceGrants.rs)确认可用范围，再看[租约、派发与回执查询](https://gitlab.rothmary.com/Armillary/Server/-/blob/main/core/services/src/Jobs/Phones.rs)。[Protocol 的移动连接协议](https://gitlab.rothmary.com/Armillary/Protocol/-/blob/main/bindings/rust/src/Mobile.rs)用连接内的序号匹配应答，跨连接核对则使用原调用编号。[Client 的执行端](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/core/src/Phones/Control.rs)核对观察引用，记录执行尝试并调用 [Android 控件桥](https://gitlab.rothmary.com/Armillary/Client/-/blob/main/android/controls/Bridge.java)。

- **构建与集成示例**　[集成交付说明](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/integration/README.md)列出子模块检出、构建和安装步骤。[远程命令](integration/examples/remoteExecution/README.md) · [工作流等待与恢复](integration/examples/workflowWaits/README.md) · [上下文计量](integration/examples/contextMetering/README.md)

### 项目命名

Armillary 得名于浑天仪。主循环与子循环沿用古典天文学术语，表示主任务与委派任务的从属关系。

- **Deferent（均轮）**　主智能体循环。
- **Epicycle（本轮）**　子智能体循环。
- **Escapement**　工作流引擎得名于钟表的擒纵机构。它依据节点依赖、资源状态与审批条件控制流程进度。

Armillary 由 Stardust Reverie Technology Co., Ltd. 开发。[版权声明](LICENSE.md)

## 延伸阅读

- **项目与交付**　[产品蓝图](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/项目蓝图.md) · [交付与设计文档](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/README.md)
- **运行与交互**　[运行时分层](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/运行时分层架构.md) · [Agent 循环](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/Agent循环架构.md) · [工作台与关注视图](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/工作台与关注视图设计.md)
- **模型与知识**　[模型网关与路由](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/模型网关与路由架构.md) · [记忆与检索](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/记忆与检索架构.md) · [工作流创作与运行图](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/工作流创作与运行图.md)
- **接口与设备**　[应用接口与凭据](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/ArmillaryAPI与凭据设计.md) · [异地设备接入设计与实现](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/Armillary异地设备接入设计与实现.md) · [设备接入验收](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/独立设备接入端口.md)
- **Android 移动终端**　[接入与授权](#android-接入与授权) · [管理接口](#移动终端管理接口) · [通用控件与结果核对](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/Android手机接入调研.md#通用控件与结果核对) · [模拟器验证与交付记录](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/Android手机接入调研.md)
- **沙箱管理**　[沙箱与会话](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/沙箱操作与会话.md) · [沙箱宿主管理服务](https://gitlab.rothmary.com/Armillary/Armillary/-/blob/main/docs/delivery/沙箱宿主管理服务.md)
