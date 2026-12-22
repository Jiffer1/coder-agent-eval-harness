# Spec: tasks 模块 — V1

状态：已批准（2026-12-21）。提出于 2026-12-21。
对应能力地图里的模块 `tasks`（见 `spec/capability-map.md`），是构建顺序里的第一个模块。

## 假设

以下是我在写这份 spec 之前做的假设，用户已于 2026-12-21 确认：

1. MVP 的范围就是能力地图里的 V1：七个模块。Docker、判定器审计、统计、更多 agent 都延后。
2. `tasks` 是第一个模块，所以本 spec 同时定下所有模块共用的项目基础（技术栈、目录、命令、代码风格、测试方式）。后面模块的 spec 直接引用这里，不重复写。
3. 配置文件统一用 TOML：题目的 `task.toml`、档位文件、之后的 agent 规格文件都是。理由是零运行时依赖，而且用户只需要学一种格式。
4. 运行时零第三方依赖，只用标准库。开发期依赖只有 pytest 和 ruff。
5. 包名和命令名是 `trackday`（赛道日：开自己的车上公开赛道计时，对应「用公开题集测自己的 agent」）。仓库名保持 `coder-agent-eval-harness` 不变。
6. 下载题目用本机的 `git`，不调用 GitHub API。依据是从用户的网络到 `api.github.com` 不通，而 raw 下载和 git 可用。
7. 内置的 quick 档是 `humanevalfix@1.0` 里按固定种子抽出的 30 题，种子为 0。
8. spec、注释和文档用中文，标识符用英文。
9. 缓存目录默认在系统缓存目录下（Windows 是 `%LOCALAPPDATA%\trackday`，其他系统是 `~/.cache/trackday`），可用环境变量 `TRACKDAY_CACHE_DIR` 覆盖。
10. 用户自定义的档位用 `--tier-file <路径>` 指定，MVP 不约定项目内的档位目录。
11. 内置的 quick 档在 MVP 不做离线包，第一次运行需要联网下载。

## Objective

`tasks` 模块回答一个问题：**这次要跑哪些题，每道题长什么样，它在本机上跑需要什么。** 它是整条链路的起点，`environment`、`verify`、`trial` 都靠它给出的数据工作。

使用者是要评自己 agent 的开发者。对他们来说：

- 装好工具后敲一条命令，就能拿到一组可以在本机直接跑的题，不需要 Docker，也不需要自己找题。
- 想换题集时，写一个几行的档位文件，或者直接指向本地的一个题目目录。
- 题目目录有问题时，工具明确告诉他哪个文件、哪个字段不对，而不是跑到一半才失败。

对下游模块来说：

- 拿到的是统一的数据对象，不关心题是从网上下载的还是本地目录里的。
- 每次给出的题目列表是确定的：同样的档位，在任何机器上、任何时间，得到同一组题、同一个顺序。

## 已核实的事实

这些是本 spec 的依据，都是 2026-12-21 核对过的：

- **任务目录结构**（Harbor 的 `models/task/paths.py`）：`task.toml`、`instruction.md`、`environment/`、`solution/solve.sh`、`tests/test.sh`，可选的 `trajectory.json` 和多步任务的 `steps/`。脚本按 `.sh` 优先于 `.bat` 发现。
- **`task.toml` 的字段**（Harbor 的 `models/task/config.py`）：`version`（Harbor 内部改名为 `schema_version`，旧名仍接受）、`metadata`（自由字典）、`verifier.timeout_sec`（默认 600）、`agent.timeout_sec`、`environment.{build_timeout_sec, docker_image, os, cpus, memory_mb, storage_mb, …}`。旧字段 `memory = '2G'`、`storage = '5G'` 会被换算成 MB（1G 记 1024M）。
- **HumanEvalFix 的本机运行条件是统一的**：抽查 164 题中的 5 题（第 0、1、77、160、163 道），`environment/Dockerfile` 完全一致：基于 `python:3.12-bookworm`，装 pytest 和 numpy，用 `COPY workspace/ ./` 放入初始文件，另建 `/tests` 和 `/logs/verifier`。也就是说初始工作目录的文件就在题目的 `environment/workspace/` 里，不构建镜像也拿得到。其余 159 题没有逐个核对。
- **题目脚本和隐藏测试都写死了容器路径**，例如 `cd /workspace`、`pytest /tests/test_outputs.py`、`/logs/verifier/reward.txt`，以及测试文件里的 `/workspace/Python__0.py`。这些路径的映射是 `environment` 的事，本模块只负责把它们作为数据交出去。
- **题目仓库**：`laude-institute/harbor-datasets`，Harbor 的 `registry.json` 为每个数据集固定了 git 地址、commit 和路径。`registry.json` 约 14 MB。
- **本机环境**：仓库的 `.venv` 是 Python 3.13.7；PyPI 可以直连；`git` 2.54 可用；GitHub API 不可达。

