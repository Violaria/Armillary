# 原文记忆与内置检索

本例在新建的 `sourceMemory@1` Session 中启用项目原文收录、混合检索与证据投影。依赖已有 `esmeralda@2`、`embed@1`、`rerank@1` 和外置系统提示词 `default@1`；移植时先通过配置页面核对并修改这些版本引用。`embed@1` 使用 1024 维 bge-m3，重排使用独立 vLLM 模型。索引位于 Host 数据目录，运行时通过 Rust 库加载。

## 准备档案

`archive.template.json` 的 authority 必须替换为目标 Host 的实际 ID。通过认证的 `GET /api/meta` 可读 serverInstanceId，本地 Host 已初始化后的数据目录含 `host-id` 文件。本地和服务端使用不同身份；为每端分别生成文件。

以下命令针对已部署服务，把生成文件写到用户自己的配置目录。认证文件内容仅由程序读取。

```bash
cd Armillary
python3 - <<'PY'
import json, urllib.request
from pathlib import Path
token = Path('/opt/Armillarium/config/auth.token').read_text().strip()
request = urllib.request.Request('http://127.0.0.1:8642/api/meta', headers={'Authorization':'Bearer '+token})
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open(request) as response:
    identity = json.load(response)['serverInstanceId']
body = json.loads(Path('integration/examples/sourceMemory/archive.template.json').read_text())
body['identity']['authority'] = identity
path = Path.home()/'.config/armillary/projectOriginals.json'
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(body, indent=2)+'\n')
PY
armillary config publish memoryArchives --file ~/.config/armillary/projectOriginals.json
armillary config publish recipes --file integration/examples/sourceMemory/recipe.json
armillary memory rebuild --archive projectOriginals --workspace project --file integration/examples/sourceMemory/rebuild.json
armillary memory status --archive projectOriginals --workspace project
```

等索引出现 ready 和发布指针后再创建 Session。首次索引可为空；之后 worker 跟进已接受原文。已存在的同版本配置应先读取核对；修改配置须发布新 revision，再新建 Session，旧 Session 保留原冻结引用。

## 使用与参数

```bash
armillary --lang zh-Hans session create --recipe sourceMemory --workspace project
armillary --lang zh-Hans session open
armillary memory sources --archive projectOriginals --workspace project
armillary memory search --archive projectOriginals --workspace project --query "原始问题" --planFile integration/examples/sourceMemory/queryPlan.json
```

网页的「原文记忆」页可检查来源、原文、查询、索引任务和撤回授权；「配置」页可发布新的档案／配方版本。页面显示来源水位和索引水位；两者不同表示查询可能尚未覆盖最新记录。查询回执的候选与排序固定，旧页读取时仍重新核验原文权限与删除状态。

档案上限为每原文 256 KiB、总原文 128 MiB、10000 版本。收录策略只选择此配方 Session 新提交的可见用户消息和已确认工具结果，每条最多 64 KiB；assistantText=false，模型摘要和 MemoryWrite 不参与原文权威性。历史回填需要独立显式请求。原文过大或配额耗尽会产生可观察失败，需要处理或取消任务。

检索各取最多 50 条词法／向量候选，以等权 RRF 合并，最多重排 40 条，再选 8 条；证据最多 8192 字节。当前配置要求向量和重排可用，故障会停止该次原文检索。可发布新配方把 vectorFailure 改为 lexical、rerankFailure 改为 fused；界面会显示缺失阶段，不能把回退结果解释成完整混合检索。

上下文最多 32768 字节，保留初始用户消息、最近 4 个完整轮次和必要工具组；窗口只改变模型请求投影，日志与原文继续保存。需要模型摘要时另选已有压缩配方。模型和能力参数由各自版本化 binding／instance 定义。

## 原文更正、删除和恢复

手动导入使用 `memory import --source ID --expected N --key OP --file FILE`；新来源 N=0，更正时先从 sources 读取当前 revision。删除使用 `memory delete --source ID --expected N --key OP`。每个修改命令都要保持操作键；请求超时后使用原键和原参数重试。删除会撤回引用，旧索引和旧查询页不能复活该来源。

索引可用 `memory inspect` 检查，失败后以新的 operationId 执行 rebuild。`memory cleanup` 清理已经退役且无运行依赖的 generation。服务自带 backup 保存 SQLite 原文与回执；restore 后从原文重建派生索引，完成查询页仍可按原始字节范围读证据。

临时贡献和跨 Host 转存需要双端显式授权，CLI `memory relay --help` 给出所需参数。租约、目标 Session／提交键、源／目标空间、公钥及完整来源集合都参与签名。此示例未启用贡献策略；需要时在新 recipe revision 配置 contributions，并创建相应接收授权。
