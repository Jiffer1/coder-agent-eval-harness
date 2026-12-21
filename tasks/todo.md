# 任务清单：trackday — tasks 模块

Source spec: `spec/SPEC-tasks.md`
Source plan: `tasks/plan.md`

状态：已批准（2026-12-21），实现中。

## 进度与实现记录

更新于 2026-12-21。

**进度**：Task 1 到 12 完成；检查点 1 到 4 通过（用户审阅检查点 4 后同意进入下一个模块）。测试 111 个通过、1 个跳过（符号链接那条，本机没有创建符号链接的权限），另有 7 个联网测试默认不跑、显式指定时全部通过；ruff 检查与格式检查通过。`tasks` 模块的全部改动都已提交到分支 `tasks-module`（提交 `e5c3434` 包含 Task 1 到 7，其后的一个提交包含 Task 8 到 12）；`main` 没有动，没有推送。

**实现中发现、与下文写法不同的地方**：

- Task 2：registry 查找结果的数据类将命名为 `DatasetEntry`（Task 8 用），因为 `RegistryDataset` 已经被「档位来源」占用。
- Task 3：`storage = "5G"` 换算为 5120 MB（1G 记 1024M）。只有 `.bat` 脚本的题目按 spec 属于「格式合法但本机不支持」，所以必需判定脚本的规则是「`test.sh` 与 `test.bat` 至少有其一」，两者都没有才报缺少 `tests/test.sh`。`metadata` 是自由字典，里面的键原样保留。
- Task 6：正常路径用的夹具是新建的 `tests/fixtures/dataset-b`（5 道合法题目），因为 `dataset-a` 是专门放不合法题目的。从这 5 道题里按种子 0 抽 2 道，得到 `epsilon` 和 `gamma`（排序后 gamma 在最后）。
- Task 7：为了支持 `--all`，`resolve_tasks` 多了一个可选参数 `select`；新增内部函数 `find_task`，实现 `show` 的「按数据集取题」。命令行入口把标准输出设成遇到无法编码的字符就转义，`--json` 输出纯 ASCII，避免在中文 Windows 的管道或文件里因编码崩溃。
- 配置：ruff 0.17 会格式化 Markdown 里的 Python 代码块，所以把 `spec/` 和 `tasks/` 两个文档目录排除在外（写成相对根目录的形式，否则会连带排除源码里的 `src/trackday/tasks/`）。
- 新增夹具：`tests/fixtures/dataset-b`（合法）、`dataset-c`（含一道多步题目）、`single/no-timeouts`；`dataset-a` 里补了 5 个不支持的变体和 `empty-dir`。
- Task 8：registry 查找结果的数据类命名为 `DatasetEntry`；`cache_root` 挪到新模块 `cache.py`，否则 registry、git 下载和 `source.py` 之间会循环导入。只认 `file://` 地址和带主机的网址。
- Task 9：git 下载放在新模块 `git_checkout.py`，没有塞进 `source.py`，让这块风险最高的代码保持独立。`materialize` 区分「目录」和「单文件」两种模式。
- Task 10：新增内部函数 `read_metadata`（只读 `task.toml` 的 metadata，供先筛选后下载）；registry 里的题名与实际目录名不一致时报错，不悄悄放过。
- 真实数据：首次联网运行 `trackday tasks list --tier quick` 用时 16 秒，缓存占 26.6 MB（registry 13.7 MB，git 检出 12.9 MB）。
- Task 12：逐条执行 README 的命令时发现一个真实的 bug。`trackday tasks list --tier quick --json | head` 会崩：下游提前关掉管道，程序退出时刷新标准输出失败，以 120 退出。修复方式是新模块 `output.py`：子命令的标准输出一律经 `write_output` 写出，顶层的 `main` 在 `finally` 里再刷一次（覆盖 argparse 自己写的 `--help` 和 `--version`）。只把「写标准输出」这一个动作里的管道错误当成下游关闭，其余读写错误照常抛出。被下游截断时退出码是 0。Windows 上这种情况报的是 `EINVAL` 而不是 `EPIPE`，只捕获 `BrokenPipeError` 修不好。

## 约定

**命令**（在仓库根目录执行，`python` 指 `.venv/Scripts/python`）

```
python -m pytest -q                     # 不联网的测试
python -m pytest -q -m network          # 只跑真题联调
python -m ruff check . && python -m ruff format --check .
```

**完成的含义**：一个任务要同时满足它自己的验收条件和 `tasks/plan.md` 里的「完成标准」。行为在运行时验证过才算完成，只有测试通过不算。