## 公共接口

其余模块只用这里列出的东西。模型一律是不可变的 dataclass，定义在 `trackday/tasks/model.py`。

```python
def parse_task(task_dir: Path, *, profile: LocalProfile | None = None,
               source: TaskSource | None = None) -> Task: ...
def load_tier(spec: str | Path) -> Tier: ...          # 内置档位名，或档位文件路径
def resolve_tasks(tier: Tier, *, cache_dir: Path | None = None) -> list[Task]: ...
def validate_task_dir(task_dir: Path, *, profile: LocalProfile | None = None) -> list[Problem]: ...
def find_task_dirs(path: Path) -> list[Path]: ...      # 路径本身或其下所有任务目录
```

数据对象：

```python
@dataclass(frozen=True)
class Task:
    id: str                    # "humanevalfix/python-0"
    name: str                  # "python-0"
    dataset: str               # "humanevalfix"
    path: Path                 # 宿主机上的任务目录
    instruction: str           # instruction.md 的内容
    agent_timeout_sec: float | None
    verifier_timeout_sec: float | None
    tests_dir: Path
    solution_script: Path | None
    metadata: dict[str, object]
    source: TaskSource         # LocalSource(path) 或 GitSource(git_url, commit, path)
    unsupported: tuple[str, ...]   # 非空表示本机模式跑不了，每项是一句原因

@dataclass(frozen=True)
class LocalProfile:            # 来自档位，描述在本机上跑这类题需要什么
    runtime: str               # MVP 只支持 "python"
    python: str                # 例如 "3.12"
    deps: tuple[str, ...]
    workspace_from: str        # 任务目录下的相对路径，例如 "environment/workspace"
    workspace_path: str        # 环境内的路径，例如 "/workspace"
    tests_path: str            # 例如 "/tests"
    verifier_logs_path: str    # 例如 "/logs/verifier"
```

三种异常，都带出错的文件路径和字段名：`TaskFormatError`（题目目录不合法）、`TierError`（档位文件不合法）、`SourceError`（下载或定位题目失败）。

解析规则：

- 必需的是 `task.toml`、`instruction.md`（非空）、`tests/test.sh`。缺任何一个都不算任务。
- `task.toml` 里不认识的字段一律忽略，保证 Harbor 以后加字段时不会弄坏我们。
- 旧字段按 Harbor 的规则换算：`memory = '2G'` 记为 2048 MB。
- `solution/solve.sh` 缺失不报错，`solution_script` 记为 `None`，因为空跑基线不需要它，但 oracle 基线需要。
- `unsupported` 在以下情况非空，解析照常进行，只是标记出来：声明了 `[[steps]]`（多步任务）；`[verifier].environment_mode` 为 `separate` 或设置了 `[verifier].environment`（独立判定环境）；`[verifier.env]` 非空（2026-12-22 随 `verify` 模块的 spec 加入：Harbor 会把这些变量传给判定脚本，本机模式没有实现）；`environment.os` 为 `windows`；只有 `.bat` 脚本。

## 档位

档位（tier）是「跑哪些题加在本机怎么跑」的完整定义，是一个 TOML 文件。内置档位随包发布，在 `src/trackday/tasks/tiers/` 下；MVP 只有一个 `quick.toml`：

```toml
name = "quick"
description = "HumanEvalFix 中按固定种子抽取的 30 道小题，本机直跑"

[source]
registry = "humanevalfix@1.0"     # 或者 local = "../my-dataset"

[select]
count = 30
seed = 0

[local]
runtime = "python"
python = "3.12"
deps = ["pytest", "numpy"]
workspace_from = "environment/workspace"
workspace_path = "/workspace"
tests_path = "/tests"
verifier_logs_path = "/logs/verifier"
```

规则：

- **来源**二选一。`registry` 是 Harbor registry 里的 `数据集名@版本`，工具查 registry 得到 git 地址、commit 和路径；`local` 是本地目录，里面每个含 `task.toml` 的子目录是一道题。
- **选题是确定的**：先按题名排序，再用 `random.Random(seed).sample` 抽 `count` 个，最后再按题名排序输出。同样的档位文件在任何机器上得到同一组题。`count` 大于题目总数时报错，并说明一共有多少题。
- **可选筛选**：`[select.filter]` 支持按 `metadata` 里的字段筛（如 `difficulty = ["medium"]`）。MVP 实现它只是为了档位文件完整，quick 档不用。
- 下载只取被选中的题目目录，不取整个仓库；已下载的按 commit 缓存，离线可用。缓存里的文件保持原始行尾，不受本机 git 的 `autocrlf` 设置影响（Windows 上行尾被改写会弄坏 shell 脚本）。
- 题目目录是第三方数据。本模块只按固定的相对路径读取已知文件，不执行其中任何脚本。

