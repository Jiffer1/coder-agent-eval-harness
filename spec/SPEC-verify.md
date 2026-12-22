# Spec: verify 模块 — V1

状态：已批准（2026-12-22）。提出于 2026-12-22。
对应能力地图里的模块 `verify`（见 `spec/capability-map.md`）。它只依赖 `environment` 和 `tasks`，这两个模块都已完成。
项目基础的通则（技术栈、命令、代码风格、测试方式）沿用 `spec/SPEC-tasks.md`，这里只写本模块特有的部分。

## 假设

以下是写这份 spec 时做的假设，用户已于 2026-12-22 逐条确认。标了「待确认」的是当时专门提出来确认的：

1. **判定只有一条路**：跑题目自带的 `tests/test.sh`，读它写出的 reward 文件。trackday 不看脚本的退出码，也不解析测试输出里的 passed、failed。HumanEvalFix 的脚本恒以 0 退出，分数只看 reward 文件；Harbor 也是这样。
2. **隐藏测试由本模块注入**。调用 `verify` 之前，环境里没有 `tests/`；`verify` 自己上传。这是能力地图的规则 5，落实在这里。
3. **流程和 Harbor 相同，五步**：清除旧的 reward 文件，上传 `tests/`，运行测试脚本，取回判定目录，读数。
4. **读数的规则照搬 Harbor**：`reward.json` 存在就读它，否则读 `reward.txt`。两个文件都没有、文件是空的、解析不出数值、NaN 或 Inf，都算「没有有效读数」。
5. **没有有效读数时，这一次按不通过计，不重试，但和 0 分分开记**（待确认）。结果里既有读数也有「没有读数的原因」，报告能把「agent 真拿 0 分」和「判定器没给出读数」分开数。Harbor 的口径与此相同。
6. **通过 = 总分不低于 1.0**（待确认）。
7. **总分怎么算**（待确认）：`reward.txt` 就是一个数。`reward.json` 是单个数时总分就是它；是对象时取名为 `reward` 的那一项，没有这一项就取各项的平均值。原始的各项都保留在结果里。
8. **超时**：调用方给了 `timeout_sec` 就用它，否则用题目声明的 `verifier.timeout_sec`，题目没声明时是 600 秒。超时只计测试脚本的运行时间，清除、上传、取回不计入。
9. **脚本用环境的 bash 运行，不看 shebang**，工作目录是档位的 `workspace_path`。与 `environment` 的 `run_script` 相同。Windows 的检出里没有可执行位，直接执行脚本走不通。
10. **本机模式防不了蓄意作弊的 agent**：agent 和判定脚本是同一个系统用户，agent 留下的后台进程在判定期间仍然在跑。本模块只做 Harbor 做的那一条：运行之前清除旧的 reward 文件。
11. **verify 是库，没有命令行**。`trial` 调用它，使用者通过之后的 `run` 命令间接触到它。

## Objective

`verify` 模块回答一个问题：**这道题做对了没有。**

使用者是要评自己 agent 的开发者。对他们来说：

- 过没过由题目自带的测试说了算，trackday 不掺入自己的判断。
- 原始记录都留着：测试脚本的全部输出、reward 文件，原样保存。对结果有疑问时可以自己看。
- 判定器自己出问题时看得出来：超时、没写 reward、写了坏值，和 agent 真拿 0 分是两回事。

对 `trial` 来说：

- 一次函数调用：传环境、题目、档位和一个宿主机目录，拿回一个不可变的 `Verdict`。
- 不需要知道 Harbor 的 reward 文件、目录约定和命令形式。
- 不需要知道环境是本机还是容器。

## 已核实的事实

这些是本 spec 的依据，都是 2026-12-22 核对的。Harbor 的部分读的是它的源码，没有运行它。