**提交**：不提交，只改文件。用户明确授权后才提交。

**测试约定**

- 题目夹具全是自己写的合成题目，放在 `tests/fixtures/`，不含任何真实题目的内容。
- 需要 git 的测试在 `tmp_path` 里 `git init` 出一个源仓库，用 `Path.as_uri()` 得到的 `file://` 地址当远程。运行 git 时用 `GIT_CONFIG_GLOBAL=/dev/null` 和 `GIT_CONFIG_SYSTEM=/dev/null` 隔离开发机的配置，作者信息用环境变量指定。这套做法今天已用 Python 实测通过。
- 行尾一律在 Python 里按字节断言（`data.count(b"\r") == 0`），不用 shell 工具判断。
- 真实联网的测试标 `network`，默认不跑。

## 与 spec 的出入

实现时按下面这几条做。它们都是为了让 spec 自己的成功标准能够成立，属于澄清而不是改需求，需要你确认：

1. **`Task` 多三个字段**：`cpus`、`memory_mb`、`storage_mb`。成功标准第 3 条要求 `memory = '2G'` 解析为 2048 MB，但 spec 的数据对象里没有存放它的地方。Docker 档以后也要用到这些值。
2. **`show <id> --tier <档位>` 的语义是「按数据集取指定题目」**，不要求这道题在档位的选题里。成功标准第 7 条用的 `humanevalfix/python-0` 不在 quick 档选中的 30 题里，按「只在选题里找」实现的话第 7 条无法成立。
3. **来源对象带数据集名**：`LocalSource(path, dataset)` 和 `GitSource(git_url, commit, path, dataset)` 各比 spec 的示意多一个字段，用来生成 `Task.id`。
4. **三个异常有共同基类 `TrackdayError`**，命令行顶层统一捕获它并转成退出码 1。
5. **`parse_task` 收到 `profile` 时**，如果档位要求的 `workspace_from` 目录在这道题里不存在，就在 `unsupported` 里加一句原因。

## 基准值

以下数值由今天的实测或独立计算得出，写进测试当基准：

- quick 档（`humanevalfix@1.0` 共 164 题，`count = 30`，`seed = 0`）选中的题名：

  ```
  python-107 python-114 python-12  python-120 python-13  python-131 python-145 python-148
  python-156 python-158 python-163 python-20  python-22  python-23  python-27  python-32
  python-33  python-4   python-44  python-48  python-51  python-6   python-61  python-63
  python-68  python-69  python-74  python-8   python-86  python-87
  ```

- 从 `python-0` 到 `python-99` 这 100 个名字里抽 10 个：种子 0 得到 `python-13, 39, 43, 53, 55, 57, 64, 65, 68, 97`；种子 1 得到 `python-16, 22, 24, 38, 60, 63, 66, 74, 84, 97`。
- 从 `a b c d e` 里抽 2 个，种子 0 得到 `d e`。

## 阶段 1：骨架与模型

### Task 1: 项目骨架

**Description:** 建立 `pyproject.toml` 和包入口，让 `pip install -e ".[dev]"`、pytest、ruff 和 `trackday --version` 都能用。这一步只搭骨架，不写任何业务逻辑。

**要点**

- `pyproject.toml`：构建后端 hatchling；包名 `trackday`，版本 `0.1.0`；`requires-python = ">=3.12"`；`[project.scripts]` 的入口是 `trackday.cli:main`；dev 依赖是 pytest 和 ruff；wheel 只打包 `src/trackday`。
- pytest 配置：`testpaths = ["tests"]`，注册 `network` 标记，`addopts = "-m 'not network'"`（命令行上的 `-m` 会覆盖它）。
- ruff 配置：行宽 100，`target-version = "py312"`，启用 `E`、`F`、`I`、`W`、`UP`、`B`。
- `cli.py`：`build_parser()` 和 `main(argv=None) -> int`。`--version` 打印 `trackday <版本号>`，版本号取自已安装的包元数据，取不到时显示 `0.0.0`。
- `__main__.py`：`sys.exit(main())`。

**Acceptance criteria:**
- [ ] `python -m pip install -e ".[dev]"` 成功，随后 `python -m pytest` 和 `python -m ruff` 都能运行
- [ ] `python -m trackday --version` 退出码为 0，输出以 `trackday ` 开头并含版本号
- [ ] `.venv/Scripts/trackday --version` 的输出与上一条相同（入口点生效）
- [ ] 不带参数运行 `python -m trackday` 时打印用法，退出码为 2

**Verification:**
- [ ] 依次执行上面四条命令，核对输出与退出码
- [ ] Tests pass: `python -m pytest -q`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** 无

