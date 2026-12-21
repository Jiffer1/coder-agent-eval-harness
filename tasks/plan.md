# Implementation Plan: trackday — tasks 模块

Source spec: `spec/SPEC-tasks.md`（已批准）

状态：提议中，等待审阅。写于 2026-12-21。

## 概述

这次交付 `trackday` 的第一个模块 `tasks`：搭出项目骨架，让「列出一组题、看一道题、校验题目目录」在本机走通，并且内置的 quick 档能从 Harbor 的题库按固定 commit 取到真实的 HumanEvalFix 题目。

按纵向切片分四个阶段：先骨架与模型；再用本地合成题目把解析、校验、档位、命令行走通（全程不联网）；然后接 registry 和 git 下载；最后用真题联调并补文档。每个阶段结束都有一个检查点。

## 计划阶段验证过的事实

下面的每条都是今天在本机实测的，架构决策都建立在它们之上。

| 事实 | 怎么验证的 |
|---|---|
| 按 commit 只取部分目录可行：`git fetch --depth 1 --filter=blob:none` 加非锥形稀疏检出。取两道题约 12 秒，`.git` 占 13 MB | 在临时目录对 `harbor-datasets` 的固定 commit 实际执行 |
| 单文件稀疏模式可用，用于带筛选的选题。模式要带前导斜杠才是精确匹配 | 只取三个 `task.toml`，结果只有这三个文件 |
| 扩大范围要每次用 `sparse-checkout set` 传入并集，因为 `add` 不接受 `--no-cone` | `add` 报用法错误；`set` 传并集后三个目录各 7 个文件 |
| 本机系统级 git 配置（`D:/Git/etc/gitconfig`）是 `core.autocrlf=true`，不带参数检出会得到 CRLF | 不带参数检出得到 34 行带 CR 的文件 |
| 带 `-c core.autocrlf=false -c core.eol=lf` 后，磁盘文件与仓库里的 blob 逐字节一致 | `git hash-object --no-filters` 的结果等于 blob id；Python 数字节为 0 个 CR |
| Harbor 仓库 HEAD 是 `36742e1723f8266add9a302756ebaa9bfff97a02`，它的 `registry.json` 可按 commit 从 raw 地址下载，13.6 MB，80 个数据集、51,625 题 | `git ls-remote` 取提交号后下载并解析 |
| `humanevalfix@1.0` 是 164 题，全部指向 `laude-institute/harbor-datasets` 的 `ab02ff13250fae8d91b93a6e4c11ce0bdcb78215`，路径 `datasets/humanevalfix/<题名>` | 解析新下载的 registry |
| registry 有数据瑕疵：`quixbugs@1.0` 的 80 题 `git_commit_id` 写的是 `HEAD` | 同上 |
| 真实题目目录是 7 个文件：`task.toml`、`instruction.md`、`environment/Dockerfile`、`environment/workspace/<文件>`、`solution/solve.sh`、`tests/test.sh`、`tests/test_outputs.py` | 稀疏检出后列出文件 |
| Git Bash 会把以 `/` 开头的参数转换成 Windows 路径，`/datasets/...` 变成了 `D:/Git/datasets/...` | 模式文件里存的是转换后的路径，导致一个文件都没物化 |

最后一行是测量环境造成的，Python 用 `subprocess` 调 git 不会有这个转换。它决定了实现里的一条：模式一律经 stdin 传给 git。

## 架构决策