- **Harbor 判定器的流程**（`src/harbor/verifier/verifier.py`）：先运行 `rm -f -- /logs/verifier/reward.txt /logs/verifier/reward.json`，把 `tests/` 上传到 `/tests`，运行测试脚本，把 `/logs/verifier` 取回试验目录，最后读数。命令是 `(/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1`，运行前对 `.sh` 做 `chmod +x`。
- **Harbor 的读数规则**：`reward.txt` 的全部内容按 `float()` 解析，空文件、解析失败、NaN 和 Inf 都报错。`reward.json` 用 `json.loads`，顶层必须是一个数，或者一个值全是数的对象。两个文件都在时读 `reward.json`。
- **Harbor 对判定出错的处理**（`models/trial/error_policy.py`）：判定超时、找不到 reward 文件、reward 文件是空的、reward 解析不了，这四种都是「计入成绩、不重试、没有有效 reward」。`tests/` 传不进环境、判定目录取不回来，这两种是「不计入成绩、要重试」。
- **Harbor 没有写「reward 多少算通过」**。它的 Python 源码只在结果里存 rewards，通过率是在排行榜那一侧算的，口径我没有核实到。HumanEvalFix 的 reward 只有 0 和 1；Terminal-Bench 2.0 我没有逐题核对。
- **默认的判定超时是 600 秒**（Harbor 的 `VerifierConfig.timeout_sec`）。`tasks` 模块里的默认值相同，但 `harbor_task.py` 里那条注释写的是「Harbor 没写默认值」，注释写错了，实现这个模块时顺手改掉。
- **Harbor 会把 `task.toml` 里 `[verifier.env]` 的变量传给判定脚本**。Terminal-Bench 2.0 和 SWE-bench Verified 都没有用这个字段（2026-12-19 核对）。`tasks` 模块在此之前忽略它，也不标记为不支持；这份 spec 批准之后标为不支持（见 Open Questions 第 4 条）。
- **quick 档的脚本形状一致**。缓存里的 31 道 HumanEvalFix 题目，`tests/test.sh` 完全相同（去掉 CR 之后逐字节一致，脚本里也没有题名）：`cd /workspace`，运行 `pytest /tests/test_outputs.py`，把 0 或 1 写进 `/logs/verifier/reward.txt`，最后 `exit 0`。
- **命令形式在本机走得通**。用 `environment` 模块的真实现加仓库里的合成题实测：
  - `exec([shell, "--noprofile", "--norc", "-c", "(<脚本>) > <输出文件> 2>&1"])` 能跑通。路径先用 `localize` 换成宿主机路径；试验目录不允许有空白和 shell 特殊字符，所以不需要转义。
  - `rm -f -- …` 清掉了预先放好的 `reward.txt` 和 `reward.json`，用时约 0.07 秒。
  - 未解的题得到 reward 0，套用答案之后得到 1，一次判定 0.2 到 0.8 秒。
  - 测试脚本派生两个 `sleep 60`、超时设 1 秒：`exec` 在 1.01 秒返回，之后按进程名查不到 `sleep`。
  - `download_dir` 连续两次取到同一个目录不报错，是合并覆盖。
  - 真题 `python-107`：先 0 后 1，分别用了 0.79 秒和 0.58 秒。
  - 测试输出文件里有 CR。Windows 上原生的 Python 往文件里写文本时，把 `\n` 写成 `\r\n`。读 reward 时去掉首尾空白即可。

## 公共接口

其余模块只用这里列出的东西。

```python
class VerifierFailure(str, Enum):
    TIMEOUT = "timeout"                # 到了超时还没结束
    MISSING_REWARD = "missing_reward"  # 脚本结束了，但没有写 reward 文件
    EMPTY_REWARD = "empty_reward"      # reward 文件是空的，或只有空白
    BAD_REWARD = "bad_reward"          # 解析不出数值，或是 NaN、Inf

@dataclass(frozen=True)
class Verdict:
    rewards: dict[str, float] | None   # 各项读数；没有有效读数时为 None
    failure: VerifierFailure | None    # 没有有效读数时的原因；否则为 None
    reason: str                        # 没有有效读数时的一句说明；否则为空串
    source: str                        # "reward.json" 或 "reward.txt"；没有读数时为空串
    returncode: int | None             # 测试脚本的退出码，仅供参考；超时为 None
    duration_sec: float                # 测试脚本运行了多久
    timeout_sec: float                 # 这次用的超时

    @property
    def reward(self) -> float | None: ...   # 总分，见假设 7
    @property
    def passed(self) -> bool: ...           # 总分不低于 1.0

def verify(env: Environment, task: Task, profile: LocalProfile, *,
           verifier_dir: Path, timeout_sec: float | None = None) -> Verdict: ...
```