**Files likely touched:**
- `pyproject.toml`
- `src/trackday/__init__.py`
- `src/trackday/__main__.py`
- `src/trackday/cli.py`
- `tests/test_cli.py`

**Estimated scope:** S

### Task 2: 模型与异常

**Description:** 定义 `tasks` 模块对外的全部数据对象和异常。只有类型定义，没有行为。

**要点**

- `model.py` 里按 spec 定义：`Task`（加上「与 spec 的出入」第 1 条的三个字段）、`LocalProfile`、`Selection`（`count`、`seed`、`filters`）、`Tier`（`name`、`description`、`source`、`select`、`local`）、来源对象 `LocalSource` 和 `GitSource`、档位来源 `LocalDataset` 和 `RegistryDataset`、`Problem`（`severity` 取 `error` 或 `warning`，另有 `message` 和 `path`）。
- 异常：`TrackdayError` 是基类，带可选的 `path` 和 `field`；`TaskFormatError`、`TierError`、`SourceError` 继承它。异常的文本要包含路径和字段名。
- `Task.to_dict()` 返回能用 `json.dumps` 序列化的字典，路径转成字符串。
- `tasks/__init__.py` 用 `__all__` 明确导出 spec「公共接口」一节的名字和上面的模型名。

**Acceptance criteria:**
- [ ] 构造一个 `Task`，`json.dumps(task.to_dict())` 成功，结果含 `id`、`path`、`agent_timeout_sec`、`verifier_timeout_sec`、`unsupported`、`cpus`、`memory_mb`、`storage_mb`
- [ ] `TaskFormatError("缺少必需文件", path=p, field="tests/test.sh")` 的文本同时包含该路径和 `tests/test.sh`
- [ ] 所有数据类不可修改：对实例赋值抛出 `FrozenInstanceError`
- [ ] `from trackday.tasks import parse_task, load_tier, resolve_tasks, validate_task_dir, find_task_dirs` 这一行能执行（此时函数还不存在，先不导入函数，只导入模型；函数在各自的任务里加入导出）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks/test_model.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 1

**Files likely touched:**
- `src/trackday/tasks/model.py`
- `src/trackday/tasks/__init__.py`
- `tests/tasks/test_model.py`

**Estimated scope:** S

### 检查点 1：骨架

- [ ] `python -m pytest -q` 与 ruff 全绿
- [ ] 在 `.venv` 里 `trackday --version` 能运行

## 阶段 2：本地题目走通（不联网）

### Task 3: Harbor 任务目录解析

**Description:** 实现 `parse_task`：读一个 Harbor 格式的任务目录，产出 `Task`。同时建立合成题目的夹具，供本阶段和之后的任务使用。

**要点**

- 用 `tomllib` 读 `task.toml`，只取关心的键，其余忽略。旧字段按 Harbor 的规则换算（`2G` 记 2048，`512M` 记 512，`1K` 记 0）。
- 必需文件：`task.toml`、非空的 `instruction.md`、`tests/test.sh`。
- 读文件前校验解析后的路径仍在任务目录内，防着指向目录外的符号链接。
- 夹具（全部自己写，内容尽量短）放在 `tests/fixtures/dataset-a/`：
  - `add-one`：合法题目。`task.toml` 用旧写法 `version = "1.0"`、`memory = "2G"`、`storage = "5G"`、`cpus = 1`，带 `metadata`（`difficulty`、`category`、`tags`）和一个我们没见过的字段；有 `environment/Dockerfile`、`environment/workspace/main.py`、`solution/solve.sh`、`tests/test.sh`。
  - `schema-new`：用 `schema_version`，没有 `solution/` 目录。
  - `missing-test`：没有 `tests/test.sh`。
  - `bad-toml`：`task.toml` 有语法错误。
  - `empty-instruction`：`instruction.md` 是空文件。
  - `noworkspace`：没有 `environment/workspace/`（配合档位用）。

**Acceptance criteria:**
- [ ] 解析 `add-one` 得到：`instruction` 等于文件内容，两个超时都是 600.0，`memory_mb == 2048`，`storage_mb == 4096`，`cpus == 1`，`solution_script` 以 `solution/solve.sh` 结尾，`unsupported` 为空
- [ ] 解析 `schema-new` 成功，`solution_script` 为 `None`
- [ ] `metadata` 里的 `difficulty`、`category`、`tags` 与文件一致
- [ ] `missing-test`、`bad-toml`、`empty-instruction` 各自抛 `TaskFormatError`，文本里包含出错的文件路径；`bad-toml` 的文本还包含行号
- [ ] 传入 `profile` 解析 `noworkspace` 时，`unsupported` 里有一句说明工作目录不存在
- [ ] `instruction.md` 是指向目录外的符号链接时抛 `TaskFormatError`（本机没有创建符号链接的权限时跳过这条测试）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks/test_harbor_task.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 2