1. **包结构用 src 布局**，`src/trackday/` 下每个模块一个子包。顶层 `cli.py` 只做组装：每个模块提供 `register(subparsers)`，把自己的子命令挂上去。这样 `cli` 模块不必等别的模块都写完，每个模块做完就能用。
2. **模型用标准库的 dataclass**，不用 pydantic。需要的字段很少，这样保持零运行时依赖。
3. **`task.toml` 是窄读取**：`tomllib` 解析成字典后只取我们关心的键，其余忽略；旧字段按 Harbor 的规则换算（`2G` 记 2048 MB）。不复制 Harbor 的整张表，Harbor 以后加字段也不会影响我们。
4. **来源抽象成两个类**：`LocalSource(path)` 和 `RegistrySource(dataset, version)`。registry 来源解析后，每道题的 `Task.source` 带一个 `GitSource(git_url, commit, path)`，之后的运行清单靠它记录出处。
5. **下载按「仓库加 commit」分目录缓存**，每个目录是一个稀疏检出的仓库。
   - 布局：`<cache>/registry/<commit>.json` 和 `<cache>/git/<host>/<owner>/<repo>/<commit>/`。
   - 步骤：`git init`；commit 不在本地时 `fetch --depth 1 --filter=blob:none origin <commit>`；`sparse-checkout set --no-cone --stdin` 传入「已有模式加新模式」的并集；HEAD 不等于该 commit 时 `checkout <commit>`。
   - 约束：所有 git 调用都带 `-c core.autocrlf=false -c core.eol=lf`；模式经 stdin 传入；每次调用有超时；网络类失败重试 3 次并退避。
   - 理由：一个目录对应一个不可变的 commit，复用和离线都简单，不用在一个工作区里来回切换 commit。
6. **无筛选时选题不依赖下载**。registry 条目里已经有全部题名，所以直接排序、用 `random.Random(seed).sample` 抽取、再排序，然后只下载选中的题。带 `[select.filter]` 时分两步：先只取所有题的 `task.toml`，按 metadata 筛选，再取选中题的完整目录。
7. **registry 固定到一个提交**：`36742e17…`，写成 `registry.py` 里的常量，可用环境变量 `TRACKDAY_REGISTRY_URL` 覆盖（测试用 `file://` 地址）。`git_commit_id` 必须是 40 位十六进制，否则报 `SourceError` 并指出是哪个数据集。
8. **缓存目录的解析顺序**：参数 `cache_dir`，其次环境变量 `TRACKDAY_CACHE_DIR`，最后系统默认位置。
9. **本地来源的目录约定**：传入的路径本身是任务目录时只有它一道题，数据集名记为 `local`；否则取它的直接子目录里含 `task.toml` 的，数据集名是传入目录的名字。不递归，避免把多个数据集混在一起。
10. **命令行用 argparse**。`main()` 返回退出码；处理器函数不直接 `sys.exit`，便于测试。`--json` 走 `Task.to_dict()`。
11. **测试策略**：题目夹具全是合成题目；下载逻辑对临时 `git init` 出来的本地仓库测；真题联调标 `network` 默认不跑；行尾测试在 Python 里按字节断言，并用 `GIT_CONFIG_COUNT` 注入 `core.autocrlf=true` 来模拟 hostile 的本机配置。

## 任务清单

每个任务控制在 1 到 5 个文件。验收条件、验证步骤和涉及文件在下一阶段（Tasks）写进 `tasks/todo.md`。

### 阶段 1：骨架与模型

- [ ] Task 1：项目骨架。`pyproject.toml`（hatchling、dev 依赖、ruff 与 pytest 配置）、包入口、`trackday --version`，装进 `.venv`
- [ ] Task 2：模型与异常。`tasks/model.py` 和 `__init__.py` 的导出

### 检查点 1：骨架

- [ ] `python -m pytest -q` 与 ruff 全绿
- [ ] 在 `.venv` 里 `trackday --version` 能运行

### 阶段 2：本地题目走通（不联网）

- [ ] Task 3：Harbor 任务目录解析。`harbor_task.py`，加上合成题目夹具
- [ ] Task 4：不支持情况的标记与校验。`validate.py`
- [ ] Task 5：档位加载与选题。`tier.py` 和内置的 `quick.toml`
- [ ] Task 6：本地来源的 `resolve_tasks`。`source.py` 的本地部分
- [ ] Task 7：`tasks` 子命令。`tasks/cli.py`，接入顶层入口

### 检查点 2：本地走通