- `VerifierError` 继承 `TrackdayError`，带出错的路径或字段：题目在本机模式不支持；`tests/test.sh` 不存在；清除旧的 reward 文件失败。环境自己的错误（`EnvironmentError`）原样抛出，本模块不另包一层。
- `verifier_dir` 是宿主机上的目录，判定产物放在这里。调用方给它一个新目录；已经存在就合并覆盖。`trial` 传的是试验目录下的 `verifier/`。
- 一次判定之后，`verifier_dir` 里有：

```
<verifier_dir>/
  test-stdout.txt             # 测试脚本的全部输出，stdout 与 stderr 合并
  reward.txt 或 reward.json   # 测试脚本写的，原样
  …                           # 脚本自己写进判定目录的其他文件
```

- `Verdict` 里只有数值、原因和退出码，没有路径，也没有环境变量的值。

### 与能力地图的出入

能力地图给这个模块写的是：「判定前才注入 `tests/`，跑 `tests/test.sh`，读 `reward.txt` 或 `reward.json`；运行前清除旧文件，拒绝空文件、非数值和 NaN/Inf；保存原始输出」。下面三处是我的补充，需要你确认：

1. **结果里区分「没有有效读数」和「0 分」**。能力地图说了要拒绝坏值，没说拒绝了之后怎么记。
2. **「通过」的口径和总分的算法**（假设 6、7）。能力地图没有写。
3. **`verify` 多要一个宿主机目录 `verifier_dir`**。判定产物要落到宿主机上，而把环境内路径换成宿主机路径只有 `environment` 能做，所以由调用方给目录。

## 实现

### 判定流程

1. **检查前提**。`task.unsupported` 非空时抛 `VerifierError`，列出原因；`task.tests_dir` 下的 `test.sh` 不是文件时也抛 `VerifierError`。这两种情况不碰环境。
2. **清除旧的 reward 文件**。运行 `rm -f -- <reward.txt> <reward.json>`，两个路径都是判定目录下的，工作目录是 `workspace_path`，超时 60 秒。退出码不是 0 就抛 `VerifierError`，带上 stderr 的末尾。只删这两个文件，判定目录里的其他东西不动。
3. **上传 `tests/`**。`upload_dir(task.tests_dir, profile.tests_path)`。路径改写和 CRLF 转 LF 由 `environment` 做。上传是合并覆盖：同一个环境里判定第二次时，上一次留下的文件不会被清掉。
4. **运行测试脚本**。运行 `(<tests_path>/test.sh) > <verifier_logs_path>/test-stdout.txt 2>&1`，工作目录是 `workspace_path`，超时见假设 8。两条命令都用 `exec` 启动环境的 shell（`info.shell`，带 `--noprofile --norc`）去执行 `-c` 后面的字符串，路径来自 `localize`。
5. **取回判定目录**。`download_dir(profile.verifier_logs_path, verifier_dir)`。
6. **读数**。只读 `verifier_dir` 里的文件，见下一节。

超时的时候 `exec` 会终止整棵进程树，`test-stdout.txt` 里留着已经写出的部分，因为输出从头到尾都写在文件里，不走管道。

### 读数

按顺序判断，命中即止：

| 情况 | 结果 |
|---|---|
| 脚本超时 | `TIMEOUT`。不再读文件：脚本没跑完，写了半个的读数不算数 |
| `verifier_dir` 里没有 `reward.json`，也没有 `reward.txt` | `MISSING_REWARD` |
| 读的是 `reward.txt`，去掉首尾空白后是空的 | `EMPTY_REWARD` |
| 读的是 `reward.txt`，`float()` 失败，或结果不是有限数 | `BAD_REWARD` |
| 读的是 `reward.json`，`json.loads` 失败 | `BAD_REWARD` |
| 读的是 `reward.json`，顶层不是数，也不是「值全是数的对象」 | `BAD_REWARD` |
| 读的是 `reward.json`，有一个值不是有限数 | `BAD_REWARD` |
| 文件按 UTF-8 解不了码 | `BAD_REWARD` |