**Files likely touched:**
- `src/trackday/tasks/harbor_task.py`
- `src/trackday/tasks/__init__.py`
- `tests/tasks/test_harbor_task.py`
- `tests/fixtures/dataset-a/`（新目录，内含上面六个题目）

**Estimated scope:** M

### Task 4: 不支持情况的标记与校验

**Description:** 让解析器识别四种本机模式跑不了的题目并标出原因；实现目录校验和任务目录发现。

**要点**

- `unsupported` 的四种情况，各配一句中文原因：声明了 `[[steps]]`；`[verifier].environment_mode` 为 `separate` 或设置了 `[verifier].environment`；`environment.os` 为 `windows`；只有 `.bat` 脚本。解析照常完成，只是标记。
- 新增四个夹具题目：`multi-step`、`separate-verifier`、`windows-os`、`bat-only`。
- `find_task_dirs(path)`：路径本身含 `task.toml` 时返回它自己；否则返回直接子目录里含 `task.toml` 的，按名字排序；不递归。
- `validate_task_dir(task_dir, *, profile=None) -> list[Problem]`：结构问题和不支持情况都是 `error`；缺 `solution/solve.sh` 是 `warning`；带 `profile` 时，`workspace_from` 指向的目录不存在是 `error`，`runtime` 不是 `python` 也是 `error`。

**Acceptance criteria:**
- [ ] 四个新夹具各自解析成功，且 `unsupported` 恰好一项，原因各不相同
- [ ] `validate_task_dir(add-one)` 返回空列表
- [ ] `validate_task_dir(missing-test)` 返回的每一项都是 `error`，并指出 `tests/test.sh`
- [ ] `validate_task_dir(schema-new)` 恰好有一项 `warning`，指出缺少标准答案
- [ ] `validate_task_dir(multi-step, profile=p)` 至少有一项 `error`
- [ ] `find_task_dirs` 对单题目录、数据集目录、空目录、不含 `task.toml` 的目录，分别返回单元素列表、按名字排序的列表、空列表、空列表

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks/`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 3

**Files likely touched:**
- `src/trackday/tasks/validate.py`
- `src/trackday/tasks/harbor_task.py`
- `src/trackday/tasks/__init__.py`
- `tests/tasks/test_validate.py`
- `tests/fixtures/dataset-a/`（新增四个题目）

**Estimated scope:** M

### Task 5: 档位加载与选题

**Description:** 实现档位文件的加载、校验，以及确定性的选题算法；加入内置的 quick 档。

**要点**

- `load_tier(spec)`：参数是内置档位名（从包内读取）或 TOML 文件路径。内置档位用 `importlib.resources` 读，保证以 wheel 安装后也能读到。
- 校验，不合规抛 `TierError` 并带路径和字段名：`count >= 1`；`seed` 是整数；`source` 里 `registry` 和 `local` 恰好一个；`registry` 的形式是 `名字@版本`；`local` 一节的字段齐全，且 `runtime` 是 `python`。
- 选题：把题名排序，用 `random.Random(seed).sample` 抽 `count` 个，再排序返回。`count` 大于题名总数时抛 `TierError` 并说明总数。
- 筛选：`filters` 是「metadata 的键到允许值列表」的映射。一道题通过的条件是每个键都匹配：值是列表时（如 `tags`）有交集即可，否则相等。
- `quick.toml` 的内容与 spec 一致。

**Acceptance criteria:**
- [ ] `load_tier("quick")` 得到：来源是 `humanevalfix@1.0`，`count == 30`，`seed == 0`，`local` 的各项与 spec 里的 TOML 一致
- [ ] 从 `python-0` 到 `python-99` 抽 10 个，种子 0 和种子 1 的结果分别等于「基准值」里的两个列表
- [ ] 从 `a b c d e` 抽 2 个、种子 0，结果是 `['d', 'e']`
- [ ] 传入未打乱顺序的题名列表，结果与传入排好序的列表相同
- [ ] `count` 大于总数时抛 `TierError`，文本里包含总数
- [ ] 自定义档位文件用 `local` 来源能加载；`registry` 和 `local` 同时出现、`count = 0`、`runtime = "node"`、`registry = "no-at-sign"` 四种写法各抛 `TierError`，文本包含文件路径
- [ ] `load_tier("no-such-tier")` 抛 `TierError`，文本里列出可用的内置档位名
- [ ] 筛选：`difficulty = ["easy"]` 只留下 `difficulty` 为 `easy` 的题；`tags = ["x"]` 对 `tags = ["x", "y"]` 的题也算匹配；两个键同时给出时都要满足

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks/test_tier.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 2

**Files likely touched:**
- `src/trackday/tasks/tier.py`
- `src/trackday/tasks/tiers/quick.toml`
- `src/trackday/tasks/__init__.py`
- `tests/tasks/test_tier.py`

**Estimated scope:** M

### Task 6: 本地来源的 resolve_tasks

**Description:** 对使用本地目录的档位，走完「发现题目、解析、筛选、选题」的全过程。这一步做完，`resolve_tasks` 对本地档位可用。

**要点**

- `resolve_tasks(tier, *, cache_dir=None) -> list[Task]`：按 `tier.source` 的类型分派。本任务只实现本地来源，registry 来源抛 `SourceError`（「暂未实现」），Task 10 补上。
- 本地来源：`find_task_dirs` → 逐个 `parse_task`（带上档位的 `profile`）→ 筛选 → 选题 → 按 `id` 排序。某道题解析失败时抛 `SourceError`，带上那道题的路径。
- 数据集名：传入路径本身是题目时为 `local`，否则是传入目录的名字。
- `cache_root(cache_dir=None) -> Path`：参数优先，其次 `TRACKDAY_CACHE_DIR`，最后系统默认位置（Windows 用 `%LOCALAPPDATA%\trackday`，其他系统用 `$XDG_CACHE_HOME/trackday`，再没有就 `~/.cache/trackday`）。只算路径，不创建目录。

**Acceptance criteria:**
- [ ] 用一个指向 `tests/fixtures/dataset-a`、`count = 2`、`seed = 0` 的临时档位文件调用，得到 2 道 `unsupported` 为空的题，`id` 升序，形如 `dataset-a/<名字>`
- [ ] 每道题的 `source` 是 `LocalSource`，`dataset == "dataset-a"`
- [ ] 档位指向单个题目目录时得到 1 道题，`id` 是 `local/<名字>`
- [ ] 档位指向不含题目的目录时抛 `SourceError`
- [ ] 目录里有一道题的 `task.toml` 损坏时抛 `SourceError`，文本包含那道题的路径
- [ ] `cache_root`：传参时返回参数；不传参时依次取环境变量、系统默认位置

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks/`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 3、Task 4、Task 5

