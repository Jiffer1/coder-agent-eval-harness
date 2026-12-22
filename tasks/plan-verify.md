# Implementation Plan: trackday — verify 模块

Source spec: `spec/SPEC-verify.md`（已批准）

状态：已批准（2026-12-22）。写于 2026-12-22。

任务清单在下一阶段写进 `tasks/todo-verify.md`。此前各模块的计划和清单（`tasks/plan.md`、`tasks/todo.md`、`tasks/plan-environment.md`、`tasks/todo-environment.md`）原样保留。

## 概述

这次交付 `verify` 模块：在 agent 阶段结束之后，把题目的隐藏测试放进环境，运行 `tests/test.sh`，按 Harbor 的契约读出 reward，返回一个判定结果。做完之后，上层模块用一次函数调用就能知道一道题过没过，并且拿得到测试脚本的全部输出和 reward 文件。

模块很小，分三个阶段：先做不碰环境的两件事（`tasks` 的一条新规则、读数规则）；再把五步流程拼起来，用合成题走通，包括没有有效读数的各种情况；最后用真题联调并逐条核对成功标准。

## 计划阶段验证过的事实

spec 阶段核实的事实见 `spec/SPEC-verify.md`。下面是写这份计划之前补测的几条。

| 事实 | 怎么验证的 |
|---|---|
| `float(" 1\r\n")` 得 1.0，所以 Windows 上带 CR 的 reward 文件不影响读数。`float("1_0")` 得 10.0，全角数字也能解析，Harbor 同样接受，不作特殊处理。开头带 BOM 的 `"1"` 报 `ValueError`，按坏文件处理 | 在解释器里逐个运行 |
| `json.loads` 接受 `NaN`、`Infinity`、`1e400`，结果都是非有限数，用 `math.isfinite` 能拦住。400 位的整数是 `int`，转成 float 时抛 `OverflowError`，要单独接住 | 同上 |
| JSON 的 `true` 在 Python 里是 `int` 的子类，`float(True)` 得 1.0。Harbor 就是这样接受的 | 同上 |
| `tests/environment/conftest.py` 里的夹具对 `tests/verify/` 不可见：pytest 的 conftest 只对它所在的目录及子目录生效 | pytest 的规则；`tests/` 下没有 `__init__.py`，各测试目录互不导入 |
| `parse_task(task_dir, profile=…)` 解析本地目录不联网，仓库里的合成题 `tests/fixtures/local-task` 可以直接拿来当「不通过」的用例，套用它的 `solution/solve.sh` 之后是「通过」的用例 | 读 `harbor_task.py` 的签名；`tests/environment/test_local.py` 已经这样用过 |

## 架构决策

1. **两个源文件，职责分开**。`reward.py` 是读数：Harbor 的 reward 契约全在这里，只接收文本和宿主机上的一个目录，不起进程、不碰环境。`verifier.py` 是流程：检查前提、清除、上传、运行、取回，只调用 `Environment` 的操作。读数规则是这个模块里最容易出错、也最需要逐条对照 Harbor 的部分，单独放一个文件，测起来不需要环境。
2. **读数的入口是一个函数**：`read_verdict(verifier_dir, run, timeout_sec)`，由一次运行的 `ExecResult` 和取回的判定目录得出 `Verdict`。超时在这里判断（`run.timed_out` 为真就不读文件）。这样读数的全部规则，包括超时，都能在不启动任何进程的情况下测全。
3. **结果类型放在读数那一边**。`Verdict`、`VerifierFailure` 定义在 `reward.py`；`VerifierError`、`verify` 定义在 `verifier.py`；`__init__.py` 只导出这四个名字。
4. **没有有效读数用返回值表达，不用异常**。它是判定的一种结果（`Verdict.failure`），和 0 分的区别要留给报告用。异常只表示「判定这件事没做成」：前提不满足抛 `VerifierError`，环境出故障时 `EnvironmentError` 原样透传，不另包一层。
5. **两条命令都用 `exec` 直接启动环境的 shell**，形式是 `exec([info.shell, "--noprofile", "--norc", "-c", 字符串])`。字符串里的路径只来自 `localize`，再过一遍 `shlex.quote`。不用 `run_script`，因为输出要写进环境内的文件，而它的 `stdout` 参数要的是宿主机路径。
6. **`verify` 经手的宿主机路径只有三个**：`task.tests_dir`（上传的来源）、`task.path`（前提检查）、`verifier_dir`（取回的目标）。其余一律是环境内路径。
7. **测试策略**：
    - 读数规则用表格驱动的单元测试，不碰环境。
    - 流程用真的本机环境和合成题，每个用例只差一处。复用 environment 测试里会话级的 venv 夹具，不联网。
    - 调用顺序、超时的来源、前提失败时不碰环境，这三样用一个记录调用的假环境来测。
    - 「进程都死了」按进程名向系统查询，做法和 environment 的测试相同。
    - 真题联调标 `network`，只执行人工逐行看过脚本的三道题。
8. **通用的测试夹具上移**。`tests/environment/conftest.py` 里与模块无关的夹具挪到 `tests/conftest.py`：`make_profile`、`base_interpreter`、`bare_venv`、`real_venv`、`shell`、`sleep_count`、`sleep_baseline`、`wait_for_sleep`。一个测试会话仍然只建一次 venv。environment 专用的（现场打包的 wheel、`demo_venv`、`reward_of`）留在原处。