- `reward.txt` 读出一个数时，记为 `{"reward": 值}`。`reward.json` 的顶层是一个数时也一样；是对象时原样记录。
- JSON 的 `true` 和 `false` 按 Harbor 的规则当作 1 和 0。空对象 `{}` 算 `BAD_REWARD`。
- 解析部分是纯函数，只接收文件内容，不碰环境，单独测试。

### 总分与通过

- `reward`：`rewards` 为 `None` 时是 `None`；只有一项时就是它；有名为 `reward` 的项时取它；否则取各项的平均值。
- `passed`：`reward` 不为 `None` 且不小于 1.0。

## Project Structure

本模块新增的部分：

```
src/trackday/verify/
  __init__.py     # 只导出「公共接口」一节列出的名字
  reward.py       # reward 文件的读取与解析，纯函数
  verifier.py     # verify()：五步流程
tests/verify/
  test_reward.py
  test_verifier.py
  test_network_real_task.py
```

另外改一处注释：`src/trackday/tasks/harbor_task.py` 里 `DEFAULT_VERIFIER_TIMEOUT_SEC` 上面那一句。

## Code Style

沿用 `spec/SPEC-tasks.md`。本模块有代表性的一段：

```python
def verify(
    env: Environment,
    task: Task,
    profile: LocalProfile,
    *,
    verifier_dir: Path,
    timeout_sec: float | None = None,
) -> Verdict:
    """在 agent 阶段结束之后判定一道题。

    把题目的 tests/ 放进环境，运行 tests/test.sh，读它写出的 reward 文件。
    测试脚本的输出和 reward 文件原样保存在 verifier_dir 里。

    Raises:
        VerifierError: 题目在本机模式不支持，tests/test.sh 不存在，或者清除旧的 reward 文件失败。
        EnvironmentError: 环境没有 start()，或者环境里的操作失败。
    """
```

## Testing Strategy

- 测试放在 `tests/verify/`，用 pytest。
- **读数规则**用表格驱动的单元测试，每一条规则至少一个正例和一个反例。
- **流程**用真的本机环境和仓库里的合成题（`tests/fixtures/local-task/`，形状和 HumanEvalFix 相同），再在测试里现场造几个只差一处的题目：不写 reward、写空文件、写坏值、睡 60 秒、写 1 之后以 3 退出、同时写两个文件。复用 `tests/environment/conftest.py` 里的 venv 夹具，不联网。
- **调用顺序和超时的来源**用一个记录调用的假 `Environment` 来测：清除在上传之前，上传在运行之前，运行在取回之前；`timeout_sec` 给了就用它，没给用题目的。
- **进程**：超时之后按进程名确认没有 `sleep` 留下，做法和 `environment` 的测试相同。
- **真题联调**标 `network`：`python-107` 先 0 后 1。只执行人工逐行看过脚本的题目。

## Boundaries

**Always**

- 提交前测试和 ruff 全部通过。
- 每条读数规则和每条错误路径都有测试。
- 测试脚本的输出和 reward 文件原样保存，不改写、不截断。
- 题目目录只读。
- 错误信息指出出错的文件路径或字段。
- 在 Windows 上实际跑通后才算完成。

**Ask first**

- 新增任何运行时依赖或开发期依赖。
- 改动已批准的 spec 或能力地图，包括改 `tasks` 模块的规则。
- 推送。提交按 2026-12-21 的授权办：每个任务验证通过后提交一次，整个 MVP 完成后再推送。

**Never**