**Files likely touched:**
- `src/trackday/tasks/source.py`
- `src/trackday/tasks/__init__.py`
- `tests/tasks/test_source_local.py`

**Estimated scope:** M

### Task 7: tasks 子命令

**Description:** 实现 `trackday tasks` 下的四个子命令并接入顶层入口。做完后用户可以对本地题目使用全部 `tasks` 功能。

**要点**

- `tasks/cli.py` 提供 `register(subparsers)`，由 `cli.py` 在组装时调用。每个处理函数返回退出码，不直接 `sys.exit`。
- `trackday tasks tiers`：每行一个内置档位，`名字  描述`。
- `trackday tasks list`：每行一道题的 `id`；`unsupported` 非空时在后面加 `[本机不支持] 原因1；原因2`。`--json` 输出 `Task.to_dict()` 的列表。
- `trackday tasks show <id>`：按「与 spec 的出入」第 2 条的语义，在档位的数据集里找这道题，打印 `id`、路径、两个超时、测试目录、标准答案、本机运行信息、不支持的原因，最后是题目说明全文。
- `trackday tasks validate <path>`：每行一个问题，`error <路径>: <信息>` 或 `warning <路径>: <信息>`；没有问题时打印 `<路径>: ok`。
- 错误处理：顶层捕获 `TrackdayError`，往标准错误打印 `错误: <信息>`，退出码 1。命令行用法错误沿用 argparse 的退出码 2。

