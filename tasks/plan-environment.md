# Implementation Plan: trackday — environment 模块

Source spec: `spec/SPEC-environment.md`（已批准）

状态：已批准（2026-12-21）。写于 2026-12-21。

任务清单在下一阶段写进 `tasks/todo-environment.md`。`tasks` 模块的计划和清单（`tasks/plan.md`、`tasks/todo.md`）原样保留，之后每个模块各用带模块名的文件。

## 概述

这次交付 `environment` 模块：定义「执行环境」的契约，并在本机上实现它。做完之后，上层模块可以在一个试验目录里上传文件、运行命令和脚本、在超时后干净地终止进程、下载结果，全程只用环境内的路径，不需要知道背后是本机。

按纵向切片分四个阶段：先定契约、把风险最高的路径改写做成独立模块；再做 shell、解释器、venv、进程这四样本机能力；然后把它们拼成完整的 `Environment`，用合成题目走通；最后用真题联调并逐条核对成功标准。

## 计划阶段验证过的事实

spec 阶段核实的事实见 `spec/SPEC-environment.md`。下面是写这份计划之前补测的几条，架构决策都建立在它们之上。

| 事实 | 怎么验证的 |
|---|---|
| 用 Job Object（`KILL_ON_JOB_CLOSE`）终止进程树：4 个 `sleep.exe` 全部终止。`taskkill /PID /T /F` 执行后还剩 3 个 | 两种方式各跑一次同一个会派生进程的脚本，按进程名向系统查询 |
| 进程启动后 0.03 毫秒就加入了 Job；脚本派生出的进程最早在约 137 毫秒后被观察到（这个数含轮询和查询的延迟，是上限） | 同上 |
| Git Bash 里的 pid 和 Windows 的 pid 不是一回事：同一个 `sleep`，bash 报告 1138，系统里是 1472 | `bash -c 'sleep 40 & echo $!'`，同时用 `tasklist` 查 |
| `.cmd` 用完整路径可以直接作为进程启动，带空格的参数完好 | `hello.cmd "a b" c`，退出码和输出都正确 |
| venv 的 `Scripts` 里自带 `pip.exe`、`pip3.exe`，没有 `python3.exe`。把 `python.exe` 复制成 `python3.exe` 之后，它的 `sys.prefix` 指向 venv | 新建一个 venv，复制后再运行 |
| 手写的最小 wheel 能离线安装（`--no-index --find-links`），用时 1.8 秒，并且能带出一个 `pytest.exe` | 现场打包一个 wheel 装进新 venv，重复安装不出错 |
| 换成 3.13.7 的 venv 之后，python-107、python-0、python-163 仍然是先 0 后 1 | `probe_local_run.py` 换一个 venv 再跑一遍 |

## 架构决策

1. **契约和实现分开**。`contract.py` 里只有类型和协议（`typing.Protocol`），不含行为。`local.py` 是目前唯一的实现。上层模块只从 `trackday/environment/__init__.py` 导入 `contract.py` 里的名字。
2. **`TrackdayError` 挪到 `trackday/errors.py`**。`tasks/model.py` 改成从那里导入并原名导出，现有的导入路径不变。`EnvironmentError` 定义在 `contract.py`。
3. **环境内路径和宿主机路径的换算只有一处**：`rewrite.py` 里的 `PathMap`。它保存试验目录和档位声明的几个环境内路径，提供三个能力：校验一个 `EnvPath` 并换成宿主机路径；改写一段文本（`localize` 用）；拷贝目录时改写其中的文本文件（`upload_dir` 用）。匹配边界、文本文件的判定、大小上限、`.sh` 的行尾转换都在这一个模块里，是纯函数。
4. **子进程的输出一律写文件，不用管道**。`exec` 的 `stdout`、`stderr` 给了路径，就把打开的文件句柄直接交给子进程；没给就用临时文件，结束后读回文本。理由有三个：没有管道就不会出现两边互相等待；超时被终止时已经产生的输出不会丢；孙进程继承了句柄也不会让等待卡住。读回时按 UTF-8 解码，解不了的字节用替换符。
5. **进程树用 Job Object 或进程组管理，留到 `stop` 才释放**。Windows 上每次启动进程都建一个 Job Object，`Popen` 返回后立刻把进程加进去，句柄留在环境对象里；POSIX 上每次启动都开一个新的进程组，进程组号同样留在环境对象里。超时的时候只终止那一次运行；`stop` 的时候全部终止。理由：agent 起的后台服务要活到 `stop`，容器里也是这样。不用 `taskkill /T`，实测它漏掉了四分之三。
6. **子进程的环境变量**是宿主机的环境，加上 `PYTHONUTF8=1`，PATH 最前面加上 venv 的可执行目录，最后叠加调用方给的 `env`。
7. **venv 缓存**放在 `python.py`。基础解释器优先用正在运行 trackday 的那一个（在 venv 里运行时，用 `sys.base_prefix` 标识它的基础解释器）；不满足档位要求时才去 PATH 和 `py` 启动器里找。缓存键、目录布局、`ready.json`、临时目录改名、失败换候选，都按 spec 的「venv」一节。
8. **shell 从 git 的位置推出来**，顺序按 spec 的「shell 探测」一节。每次探测的结果在同一个进程里记住，不在一次运行里反复起进程去问。
9. **`run_script` 执行的是环境内已经存在的脚本**，也就是先 `upload_dir` 再 `run_script`。这样脚本一定经过了路径改写和行尾转换，`environment` 自己不去读题目目录。
10. **测试策略**：
    - 路径改写、shell 和解释器的选择规则，用构造出来的目录和假 PATH 测，不依赖开发机上装了什么。
    - venv、进程、脚本在本机上真跑。venv 用当前运行测试的解释器建，整个测试会话复用一个；装依赖用测试里现场打包的 wheel，不联网。
    - 「进程都死了」按进程名向系统查询（Windows 用 `tasklist`，其他系统用 `pgrep`），因为 Git Bash 报告的 pid 和 Windows 的不是一回事。
    - 真题联调标 `network`，只执行人工逐行看过的题目（python-107、python-0、python-163）的脚本。