## CLI 子命令

`tasks` 的子命令实现放在 `trackday/tasks/cli.py`，由顶层入口挂载。顶层入口 `trackday/cli.py` 和 `python -m trackday` 在本模块里搭出最小骨架，之后的模块往里加自己的子命令。库代码不打印任何东西，输出只发生在 `cli.py`。

```
trackday tasks tiers                                        列出内置档位
trackday tasks list   [--tier NAME | --tier-file PATH] [--all] [--json]
trackday tasks show   <id> [--tier NAME | --tier-file PATH]
trackday tasks validate <path> [--tier NAME | --tier-file PATH]
```

- `list` 默认列出档位选中的题；`--all` 列出来源里的全部题。`--json` 输出机器可读的 `Task` 列表。
- `validate` 不带档位时只检查目录结构；带档位时同时检查档位的本机运行信息是否适用（例如 `workspace_from` 指向的目录是否存在）。
- 退出码：0 表示成功，1 表示题目或档位不合法，2 表示命令行用法错误。

## Tech Stack

- Python 3.12 及以上（与 Harbor 的要求一致；本机在 3.13.7 上开发）。
- 运行时只用标准库：`tomllib` 读 TOML，`dataclasses` 建模，`argparse` 做命令行，`subprocess` 调 git。
- 构建后端 hatchling。开发期依赖：pytest、ruff。
- 不引入 pydantic、click、rich 等任何第三方运行时依赖。这是「clone 下来就能跑」的前提。

## Commands

在仓库根目录执行，`python` 指 `.venv` 里的解释器（先激活 venv，或把 `python` 换成 `.venv/Scripts/python`）。

```
安装（一次性）:  python -m pip install -e ".[dev]"
测试:            python -m pytest -q
检查并格式化:    python -m ruff check . && python -m ruff format .
格式检查:        python -m ruff format --check .
运行:            python -m trackday tasks list --tier quick
真题联调（联网）: python -m pytest -q -m network
```

## Project Structure

```
pyproject.toml
src/trackday/
  __init__.py
  __main__.py            # python -m trackday
  cli.py                 # 顶层入口：全局参数，挂载各模块的子命令（cli 模块逐步补全）
  tasks/                 # 本模块
    __init__.py          # 只导出「公共接口」一节列出的名字
    model.py             # Task、LocalProfile、Tier 及三种异常
    harbor_task.py       # Harbor 任务目录的解析
    validate.py          # 目录结构与本机适用性检查
    tier.py              # 档位文件的加载与选题
    registry.py          # Harbor registry 的下载、缓存与查找
    source.py            # 本地目录与 git 两种来源
    cli.py               # tasks 子命令
    tiers/quick.toml     # 内置档位
tests/
  tasks/                 # 与 src/trackday/tasks 一一对应的测试文件
  fixtures/dataset-a/    # 自造的最小 Harbor 格式题目，不含任何第三方题目
```

之后的模块按同样的方式各占 `src/trackday/` 下一个子包。

## Code Style

- 全部带类型标注；模型用 `frozen=True` 的 dataclass；路径一律用 `pathlib.Path`。
- 库代码不打印、不读写全局状态；输入输出通过参数和返回值。
- 模块内的辅助函数以下划线开头；对外的东西只在 `__init__.py` 里导出。
- 注释和文档字符串用中文，写「为什么」而不是复述代码。
- ruff：行宽 100，启用 E、F、I、W、UP、B 规则组，`target-version = "py312"`。
- 类型标注靠自觉，MVP 不引入类型检查器（见延后项）。

一个有代表性的函数：

```python
def parse_task(
    task_dir: Path,
    *,
    profile: LocalProfile | None = None,
    source: TaskSource | None = None,
) -> Task:
    """解析一个 Harbor 格式的任务目录。

    不执行目录里的任何文件。不认识的 task.toml 字段会被忽略，
    这样 Harbor 以后新增字段时不会弄坏这里。

    Raises:
        TaskFormatError: 缺少必需文件，或 task.toml 无法解析。
    """
```

## Testing Strategy