**Acceptance criteria:**
- [ ] `main(["tasks", "tiers"])` 返回 0，输出里有 `quick`
- [ ] `main(["tasks", "list", "--tier-file", <指向夹具的档位>])` 返回 0，输出的行数等于题目数
- [ ] 同一条命令加 `--json`，输出能被 `json.loads` 解析，每个元素都有成功标准第 9 条要求的五个字段
- [ ] `main(["tasks", "show", "dataset-a/add-one", "--tier-file", <档位>])` 返回 0，输出包含题目说明的原文和两个超时
- [ ] `main(["tasks", "validate", <add-one 的路径>])` 返回 0，输出含 `ok`
- [ ] `main(["tasks", "validate", <missing-test 的路径>])` 返回 1，输出含 `tests/test.sh`
- [ ] `main(["tasks", "validate", <multi-step 的路径>, "--tier-file", <档位>])` 返回 1
- [ ] `main(["tasks", "list", "--tier", "no-such-tier"])` 返回 1，标准错误以 `错误:` 开头
- [ ] `main(["tasks", "list", "--tier", "a", "--tier-file", "b"])` 返回 2
- [ ] 子进程运行 `python -m trackday tasks tiers` 返回 0（验证入口点）

**Verification:**
- [ ] Tests pass: `python -m pytest -q`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`
- [ ] Manual check: 手动执行上面几条命令看输出是否易读

**Dependencies:** Task 6

**Files likely touched:**
- `src/trackday/tasks/cli.py`
- `src/trackday/cli.py`
- `tests/tasks/test_cli.py`

**Estimated scope:** M

### 检查点 2：本地走通

- [ ] 断网状态下 `python -m pytest -q` 全绿
- [ ] `trackday tasks list --tier-file <指向合成题目的档位>` 能列出题目
- [ ] `trackday tasks validate <目录>` 对合法与不合法的题目给出正确的退出码
- [ ] 与用户一起看一眼四个子命令的输出

## 阶段 3：registry 与下载

### Task 8: registry 的下载、缓存与查找

**Description:** 从 Harbor 仓库按固定提交取 `registry.json`，缓存到本地，并能按「名字@版本」查出一个数据集的全部题目及其 git 出处。

**要点**

- 常量 `REGISTRY_COMMIT = "36742e1723f8266add9a302756ebaa9bfff97a02"`；地址是 `https://raw.githubusercontent.com/harbor-framework/harbor/<提交>/registry.json`。环境变量 `TRACKDAY_REGISTRY_URL` 可以整体覆盖地址，测试用它指向 `file://`。
- `load_registry(cache_dir=None) -> list[dict]`：缓存文件是 `<缓存>/registry/<提交或地址哈希>.json`。没有缓存时用标准库 `urllib` 下载（超时 60 秒，失败重试 3 次，间隔 1、2、4 秒），先写临时文件再原子替换。内容必须是 JSON 列表，否则抛 `SourceError`。
- `find_dataset(registry, name, version) -> RegistryDataset`，其中包含名字、版本和一组 `RegistryTask(name, git_url, commit, path)`。
- 校验每道题的 `commit` 是 40 位十六进制，不是就抛 `SourceError` 并指出数据集名。
- 夹具 `tests/fixtures/registry/minimal.json`：自己写的两个数据集，其中一个的 `commit` 写成 `HEAD`。

**Acceptance criteria:**
- [ ] 设置 `TRACKDAY_REGISTRY_URL` 指向夹具、用临时缓存目录：`load_registry` 返回两个数据集，缓存文件出现在预期位置
- [ ] 第二次 `load_registry` 不发起任何下载（把下载函数替换成一调用就抛异常的版本来证明）
- [ ] `find_dataset` 返回的题目名、git 地址、commit、路径与夹具一致
- [ ] 查不存在的名字或版本时抛 `SourceError`，文本里列出该名字已有的版本
- [ ] 查 `commit` 为 `HEAD` 的数据集时抛 `SourceError`，文本包含数据集名
- [ ] 下载内容不是 JSON 列表时抛 `SourceError`
- [ ] 地址不可达时重试 3 次后抛 `SourceError`（把等待函数替换成空操作，测试不真等）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks/test_registry.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 2

**Files likely touched:**
- `src/trackday/tasks/registry.py`
- `tests/tasks/test_registry.py`
- `tests/fixtures/registry/minimal.json`

**Estimated scope:** M

### Task 9: git 下载与缓存

**Description:** 实现按固定提交只取指定题目目录的下载逻辑，带行尾保护。这是整个模块风险最高的部分，所以单独成一个任务。

**要点**

