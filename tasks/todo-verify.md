# 任务清单：trackday — verify 模块

Source spec: `spec/SPEC-verify.md`
Source plan: `tasks/plan-verify.md`

状态：已批准（2026-12-22）。写于 2026-12-22。7 个任务已全部实现，检查点 1 到 3 通过。

## 进度与实现记录

更新于 2026-12-22。

**进度**：Task 1 到 7 完成，检查点 1 到 3 通过。spec 的 11 条成功标准全部通过，证据见文末的核对表。测试：不联网的 287 个通过、5 个跳过（跳过的原因和 environment 模块相同），联网的 14 个通过；ruff 的检查与格式检查通过。不联网的测试整个跑一遍约 49 秒，联网的约 70 秒。在全新的克隆和全新的 venv 里，不联网的测试结果相同，ruff 同样通过。

**提交**（分支 `verify-module`）：`e9566c1`（Task 1）、`75162e8`（Task 2）、`c10adbc`（Task 3）、`7919d02`（Task 4）、`cb9326a`（Task 5）、`d908e5f`（Task 6）。

**实现中发现、与下文写法不同的地方**：

- Task 1：`tests/tasks/test_validate.py` 里「带档位时不支持的题是 error」原来只测 `multi-step` 一种，现在对 `UNSUPPORTED` 表里的每一种都测。`tests/tasks` 的测试从 106 个变成 114 个。
- Task 2：`VerifierFailure` 用的是 `enum.StrEnum`，不是 spec 里写的 `str, Enum`。两者行为相同（值是字符串，`failure.value` 是 `"timeout"` 这些），ruff 的规则 UP042 要求用前者。
- Task 3：夹具上移的范围比计划多两样，见上面「与 spec、计划的出入」第 1 条。`tests/environment/` 下的测试文件一行没改。
- Task 4：假环境不记录 `localize` 的调用，只记录有副作用的操作（`exec`、`upload_dir`、`download_dir`），这样「调用的顺序」断言的就是这四个操作。
- Task 5：6 个用例第一次跑就全过，因为测的是 Task 4 已经做出来的行为。为了确认这些测试不是摆设，做了一次变异检查：把清除那一步换成空操作，「旧 reward 文件」那条测试立刻变红，读到了预先写好的 `reward.json`、得 1.0；还原之后通过。
- Task 6：文件名是 `tests/verify/test_network_real_task_verify.py`，比清单里写的多一个 `_verify`。pytest 在不带 `__init__.py` 的目录下要求测试文件名唯一，environment 里已经有同名的文件，重名会让不联网的测试也收集失败。三道题一次判定 0.62 到 0.82 秒。
- Task 7：联网测试全量跑的时候，第一次有 3 个失败，用时 242 秒（平时约 70 秒）。那一次只留了最后一行输出，失败的名字没有抓到。紧接着重跑两次，都是 14 个全过、约 70 秒。判断是网络变慢造成的偶发失败，不是代码问题，但没有证据能排除别的可能。verify 的 3 个联网测试此前单独跑过三次，每次都通过。

## 约定

**命令**（在仓库根目录执行，`python` 指 `.venv/Scripts/python`）

```
python -m pytest -q                          # 不联网的测试
python -m pytest -q -m network               # 真题联调，需要联网
python -m ruff check . && python -m ruff format --check .
```

**完成的含义**：一个任务要同时满足它自己的验收条件和 `tasks/plan-verify.md` 里的「完成标准」。行为在运行时验证过才算完成，只有测试通过不算。

**检查点**：检查点 1 和 2 都是自动化项，通过后接着往下做，并在回复里报告结果。检查点 3 停下来等你审阅。

**提交与分支**：用户已授权（2026-12-21）每个任务验证通过后提交一次。本模块在分支 `verify-module` 上开发，它是从 `environment-module` 分出来的。spec 和计划已经提交（`9e8284b`）。用户 2026-12-22 改了合并的节奏：verify 做完就合并到 `main`，然后暂停等他安排，不再等整个 MVP。推送仍然要等用户明说，这次没有授权。