- 框架是 pytest，测试放在 `tests/tasks/`，文件名与被测模块对应。
- **单元测试**覆盖：目录解析（正常、缺文件、TOML 语法错误、旧字段换算、未知字段、四种不支持的情况）、档位加载与选题（确定性、`count` 超限、筛选）、校验。
- **不联网的来源测试**：git 下载和缓存逻辑在测试里对一个临时 `git init` 出来的本地仓库跑，用文件路径而不是网络地址。这样测试在任何网络下都能跑。
- **真题联调**标上 `network` 标记，默认跳过，显式指定才跑。它验证真实的 HumanEvalFix 题目确实能被解析、档位信息确实适用。
- **Windows 行尾**有一条专门的测试：在本机开启 `core.autocrlf=true` 的情况下，下载到缓存里的脚本仍然是 LF。
- 测试夹具是自己写的合成题目，不把任何真实题目的内容放进仓库。
- MVP 不引入覆盖率工具，是否做完以成功标准逐条验收为准。

## Boundaries

**Always**

- 提交前测试和 ruff 全部通过。
- 每个公共函数和每条错误路径都有测试。
- 错误信息指出出错的文件路径和字段名。
- 把题目目录当作不可信数据：不执行其中的脚本，不跟随指向目录外的符号链接。
- 在 Windows 上实际跑通后才算完成（开发机就是 Windows）。

**Ask first**

- 新增任何运行时依赖（目前为零）或开发期依赖。
- 改动已批准的 spec 内容。
- 改动缓存目录的默认位置。
- 提交或推送。

**Never**

- 不在 `tasks` 里启动 agent、跑判定脚本或启动环境，这些属于别的模块。
- 不调用 GitHub API。
- 不把密钥写入任何文件。
- 不出现货币金额，也不内置 token 到金额的换算。
- 不在 `tasks` 里判断代码跑在本机还是容器里。
- 不把真实题目的内容提交进仓库。

## Success Criteria

1. 对一个合法的任务目录执行 `trackday tasks validate <目录>`，退出码为 0。缺少 `tests/test.sh` 时退出码为 1，输出里指出缺的是哪个文件。`task.toml` 有语法错误时同样退出码为 1，输出里指出文件和行号。
2. 声明了 `[[steps]]` 的题目能被解析，`Task.unsupported` 里有一句说明原因；`validate` 带档位时对它退出码为 1。
3. `task.toml` 里出现我们没见过的字段时解析照常成功。`memory = '2G'` 解析为 2048 MB。`version = "1.0"` 和 `schema_version` 两种写法都接受。
4. `trackday tasks list --tier quick` 输出恰好 30 道题，题名升序。连续两次运行输出相同；把缓存目录换一个位置重新运行，输出仍然相同。
5. 第一次运行上一条命令时，缓存里只出现被选中的 30 个题目目录。第二次运行不产生任何网络访问。
6. 在本机把 git 的 `core.autocrlf` 设为 `true` 后重新下载，缓存里的 `test.sh` 和 `solve.sh` 仍然是 LF 行尾。
7. `trackday tasks show humanevalfix/python-0 --tier quick` 打印出题目说明全文、两个超时（各 600 秒）、`solution/solve.sh` 的路径，以及档位的本机运行信息。
8. 档位的 `count` 大于题目总数时报 `TierError`，信息里说明总共有多少题。
9. `--json` 的输出能被 `json.loads` 解析，每个元素带有 `id`、`path`、`agent_timeout_sec`、`verifier_timeout_sec`、`unsupported` 五个字段。
10. 联网联调通过：真实的 quick 档 30 道题全部解析成功，且每道题的 `environment/workspace/` 都存在。
11. `python -m pytest -q` 在不联网的情况下全部通过；`python -m ruff check .` 和 `python -m ruff format --check .` 无报错。

## Out of Scope (Deferred)

- **从 Dockerfile 自动推断本机运行信息**（`tasks inspect` 之类的命令）。现在靠人写档位；等要接的题集多了再做。
- **每题级别的本机运行信息覆盖**。抽查显示 HumanEvalFix 是统一的，暂时用不上。
- **多步任务、独立判定环境、Windows 容器任务**。解析时标记为不支持，不实现运行。
- **registry 的浏览和搜索命令**（按类别列数据集等）。MVP 只按 `名字@版本` 查找。
- **Harbor Hub 的下载 API**。直接用 registry 加 git 就够了。
- **`trajectory.json`、`artifacts`、MCP、skills 等任务字段**。本地直跑用不到。
- **类型检查器**（mypy 或 pyright）。等代码量上来再定。
- **持续集成**。仓库现在只有一台开发机。

## Open Questions

已确认（2026-12-21，用户逐条答复）：

1. 配置文件用 TOML。
2. 命令名和包名是 `trackday`。
3. quick 档为 30 题、种子 0。
4. 内置的 quick 档在 MVP 不做离线包，第一次运行需要联网下载。

仍然待定：

1. **registry 固定到哪个提交**：默认跟 Harbor 仓库里 `registry.json` 的某一个提交，具体是哪个放到计划阶段确定并验证。