- [ ] 断网状态下测试全绿
- [ ] `trackday tasks list --tier-file <指向合成题目的档位>` 能列出题目
- [ ] `trackday tasks validate <目录>` 对合法与不合法的题目给出正确的退出码

### 阶段 3：registry 与下载

- [ ] Task 8：registry 的下载、缓存与查找。`registry.py`
- [ ] Task 9：git 下载与缓存，含行尾保护。`source.py` 的 git 部分
- [ ] Task 10：registry 档位的 `resolve_tasks`（单步与两步），`--tier quick` 可用

### 检查点 3：真题可取

- [ ] `trackday tasks list --tier quick` 联网首次运行成功，输出 30 题
- [ ] 第二次运行不触发任何 git fetch（用记录 git 调用的测试证明，而不是靠断网）
- [ ] 缓存里的 `test.sh` 和 `solve.sh` 按字节是 LF

### 阶段 4：收尾

- [ ] Task 11：真题联调测试（`-m network`），并逐条核对 spec 的 11 条成功标准
- [ ] Task 12：README 补上安装步骤和 `tasks` 子命令的用法

### 检查点 4：完成

- [ ] spec 的 11 条成功标准逐条有验证记录
- [ ] 审阅后准备进入下一个模块 `environment`

## 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| GitHub 连接不稳定，raw 下载偶发连接重置 | 高 | 重试 3 次并退避；失败信息说明可以重试；缓存之后不再联网 |
| registry 首次要下载 13.6 MB | 中 | 只下一次并缓存；按数据集拆索引列为延后项 |
| 稀疏仓库会在事后惰性取 blob，触发联网 | 中 | 物化之后只执行三条固定的 git 命令（`cat-file`、`rev-parse`、`sparse-checkout list`），不再读 blob |
| 题目脚本的行尾被改写成 CRLF | 高 | 每次 git 调用带 `autocrlf=false` 与 `eol=lf`；有按字节断言的测试 |
| Windows 路径长度超限 | 中 | `tasks` 自身只读任务目录顶层的少数文件；深层文件的复制是 `environment` 的事，届时处理 |
| 多个进程同时写同一个缓存目录 | 低 | MVP 在运行前一次性解析题目，不并发写；在文档里注明；加锁列为延后项 |
| 题目目录里有指向目录外的符号链接 | 中 | 只按固定的相对路径读已知文件；读之前校验解析后的路径仍在任务目录内 |
| Git Bash 的路径转换弄坏以 `/` 开头的参数 | 中 | 模式经 stdin 传入；测试从 Python 调 git，不经过 shell |
| registry 的数据瑕疵（commit 写成 `HEAD`） | 中 | 强制校验 40 位哈希，不合规时报错并指出数据集名 |

## 并行机会

- 阶段 2 里 Task 3、4 与 Task 5 互不依赖，可以并行。
- 阶段 3 里 Task 8 与 Task 9 互不依赖，可以并行。
- 其余任务有依赖，按顺序做。

## 完成标准

每个任务都要同时满足自己的验收条件和下面这份固定标准，缺一样不算完成。

**每个任务**

- 新行为有测试，且测试在没有这个改动时失败、有它时通过。
- 行为在运行时验证过，不只是测试通过；错误路径也有覆盖。
- 既有测试不回归；ruff 的检查与格式检查都通过。
- 没有留下调试输出、被注释掉的代码或与任务无关的改动。

**每个阶段结束**

- 新增的公共接口和用户可见的行为有文档。
- 对不可信输入（题目目录、registry、档位文件）的处理复查过：不执行其中任何内容。

## 待定问题

1. **是否授权在每个任务验证通过后提交一次？** 只提交、不推送。spec 把「提交或推送」列为先问再做，所以这里需要你明确答复。不授权的话我就只改文件，全部做完后由你决定怎么提交。
2. 没有其他阻塞项。registry 的提交号已经定为 `36742e17…`，这是 spec 里留给计划阶段的最后一个待定项。