- 不自己判断对错：不看退出码，不解析测试输出。
- 不重试。重试和失败分类归 `trial`。
- 不启动 agent，不运行 `solution/` 里的任何东西。
- 不把宿主机环境变量的值写进任何文件和结果。
- 不删除 `verifier_dir` 之外的东西。运行之前只删两个 reward 文件。
- 不处理 agent 留下的后台进程。有的题要靠 agent 留下的服务来判定。
- 不假装本机模式能防住作弊的 agent。
- 不出现货币金额。

## Success Criteria

1. 合成题未解：`reward == 0.0`，`passed` 为假，`failure` 和 `reason` 都是空的。真的 0 分不是故障。
2. 套用答案之后：`rewards == {"reward": 1.0}`，`passed` 为真，`source == "reward.txt"`，`verifier_dir/test-stdout.txt` 里有测试脚本的输出。
3. 判定目录里预先放一个内容为 1 的 `reward.txt`，测试脚本什么都不写：结果是 `MISSING_REWARD`，取回的目录里没有 `reward.txt`。
4. 测试脚本睡 60 秒并派生两个 `sleep 60`，`timeout_sec=1`：`verify` 在 10 秒之内返回 `TIMEOUT`，随后按进程名查不到 `sleep`。
5. 读数：空文件和只有空白的文件得 `EMPTY_REWARD`；`abc`、`NaN`、`1e400`、`{"reward": "1"}`、`{"a": [1]}`、`[]`、`{}` 得 `BAD_REWARD`；` 1 `、`0.5`、`{"reward": 1}`、单个数 `0.5`、`{"correctness": 1, "style": 0}` 得到的总分依次是 1.0、0.5、1.0、0.5、0.5。
6. 两个文件都在而值不同：读的是 `reward.json`，`source == "reward.json"`。
7. 测试脚本写 1 之后以 3 退出：`passed` 为真，`returncode == 3`。
8. 环境启动并运行过别的脚本之后，试验目录下没有 `tests`；调用 `verify` 之后才有。
9. `unsupported` 非空的题：抛 `VerifierError`，信息里带着原因；假环境没有被调用过任何操作。
10. 真题联调：`python-107` 先 0 后 1。venv 已经缓存时，一次判定在开发机上不超过 5 秒。
11. 不联网时 `python -m pytest -q` 全部通过；`python -m ruff check .` 和 `python -m ruff format --check .` 无报错。

## Out of Scope (Deferred)

- **独立判定环境和判定器审计**。属于延后的 `environment-docker` 和 `audit`。
- **Harbor 的其余判定选项**：`[verifier.env]`、`[verifier.user]`、文件过滤、多步任务、`.bat` 和 PowerShell 脚本。其中 `unsupported` 非空的题目，本模块直接拒绝。
- **按标准答案的耗时推算超时**。EvalPlus 的做法，记在调研笔记里，V1 不做。
- **重试、失败分类、结果落盘**。归 `trial`。
- **清理**。环境里的 `tests/` 和判定目录用完不删，试验目录的清理归 `run`。
- **重复判定时的清理**。再次判定只覆盖同名文件。
- **隔离 agent 留下的后台进程**，例如在另一个环境里判定。本机模式做不到。

## Open Questions

全部已确认（2026-12-22，你的原话「同意」）：

1. **没有有效读数时按不通过计，不重试，结果里记下原因**（假设 5）。照 Harbor 的口径：测试脚本跑不完或者不写 reward，多数时候是 agent 把工作区弄坏了，不计入成绩会高估 agent。和 Harbor 一致也让两边的读数可比。
2. **通过的口径是总分不低于 1.0**（假设 6）。Harbor 的口径我没有核实到，这一条是我定的。
3. **多维 `reward.json` 的总分算法**（假设 7）。HumanEvalFix 用不到，是为以后接 Rubric 类的题集留的。
4. **`[verifier.env]` 非空的题标为不支持**。`spec/SPEC-tasks.md` 的不支持清单已经加上这一项，`tasks` 模块的规则随之修改。两套主流题集都没有用到这个字段。
5. **与能力地图的三处出入**（结果里区分「没有读数」和「0 分」、通过口径、`verifier_dir` 参数）。接受。