- `materialize(git_url, commit, paths, *, cache_dir) -> Path`：返回缓存仓库的根目录，题目目录在它下面的 `paths` 里。
- 缓存位置：`<缓存>/git/<主机>/<所有者>/<仓库>/<完整提交号>`。`https://github.com/owner/repo.git` 解析出三项；`file://` 地址取父目录名和目录名。
- 步骤与计划第 5 条一致：没有 `.git` 时 `git init`；`git cat-file -e <提交>^{commit}` 失败时才 `fetch --depth 1 --filter=blob:none`；`sparse-checkout set --no-cone --stdin` 传入「已有模式加新模式」的并集；`HEAD` 不等于该提交时 `checkout`。
- 模式的写法：整目录是 `/<路径>/`，单文件是 `/<路径>/task.toml`。
- 所有 git 调用带 `-c core.autocrlf=false -c core.eol=lf`。以返回码判断成败，不看标准错误里有没有内容（本地 `file://` 传输会打印「filtering not recognized by server」的警告，属于正常）。
- `fetch` 的超时 600 秒，其余 60 秒。`fetch` 失败重试 3 次。失败时抛 `SourceError`，文本包含标准错误的最后几行。
- 为了可测试，git 调用集中在一个函数 `_run_git`，`materialize` 接受一个可选的 `runner` 参数来替换它。

**Acceptance criteria:**
- [ ] 对测试里现建的源仓库取 1 个题目目录：缓存里只有这个目录下的文件，返回值是缓存根目录
- [ ] 再取第 2 个题目目录：两个目录都在，`git sparse-checkout list` 的结果是两个模式的并集
- [ ] 用单文件模式取各题的 `task.toml`：缓存里只有这些文件
- [ ] 环境里强制 `core.autocrlf=true` 时，缓存里的 `test.sh` 字节数据不含 `\r`
- [ ] 同一提交第二次调用时不执行 `fetch`（用记录调用序列的 `runner` 证明）
- [ ] 传入不存在的提交时抛 `SourceError`，文本包含 git 的报错
- [ ] 地址解析：GitHub 地址和 `file://` 地址各得到正确的缓存位置（单元测试，不联网）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks/test_source_git.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 6（复用其中的 `cache_root`）

**Files likely touched:**
- `src/trackday/tasks/source.py`
- `tests/conftest.py`（现建 git 源仓库和隔离环境的夹具）
- `tests/tasks/test_source_git.py`

**Estimated scope:** M

### Task 10: registry 档位的 resolve_tasks

**Description:** 对使用 registry 来源的档位实现 `resolve_tasks`，让 `--tier quick` 真正可用。做完后 `tasks` 模块的功能完整。

**要点**

- 流程：`load_registry` → `find_dataset` → 拿到全部题名 → 选题 → 只下载选中的题目目录 → 解析。
- 没有筛选条件时不需要先下载任何东西，题名直接来自 registry。
- 有筛选条件时分两步：先只取所有题的 `task.toml`，读出 `metadata` 完成筛选和选题；再取选中题目的完整目录。
- 题目按（git 地址、提交）分组，每组各有一个缓存仓库。
- 每道题的 `source` 是 `GitSource(git_url, commit, path, dataset=数据集名)`。

**Acceptance criteria:**
- [ ] 用合成 registry 加现建的源仓库（6 道题）、`count = 3`：得到 3 道题，`id` 形如 `ds-a/<名字>`，`source` 的四项与 registry 一致
- [ ] 无筛选时，缓存里只有那 3 道题的目录
- [ ] 带 `difficulty` 筛选时，选中的题都满足条件；缓存里其余题目只有 `task.toml`
- [ ] 第二次 `resolve_tasks` 既不 `fetch` 也不重新下载 registry
- [ ] 选题结果等于用同样题名和种子直接调用选题函数的结果

