# DeepSeek 编程分支

在承载 Session 的 Host 配置工作区、文件工具、Exec 程序和主机观测工具。本机嵌入模式和 Armillarium 使用同一份配方族定义。以下命令适用于支持 `namedRecipeBranches` 的 Host 和 CLI。

在集成仓根目录运行。先将 `candidate` 设为待编辑 JSON 文件的完整路径。以下示例从旧修订 1 读取纯聊天配置，从 3 提取工具与审批差异，将原来使用 2 的会话也归到 Coding。脚本要求显式分配输入中的每个旧修订。

```sh
arml --json config list recipes --history |
  python3 integration/examples/codingAgent/family.py DeepSeek 1 --branch Coding=3 --assign 2=Coding > "$candidate"
arml recipe save --file "$candidate"
arml session create --workspace Project --recipe DeepSeek@Coding
```

在支持显式根名的 Host 上，新建纯聊天会话可用 `--recipe DeepSeek@root`，也可用简写 `--recipe DeepSeek`。小写 `root` 为根成员保留。更改分支工具时，编辑同一文件的 `branches.Coding.permissions` 并再次保存。添加自定义分支时，在 `branches` 下增加一个以分支名为键的对象；空对象继承整个根配方。删除覆盖字段即可恢复继承。审批和已经受理的 Run 使用各自当时的快照。

`InspectFile` 返回文件内容和版本，`Write` 与 `Edit` 生成可审批的差异。模型可用 `Glob` 和 `Grep` 找代码，用 `Exec` 请求运行已登记的程序；主机观测由 `GetServerStatus` 提供。