## 任务清单

每个任务控制在 1 到 5 个文件。验收条件、验证步骤和涉及文件在下一阶段（Tasks）写进 `tasks/todo-verify.md`。

### 阶段 1：规则与读数（不碰环境）

- [ ] Task 1：`[verifier.env]` 非空的题标为不支持，并改正默认超时那条注释。`tasks/harbor_task.py`、`tests/tasks/test_harbor_task.py`
- [ ] Task 2：读数。`verify/reward.py`、`verify/__init__.py`、`tests/verify/test_reward.py`

### 检查点 1：读数规则

- [ ] 不联网的测试与 ruff 全绿，`tasks` 和 `environment` 的测试没有回归
- [ ] spec「读数」一节的每一行都有正例和反例

### 阶段 2：流程

- [ ] Task 3：测试夹具。通用的上移到 `tests/conftest.py`；`tests/verify/conftest.py` 里加现场造合成题的夹具
- [ ] Task 4：五步流程。前提检查、清除、上传、运行、取回、读数；「通过」和「不通过」两种结果。`verify/verifier.py`、`tests/verify/test_verifier.py`
- [ ] Task 5：没有有效读数的情况走完整条流程：超时与进程、缺文件、旧文件被清掉、退出码不作数、两个文件都在。`tests/verify/test_verifier.py`

### 检查点 2：合成题走通

- [ ] 合成题未解时 reward 0，套用答案后 reward 1；测试输出落在 `verifier_dir/test-stdout.txt`
- [ ] 预先放好的旧 reward 文件被清掉；超时之后系统里没有残留的 `sleep`
- [ ] 假环境下，清除在上传之前、上传在运行之前、运行在取回之前；超时的来源有测试

### 阶段 3：真题与收尾

- [ ] Task 6：真题联调测试（`-m network`），三道题各自先 0 后 1
- [ ] Task 7：逐条核对 spec 的 11 条成功标准并留下记录；README 的状态行加上 `verify`

### 检查点 3：完成

- [ ] spec 的 11 条成功标准逐条有验证记录
- [ ] 审阅后进入下一个模块（`agent`）

## 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| `-c` 后面的命令字符串被 Git Bash 改写路径，脚本找不到 | 高 | 已实测走得通：合成题和真题的脚本都跑了，输出文件落在预期的位置。测试断言的是运行结果（reward、输出文件），不是命令文本 |
| 判定目录里留下 agent 预先写好的 reward 文件 | 高 | 清除是流程的第二步，在上传和运行之前；有一条测试预先放好内容为 1 的 `reward.txt`，期望结果是「没有 reward 文件」 |
| 读数规则和 Harbor 有出入，两边结果不可比 | 中 | 读数表逐行对照 Harbor 的 `verifier.py`，每行有正例和反例；`reward.json` 优先于 `reward.txt` 有测试 |
| Windows 上测试输出文件是 CRLF，按字节比较会失败 | 中 | 读 reward 时去掉首尾空白；对输出文件只断言「包含某段文字」 |
| 超大的整数 reward 转 float 溢出 | 低 | 接住 `OverflowError`，按坏文件处理；有用例 |
| 测试脚本在超时前写好了 reward，但进程没有退出 | 低 | 按超时处理，与 Harbor 一致；记为已知行为 |
| 同一个环境里判定两次，`tests/` 里留着上一次的文件 | 低 | 上传是合并覆盖，spec 已写明；V1 没有重复判定的场景，不处理 |
| 假环境和真环境的行为不一致，顺序测试通过但真跑出错 | 中 | 两种都测：假环境只查顺序和参数，结果一律用真环境测 |
| 真题联调依赖网络和 PyPI | 低 | 标 `network`，默认不跑；题目和 venv 的缓存都用临时目录 |
| 夹具上移影响 environment 的测试 | 低 | 上移之后先跑一遍全部既有测试，再开始写 verify 的流程 |

## 并行机会

- Task 1、Task 2、Task 3 互不依赖，可以并行。
- Task 4 依赖 Task 2 和 Task 3；Task 5 依赖 Task 4；Task 6 依赖 Task 4；Task 7 最后做。

## 完成标准

每个任务都要同时满足自己的验收条件和下面这份固定标准，缺一样不算完成。

**每个任务**

- 新行为有测试，且测试在没有这个改动时失败、有它时通过。
- 行为在运行时验证过，不只是测试通过；错误路径也有覆盖。
- 既有测试不回归；ruff 的检查与格式检查都通过。
- 没有留下调试输出、被注释掉的代码或与任务无关的改动。

**每个阶段结束**

- 新增的公共接口有文档字符串，与 spec 的「公共接口」一节一致。
- 题目目录始终只读。清除只删两个 reward 文件；测试输出和 reward 文件原样保存。
- 库代码不打印任何东西。

## 待定问题

已确认（2026-12-22，你的原话「批准」）。下面两件事按既有约定办，写在这里备查：

1. **分支**：计划批准后，从 `environment-module` 分出 `verify-module`，spec、计划和任务清单一起提交到这个分支上。之后的提交按 2026-12-21 的授权，每个任务验证通过后提交一次，只提交、不推送。
2. **README**：状态行从「完成了 `tasks` 和 `environment` 两个模块」改成三个模块，并注明 `verify` 目前只有库。其余不动。