**测试约定**

- 新增的测试放在 `tests/verify/`，文件名与被测模块对应。本模块共用的夹具放在 `tests/verify/conftest.py`。
- 读数规则用表格驱动的单元测试，不碰环境。
- 流程用真的本机环境和现场造的合成题，每个用例只差一处。venv 用会话级的夹具，不联网。
- 调用顺序、超时的来源、前提失败时不碰环境，这三样用一个记录调用的假环境来测。
- 现场造题用 `make_task` 夹具：按给定的内容写出一个任务目录，文件一律是 LF。
- 「进程都死了」按进程名向系统查询，做法和 environment 的测试相同。
- 真题联调标 `network`，默认不跑。真题只用 python-107、python-0、python-163 三道，它们的每个文件都逐行看过。
- 行尾一律在 Python 里按字节断言。

## 与 spec、计划的出入

实现时按下面三条做。它们都是澄清或加码，不是改需求，用户已于 2026-12-22 确认：

1. **夹具上移的范围比计划多两样**。计划的决策 8 说 environment 专用的夹具留在原处。实际上 `demo_venv` 要用到「造档位」和「取基础解释器」两个辅助函数，而 pytest 的两个 conftest 之间不方便互相导入。所以现场打包的 wheel 和 `demo_venv` 一并上移到 `tests/conftest.py`，只有 `offline_pip` 和 `reward_of` 留在 `tests/environment/conftest.py`。
2. **真题联调用三道题**。spec 的成功标准第 10 条只写了 `python-107`，测试里对 python-107、python-0、python-163 三道各走一遍。多两道是加码。
3. **多一条重复判定的测试**。同一个环境连续判定两次，不报错，结果相同。spec 的「Out of Scope」里写了这个行为（只覆盖同名文件），没有列为成功标准。

## 基准值

以下数值由 2026-12-22 的实测得出，写进测试或手动验证时对照：

- venv 已经缓存时，一次判定 0.2 到 0.8 秒；清除旧文件那一步约 0.07 秒。
- 超时设 1 秒、脚本派生两个 `sleep 60`：`exec` 约 1.0 秒返回，随后 `sleep` 的数量回到运行之前。
- 合成题 `tests/fixtures/local-task`：未解时 `reward.txt` 的内容是 `0\n`，套用 `solution/solve.sh` 之后是 `1\n`。未解时测试输出里有一段提到 `answer.py` 的 traceback。
- 真题的期望结果：python-107、python-0、python-163 在套用标准答案之前 reward 为 0，之后为 1。
- 现有测试的数量：不联网的 223 个通过、5 个跳过；联网的 11 个。上移夹具之后这两个数不变。

## 阶段 1：规则与读数（不碰环境）

### Task 1: `[verifier.env]` 非空的题标为不支持

**Description:** Harbor 会把 `task.toml` 里 `[verifier.env]` 的变量传给判定脚本，本机模式没有实现。此前 `tasks` 模块悄悄忽略它，现在标为不支持，`tasks validate` 和 `tasks show` 就会报出来。顺手改正默认超时那条注释。

**要点**

- `_unsupported_reasons`：`[verifier]` 下的 `env` 是非空的表时加一条原因，文本里有「[verifier.env]」。`env` 没写或是空表时不加。
- `DEFAULT_VERIFIER_TIMEOUT_SEC` 上方的注释改成：与 Harbor 的默认值相同。
- 夹具：新增 `tests/fixtures/dataset-a/verifier-env/`，`task.toml` 里写一个非空的 `[verifier.env]`，其余文件照 `separate-verifier` 的样子。
- `tests/tasks/test_validate.py`：`UNSUPPORTED` 表加上它；「原因互不相同」的测试从 4 条改成 5 条。
- `tests/tasks/test_harbor_task.py`：`[verifier.env]` 是空表时不标。