## 任务清单

每个任务控制在 1 到 5 个文件。验收条件、验证步骤和涉及文件在下一阶段（Tasks）写进 `tasks/todo-environment.md`。

### 阶段 1：契约与路径改写

- [ ] Task 1：契约与异常基类。`errors.py`、`environment/contract.py`、`environment/__init__.py`；`tasks/model.py` 改为转导出
- [ ] Task 2：路径改写。`environment/rewrite.py`

### 检查点 1：基础件

- [ ] `python -m pytest -q` 与 ruff 全绿，`tasks` 模块的测试没有回归
- [ ] 路径改写的边界、二进制文件、行尾转换都有测试

### 阶段 2：本机的四样能力

- [ ] Task 3：shell 探测。`environment/shell.py`
- [ ] Task 4：基础解释器的选择。`environment/python.py` 的 `find_python`
- [ ] Task 5：venv 缓存。`environment/python.py` 的其余部分
- [ ] Task 6：进程启动、超时与进程树。`environment/process.py`

### 检查点 2：能起进程

- [ ] 不联网的测试全绿；`-m network` 里真实安装 pytest 和 numpy 的测试通过
- [ ] 超时之后进程树里没有存活的进程，系统里没有残留的 `sleep`

### 阶段 3：拼成 Environment

- [ ] Task 7：生命周期与文件。`environment/local.py` 的 `open_local`、`start`、`stop`、`upload_dir`、`download_dir`、`localize`、`info`
- [ ] Task 8：运行命令和脚本。`environment/local.py` 的 `exec`、`run_script`

### 检查点 3：合成题目走通

- [ ] 在一个临时试验目录里：上传工作目录和测试，`run_script` 把 reward 写进 `/logs/verifier`，`download_dir` 取回
- [ ] `exec` 里的 `python` 和 `pytest` 都解析到 venv

### 阶段 4：真题与收尾

- [ ] Task 9：真题联调测试（`-m network`），三道题各自先 0 后 1
- [ ] Task 10：逐条核对 spec 的 10 条成功标准并留下记录

### 检查点 4：完成

- [ ] spec 的 10 条成功标准逐条有验证记录
- [ ] 审阅后准备进入下一个模块

## 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| 路径改写误伤：把不该改的字符串改了，或者漏改 | 高 | 匹配规则只认两个边界条件，边界情况逐条有测试；没声明的环境内路径不改写，记为已知局限 |
| 首次建 venv 要联网装依赖，网络慢或失败 | 中 | 缓存之后不再联网；失败时带上 pip 输出的末尾并换下一个候选解释器；预算 90 秒 |
| 两个进程同时建同一个 venv | 中 | 在临时目录里建，成功后改名；改名失败说明别人已建好 |
| 进程在加入 Job 之前就派生了子进程 | 低 | 实测加入用 0.03 毫秒，派生至少在上百毫秒之后；记为已知局限，出现再改成挂起启动 |
| POSIX 上进程自己脱离进程组 | 低 | 记为已知局限；MVP 的开发机是 Windows |
| 开发机的系统 git 配置会把 `.sh` 夹具检出成 CRLF | 中 | 上传 `.sh` 时把 CRLF 换成 LF，有按字节断言的测试 |
| PATH 上 Anaconda 的 `pytest` 抢在 venv 前面 | 中 | venv 的目录放在 PATH 最前面；有 `command -v pytest` 的测试 |
| 输出里的编码问题 | 中 | 子进程设 `PYTHONUTF8=1`；读回时按 UTF-8 解码并用替换符；查询系统进程列表时按 OEM 编码解码 |
| Windows 上路径超过 260 个字符 | 中 | 试验目录由上层指定，文档里建议放在浅的位置；专门的处理列为延后项 |
| 每个测试会话都要建一次 venv（5 到 7 秒） | 低 | 整个会话复用一个 |
| 外部候选解释器是 conda 的，建出的 venv 缺 DLL | 低 | 只有当前解释器不满足档位要求时才会用到外部候选；建不好就换下一个 |

## 并行机会

- Task 2 与 Task 3 互不依赖，可以并行。
- Task 4 与 Task 6 互不依赖，可以并行。
- Task 5 依赖 Task 4；Task 7 依赖 Task 2 到 Task 5；Task 8 依赖 Task 6 和 Task 7。

## 完成标准

每个任务都要同时满足自己的验收条件和下面这份固定标准，缺一样不算完成。

**每个任务**

- 新行为有测试，且测试在没有这个改动时失败、有它时通过。
- 行为在运行时验证过，不只是测试通过；错误路径也有覆盖。
- 既有测试不回归；ruff 的检查与格式检查都通过。
- 没有留下调试输出、被注释掉的代码或与任务无关的改动。

**每个阶段结束**

- 新增的公共接口有文档字符串，与 `contract.py` 一致。
- 题目目录始终只读；改写和行尾转换只发生在试验目录里的副本上；上传时不跟随逃出目录的符号链接。

## 待定问题

已确认（2026-12-21，你的原话「计划批准，可以每次提交，完成MVP后一并推送，合并到主线。继续」）：

1. **提交授权**：每个任务验证通过后提交一次，只提交、不推送。推送和合并到 `main` 留到整个 MVP 完成之后一并做。
2. **文件名**：计划和清单用 `tasks/plan-environment.md` 和 `tasks/todo-environment.md`。
3. 没有其他阻塞项。