**Verification:**
- [ ] Tests pass: `python -m pytest -q`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`
- [ ] Manual check: 联网执行 `trackday tasks list --tier quick`，输出 30 行题目

**Dependencies:** Task 5、Task 6、Task 8、Task 9

**Files likely touched:**
- `src/trackday/tasks/source.py`
- `tests/tasks/test_resolve_registry.py`

**Estimated scope:** M

### 检查点 3：真题可取

- [ ] `trackday tasks list --tier quick` 联网首次运行成功，输出恰好 30 道题
- [ ] 第二次运行不触发 `fetch`（由记录 git 调用的测试证明）
- [ ] 缓存里的 `test.sh` 和 `solve.sh` 按字节是 LF

## 阶段 4：收尾

### Task 11: 真题联调与成功标准核对

**Description:** 写一个联网运行的联调测试，对真实的 quick 档做端到端验证；然后逐条核对 spec 的 11 条成功标准并留下记录。

**要点**

- `tests/tasks/test_network_quick.py`，标 `network`，用临时缓存目录，不碰用户真实的缓存。
- 联调测试断言：选中的题名等于「基准值」里的 30 个；每道题解析成功且 `unsupported` 为空；每道题的 `environment/workspace/` 存在；缓存里恰好有 30 个题目目录；所有题目的 `test.sh` 和 `solve.sh` 不含 `\r`。
- 另外验证 `show humanevalfix/python-0 --tier quick`：`python-0` 不在选题里，但能取到并打印。

**Acceptance criteria:**
- [ ] `python -m pytest -q -m network` 全部通过
- [ ] 下面「成功标准核对记录」的 11 行都填了结果和证据

**Verification:**
- [ ] Tests pass: `python -m pytest -q -m network`
- [ ] Manual check: 逐条执行 spec 的成功标准，把输出贴进核对记录

**Dependencies:** Task 10

**Files likely touched:**
- `tests/tasks/test_network_quick.py`

**Estimated scope:** S

#### 成功标准核对记录（Task 11 填写）

| # | 成功标准 | 结果 | 证据 |
|---|---|---|---|
| 1 | `validate` 的退出码与错误信息 | 通过 | 合法题目退出 0 并打印 ok；缺 `tests/test.sh` 退出 1 并指出该文件；TOML 损坏退出 1 并指出文件与「at line 2, column 7」。见 Task 7 的 15 项手动验证 |
| 2 | 多步题目被标记，带档位校验退出码为 1 | 通过 | `multi-step` 解析后 `unsupported` 恰好一项；带档位校验退出 1（手动验证第 8 项） |
| 3 | 未知字段被忽略；`2G` 记 2048；两种版本写法都接受 | 通过 | 测试 `test_valid_task_with_legacy_fields` 和 `test_schema_version_spelling_is_accepted_and_missing_solution_is_none` |
| 4 | `list --tier quick` 恰好 30 题、题名升序、结果稳定 | 通过 | 真实缓存和 pytest 的临时缓存两个位置都输出基准值里的 30 题；断网重跑，输出与第一次逐字节相同 |
| 5 | 首次运行只下载 30 个目录；第二次运行不联网 | 通过 | 缓存里恰好 30 个题目目录；把代理指向失效地址切断网络后，第二次运行退出 0、不到 1 秒；单测另证明不再 `fetch` |
| 6 | 强制 `autocrlf=true` 时脚本仍是 LF | 通过 | 开发机的系统级配置本来就是 `autocrlf=true`，真实缓存里 30 道题的脚本都没有 CR 字节；单测另用环境变量强制 `autocrlf=true` 验证 |
| 7 | `show humanevalfix/python-0 --tier quick` 的输出 | 通过 | 退出 0，打印题目说明全文、两个 600 秒的超时、`solve.sh` 的路径和本机运行信息；缓存随之变成 31 个目录 |
| 8 | `count` 超限时的报错 | 通过 | `count = 200` 的档位报「要抽 200 道题，但只有 164 道」，退出 1 |
| 9 | `--json` 可解析且含五个字段 | 通过 | 测试 `test_cli_list_json_matches_the_golden_tasks` 和 `test_list_json_is_parseable_and_has_required_keys`；输出是纯 ASCII |
| 10 | 联网联调通过 | 通过 | `python -m pytest -q -m network` 7 个测试通过，约 13 秒 |
| 11 | 不联网时 pytest 全绿，ruff 无报错 | 通过 | 111 通过、1 跳过（本机没有符号链接权限）、7 个联网测试默认被排除；ruff 的检查与格式检查通过。在一个新建的 venv 里按 README 重跑，结果相同 |

### Task 12: README

**Description:** 在 README 里写清 trackday 是什么、怎么装、`tasks` 子命令怎么用。README 现有的英文一句话保留。

**要点**

- 安装：建 venv，`pip install -e ".[dev]"`。
- 入门：`trackday tasks list --tier quick`，第一次运行需要联网和 `git`，并说明缓存放在哪里、怎么改。
- 其余子命令各一个例子；自定义档位的最小示例。
- 明确写出目前只完成了 `tasks` 模块，运行与判定还在开发中，避免读者误以为已经能跑评测。
- 正文用中文（spec 已定文档用中文）。

**Acceptance criteria:**
- [ ] README 里的每条命令都实际执行过，输出与描述一致
- [ ] 读者按 README 的步骤能从零装好并列出题目

**Verification:**
- [ ] Manual check: 在一个新建的 venv 里按 README 走一遍
- [ ] Tests pass: `python -m pytest -q`（确认没碰坏任何东西）

**Dependencies:** Task 11

**Files likely touched:**
- `README.md`

**Estimated scope:** S

### 检查点 4：完成

- [ ] spec 的 11 条成功标准都有核对记录
- [ ] 审阅后进入下一个模块 `environment`