**Acceptance criteria:**
- [ ] `parse_task(…/verifier-env)` 的 `unsupported` 恰好一条，文本里有「[verifier.env]」；带档位调用 `validate_task_dir` 把它报成 error
- [ ] `task.toml` 里写的是空的 `[verifier.env]`，或者没有这一节的题，`unsupported` 里没有这一条
- [ ] 既有测试不回归；`UNSUPPORTED` 表和「原因互不相同」的计数随之更新
- [ ] `harbor_task.py` 里不再有「Harbor 没写默认值」的说法

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/tasks`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`
- [ ] Manual: `trackday tasks validate tests/fixtures/dataset-a/verifier-env` 退出码是 1，输出里有「[verifier.env]」

**Dependencies:** 无

**Files likely touched:**
- `src/trackday/tasks/harbor_task.py`
- `tests/fixtures/dataset-a/verifier-env/`（`task.toml`、`instruction.md`、`tests/test.sh`）
- `tests/tasks/test_validate.py`
- `tests/tasks/test_harbor_task.py`

**Estimated scope:** S

### Task 2: 读数

**Description:** Harbor 的 reward 契约：从一次运行的结果和取回的判定目录得出 `Verdict`。全部是纯函数，不碰环境，不起进程。

**要点**

- `verify/reward.py`：
  - `VerifierFailure(str, Enum)`：`TIMEOUT`、`MISSING_REWARD`、`EMPTY_REWARD`、`BAD_REWARD`。
  - `Verdict`（不可变的 dataclass）：`rewards`、`failure`、`reason`、`source`、`returncode`、`duration_sec`、`timeout_sec`，以及属性 `reward`、`passed`。字段和含义按 spec 的「公共接口」一节。
  - `read_verdict(verifier_dir, run, *, timeout_sec) -> Verdict`。`run` 是测试脚本那次运行的 `ExecResult`。`run.timed_out` 为真时直接给 `TIMEOUT`，不读文件；否则 `reward.json` 优先，其次 `reward.txt`。
  - 解析和判定按 spec「读数」一节的表。数值转成 float 时溢出（`OverflowError`）按 `BAD_REWARD`。
  - `reason` 是中文的一句话，带上文件名或出错的值。
- `verify/__init__.py`：`__all__` 导出 `Verdict`、`VerifierFailure`。`verify`、`VerifierError` 在 Task 4 加进去。
- 测试用表格驱动：每组给出「写了哪些文件」和「期望的读数或原因」。

**Acceptance criteria:**
- [ ] `reward.txt` 依次是 `1\n`、`0`、` 1\r\n`、`0.5`：`rewards` 依次是 `{"reward": 1.0}`、`{"reward": 0.0}`、`{"reward": 1.0}`、`{"reward": 0.5}`；`passed` 依次是真、假、真、假；`failure` 是 `None`；`source` 是 `"reward.txt"`
- [ ] `reward.txt` 是空文件、只有空白：`EMPTY_REWARD`。内容是 `abc`、`NaN`、`inf`、`1e400`、开头带 BOM 的 `1`：`BAD_REWARD`
- [ ] `reward.json` 依次是 `1`、`0.5`、`{"reward": 1}`、`true`：总分依次是 1.0、0.5、1.0、1.0。`{"correctness": 1, "style": 0}` 的总分是 0.5，`rewards` 里两项都保留。`{"style": 0, "reward": 1}` 的总分是 1.0
- [ ] `reward.json` 不是合法的 JSON，或者是 `{"reward": "1"}`、`{"a": [1]}`、`{"a": null}`、`[]`、`{}`、`{"a": NaN}`、`Infinity`、一个 400 位的整数：`BAD_REWARD`
- [ ] 两个文件都在：读的是 `reward.json`，`source` 是 `"reward.json"`
- [ ] 两个文件都没有：`MISSING_REWARD`。文件不是合法的 UTF-8：`BAD_REWARD`
- [ ] `run.timed_out` 为真时，即使判定目录里有 `reward.txt`，结果也是 `TIMEOUT`；`returncode` 是 `None`；`reason` 里有超时的秒数
- [ ] 没有有效读数时：`rewards` 和 `reward` 是 `None`，`passed` 为假，`source` 是空串，`reason` 不是空串
- [ ] `Verdict` 不可修改；`VerifierFailure` 四个成员的值是 `"timeout"`、`"missing_reward"`、`"empty_reward"`、`"bad_reward"`
- [ ] `from trackday.verify import Verdict, VerifierFailure` 能执行

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/verify/test_reward.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** 无

**Files likely touched:**
- `src/trackday/verify/__init__.py`
- `src/trackday/verify/reward.py`
- `tests/verify/test_reward.py`

**Estimated scope:** M

### 检查点 1：读数规则

- [ ] 不联网的测试与 ruff 全绿，`tasks` 和 `environment` 的测试没有回归
- [ ] spec「读数」一节的 8 行，每一行都有正例和反例（对照表核一遍）

自动化项，通过后接着做 Task 3。

## 阶段 2：流程

### Task 3: 测试夹具

**Description:** verify 的测试要用 environment 测试里的 venv、bash、进程计数这些夹具，而 pytest 的 conftest 只对它所在的目录及子目录生效。把通用的上移到 `tests/conftest.py`，再给 verify 加一个现场造合成题的夹具。这个任务只动测试代码。

**要点**

- 从 `tests/environment/conftest.py` 挪到 `tests/conftest.py`：`FAKE_PACKAGE`、`_make_profile`、`make_profile`、`build_fake_wheel`、`running_base_interpreter`、`base_interpreter`、`fake_wheel_dir`、`demo_venv`、`bare_venv`、`real_venv`、`shell`、`_sleep_count`、`sleep_count`、`sleep_baseline`、`wait_for_sleep`。留在原处的只有 `offline_pip` 和 `reward_of`。
- `tests/verify/conftest.py`：
  - `make_task`：`make_task(directory, *, test_sh, workspace=None, task_toml=None)` 写出一个任务目录（`task.toml`、`instruction.md`、`tests/test.sh`、`environment/workspace/`），全部 LF，返回 `parse_task(目录, profile=make_profile())` 的结果。
  - `local_env`：在 `tmp_path / "trial"` 里 `open_local(…, make_profile(), cache_dir=bare_venv.cache)` 并 `start()`，测试结束时 `stop()`。返回环境和试验目录。

**Acceptance criteria:**
- [ ] `python -m pytest -q` 全绿，收集到的测试数量与上移之前相同
- [ ] `tests/environment/` 下的测试文件一行不改，仍然通过
- [ ] `make_task` 造出的题：`unsupported` 为空，`tests_dir` 下有 `test.sh`，写出的文件按字节断言是 LF
- [ ] 同一次测试会话里，verify 的测试和 environment 的测试用的是同一个 `bare_venv`（它只被建了一次）

**Verification:**
- [ ] Tests pass: `python -m pytest -q`
- [ ] Manual: 上移前后各跑一次 `python -m pytest --collect-only -q | tail -n 1`，数字相同

**Dependencies:** 无

**Files likely touched:**
- `tests/conftest.py`
- `tests/environment/conftest.py`
- `tests/verify/conftest.py`
- `tests/verify/test_fixtures.py`

**Estimated scope:** S

### Task 4: 五步流程

**Description:** `verify()`：检查前提，清除旧的 reward 文件，上传 `tests/`，运行测试脚本，取回判定目录，读数。「通过」和「不通过」两种结果用真环境测；顺序、参数和前提检查用假环境测。

**要点**

- `verify/verifier.py`：
  - `VerifierError(TrackdayError)`，带 `path` 或 `field`。
  - `verify(env, task, profile, *, verifier_dir, timeout_sec=None) -> Verdict`，步骤按 spec 的「判定流程」一节。
  - 超时：`timeout_sec` 给了就用它；否则用 `task.verifier_timeout_sec`；再没有就用 600。
  - 两条命令都是 `exec([env.info.shell, "--noprofile", "--norc", "-c", 字符串], cwd=EnvPath(profile.workspace_path), …)`。字符串里的路径来自 `env.localize`，再过一遍 `shlex.quote`。清除那一步的超时是 60 秒，写成模块级常量。
  - 清除那一步的退出码不是 0：抛 `VerifierError`，信息里有 stderr 的末尾，后面的步骤不做。
- `verify/__init__.py`：导出加上 `verify`、`VerifierError`。
- 假环境 `RecordingEnvironment`，定义在测试文件里：把 `Environment` 协议的每个成员都实现出来并记录调用。`localize` 给路径加一个前缀；`exec` 返回预设的结果；`download_dir` 往目标目录里写预设的文件。

**Acceptance criteria:**
- [ ] 真环境，合成题未解：`reward == 0.0`，`passed` 为假，`failure` 是 `None`，`reason` 是空串，`source == "reward.txt"`，`returncode == 0`
- [ ] 真环境，上传 `solution/` 并运行 `solve.sh` 之后再判定：`rewards == {"reward": 1.0}`，`passed` 为真
- [ ] `verifier_dir/test-stdout.txt` 存在，里面有测试脚本的输出；`verifier_dir/reward.txt` 的字节是 `0\n` 或 `1\n`，没有被动过
- [ ] 环境启动并运行过别的脚本之后，试验目录下没有 `tests`；调用 `verify` 之后才有
- [ ] 假环境：调用依次是 `exec`（清除）、`upload_dir`、`exec`（运行）、`download_dir`。清除的命令里有两个 reward 文件经 `localize` 之后的路径。上传的来源是 `task.tests_dir`，目标是 `profile.tests_path`；取回的来源是 `profile.verifier_logs_path`，目标是 `verifier_dir`。两次 `exec` 的 `cwd` 都是 `profile.workspace_path`
- [ ] 假环境：`timeout_sec=7` 时运行那一步的超时是 7；不给时是题目的 `verifier_timeout_sec`
- [ ] `unsupported` 非空的题：抛 `VerifierError`，信息里带着那些原因；假环境没有被调用任何操作
- [ ] `tests/test.sh` 不存在的题（把 `tests_dir` 指到别处）：抛 `VerifierError`，信息里有那个路径；假环境没有被调用
- [ ] 假环境让清除那一步返回退出码 1：抛 `VerifierError`，信息里有 stderr 的内容；之后没有上传和运行
- [ ] 环境抛出的 `EnvironmentError` 原样到达调用方（例如上传的时候）
- [ ] `from trackday.verify import Verdict, VerifierError, VerifierFailure, verify` 能执行，`verify` 有文档字符串

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/verify`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`
- [ ] Manual: 用一个放在仓库外的脚本对合成题调用 `verify`，打印 `Verdict` 和 `verifier_dir` 里的文件清单，与期望对照

**Dependencies:** Task 2、Task 3

**Files likely touched:**
- `src/trackday/verify/verifier.py`
- `src/trackday/verify/__init__.py`
- `tests/verify/test_verifier.py`

**Estimated scope:** M

### Task 5: 没有有效读数的情况

**Description:** 让每一种「没有有效读数」都走一遍完整流程。用真环境，每个用例只差一处。重点是超时之后不留进程，以及 agent 预先写好的 reward 文件被清掉。

**要点**（都在 `tests/verify/test_verifier.py`，题目用 `make_task` 现场造）

- 旧文件：先往环境的判定目录里放一个内容为 `1` 的 `reward.txt` 和一个 `reward.json`，题目的脚本什么都不写。
- 超时：脚本先 `echo` 一行，再派生两个 `sleep 60`，自己也 `sleep 60`；`timeout_sec=1`。
- 退出码：脚本写 1 之后 `exit 3`。
- 两个文件：脚本往 `reward.txt` 写 0，往 `reward.json` 写 `{"reward": 1}`。
- 空文件、坏值各留一条走完整流程。完整的表在 Task 2。
- 重复判定：同一个环境连续判定两次。

**Acceptance criteria:**
- [ ] 旧文件：结果是 `MISSING_REWARD`；取回的目录和环境里的判定目录里都没有 `reward.txt`、`reward.json`
- [ ] 超时：`verify` 在 10 秒之内返回 `TIMEOUT`，`returncode` 是 `None`，`reason` 里有「1」；`test-stdout.txt` 里有超时前写出的那一行；随后 `sleep` 的数量回到基线（最多等 5 秒）
- [ ] 退出码：`passed` 为真，`returncode == 3`
- [ ] 两个文件：`rewards == {"reward": 1.0}`，`source == "reward.json"`
- [ ] 空文件得 `EMPTY_REWARD`，`abc` 得 `BAD_REWARD`，两者的 `reason` 里都有 `reward.txt`
- [ ] 重复判定：第二次不抛异常，结果与第一次相同
- [ ] 以上每一种没有有效读数的情况：`rewards` 和 `reward` 是 `None`，`passed` 为假

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/verify`
- [ ] Manual: 跑完之后按进程名查一次，系统里 `sleep` 的数量与跑之前相同

**Dependencies:** Task 4

**Files likely touched:**
- `tests/verify/test_verifier.py`
- `src/trackday/verify/verifier.py`、`src/trackday/verify/reward.py`（只在测试暴露出问题时改）

**Estimated scope:** M

### 检查点 2：合成题走通

- [ ] 合成题未解时 reward 0，套用答案后 reward 1；测试输出落在 `verifier_dir/test-stdout.txt`
- [ ] 预先放好的旧 reward 文件被清掉；超时之后系统里没有残留的 `sleep`
- [ ] 假环境下，清除在上传之前、上传在运行之前、运行在取回之前；超时的来源有测试

自动化项，通过后接着做 Task 6。

## 阶段 3：真题与收尾

### Task 6: 真题联调

**Description:** 对三道人工看过脚本的 HumanEvalFix 题目各走一遍「判定、套用标准答案、再判定」。需要联网，默认不跑。

**要点**

- `tests/verify/test_network_real_task.py`，标 `network`。题目取到临时缓存里，做法同 `tests/environment/test_network_real_task.py`；venv 用 `real_venv`。第一次 `verify` 之后上传 `solution/`、运行 `solve.sh`，再 `verify` 一次。
- 只用 trackday 自己的代码，不用探针。不碰用户真实的缓存。

**Acceptance criteria:**
- [ ] python-107、python-0、python-163：第一次 `rewards == {"reward": 0.0}`、`failure` 是 `None`；第二次 `rewards == {"reward": 1.0}`、`passed` 为真
- [ ] 每次判定不超过 5 秒；`verifier_dir/test-stdout.txt` 里有 pytest 的输出

**Verification:**
- [ ] Tests pass: `python -m pytest -q -m network tests/verify/test_network_real_task.py`
- [ ] 不联网的测试不受影响：`python -m pytest -q` 默认不收集它们，数量不变

**Dependencies:** Task 4

**Files likely touched:**
- `tests/verify/test_network_real_task.py`

**Estimated scope:** S

### Task 7: 核对成功标准，更新 README

**Description:** 逐条核对 spec 的 11 条成功标准，把证据记在本文末尾的核对记录里。README 的状态行加上 `verify`。

**要点**

- 每条标准写明由哪个测试或哪次手动验证证明，数值照实记录。
- README 的状态行：完成了 `tasks`、`environment`、`verify` 三个模块，后两个目前只有库。「运行 agent 还没有实现，现在还不能跑评测」这句保留。
- 在一个全新的克隆和全新的 venv 里跑一遍不联网的测试，做法同 environment 的收尾。这样新加的夹具文件被检出成 CRLF 时也能发现。

**Acceptance criteria:**
- [ ] 11 条成功标准逐条有证据，写在核对记录里
- [ ] README 的状态行属实
- [ ] `python -m pytest -q`、`python -m pytest -q -m network`、ruff 全部通过，数字记在进度记录里
- [ ] 全新的克隆加全新的 venv 里，不联网的测试结果相同

**Verification:**
- [ ] Tests pass: `python -m pytest -q && python -m pytest -q -m network`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`
- [ ] Manual: 全新克隆里的那次运行

**Dependencies:** Task 5、Task 6

**Files likely touched:**
- `tasks/todo-verify.md`
- `README.md`

**Estimated scope:** S

### 检查点 3：完成

- [ ] spec 的 11 条成功标准逐条有验证记录
- [ ] 全部做完之后把 `verify-module` 合并到 `main`（只合并、不推送），然后暂停，等你审阅和安排

## 成功标准核对表

spec 的 11 条成功标准，2026-12-22 逐条核对的结果。没有写文件名的测试都在 `tests/verify/test_verifier.py`。

| # | spec 的成功标准 | 由谁验证 | 结果 |
|---|---|---|---|
| 1 | 未解的合成题：reward 0.0，不是故障 | Task 4 | 通过。`test_an_unsolved_task_fails_with_a_real_zero`：0.0，不通过，`failure` 是 `None` |
| 2 | 套用答案后：`{"reward": 1.0}`，通过，输出落盘 | Task 4 | 通过。`test_a_solved_task_passes`、`test_the_test_output_and_the_reward_file_are_kept_as_written`。仓库外的脚本手动调用：`verifier_dir` 里有 `reward.txt` 和 `test-stdout.txt` |
| 3 | 预先放好的旧 reward 被清掉，结果是没有 reward 文件 | Task 5 | 通过。`test_a_stale_reward_file_written_beforehand_is_removed`；变异检查见上面的实现记录 |
| 4 | 超时的脚本：10 秒内返回，没有残留的 `sleep` | Task 5 | 通过。`test_a_timed_out_test_script_leaves_no_process_behind`。单独跑这条测试，跑前跑后系统里 `sleep` 都是 0 个 |
| 5 | 读数的各种取值：空文件、坏值、正常值、多维 | Task 2、Task 5 | 通过。`tests/verify/test_reward.py` 的 34 个用例覆盖了清单里列的每一个取值；`test_an_empty_or_unreadable_reward_file_through_the_whole_flow` 走完整流程 |
| 6 | 两个文件都在时读 `reward.json` | Task 2、Task 5 | 通过。`test_reward_json_wins_when_both_files_exist`、`test_reward_json_wins_when_the_script_writes_both_files` |
| 7 | 脚本以 3 退出但写了 1：通过，`returncode == 3` | Task 5 | 通过。`test_the_exit_code_of_the_test_script_is_recorded_but_ignored` |
| 8 | `tests` 只在调用 `verify` 之后出现 | Task 4 | 通过。`test_hidden_tests_appear_only_when_verifying` |
| 9 | 不支持的题抛 `VerifierError`，不碰环境 | Task 4 | 通过。`test_an_unsupported_task_is_refused_before_touching_the_environment`：假环境的调用记录是空的 |
| 10 | 真题先 0 后 1，一次不超过 5 秒 | Task 6 | 通过。三道题各自先 0.0 后 1.0，一次判定 0.62 到 0.82 秒 |
| 11 | 不联网的测试与 ruff 全绿 | 每个任务、Task 7 | 通过。不联网 287 个通过、5 个跳过；联网 14 个通过；ruff 83 个文件。全新克隆加全新 venv 里相同 |
