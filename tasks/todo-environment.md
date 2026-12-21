# 任务清单：trackday — environment 模块

Source spec: `spec/SPEC-environment.md`
Source plan: `tasks/plan-environment.md`

状态：已批准（2026-12-21）。10 个任务已全部实现，检查点 4 已通过（2026-12-22 用户审阅后同意继续）。

## 进度与实现记录

更新于 2026-12-21。

**进度**：Task 1 到 10 完成；检查点 1 到 4 通过。spec 的 10 条成功标准全部通过，证据见文末的核对记录。测试 223 个通过、5 个跳过（4 个是符号链接相关的测试，本机没有创建符号链接的权限；1 个只在 POSIX 上有意义），另有 11 个联网测试默认不跑、显式指定时全部通过；ruff 的检查与格式检查通过。不联网的测试整个跑一遍约 37 秒，其中三次真实建 venv 约 20 秒。

**实现中发现、与下文写法不同的地方**：

- Task 2：Windows 上的目录连接点（junction）和指向目录的符号链接同样处理，一律报错。它不需要特权就能建，作用相同。这样「指向目录的链接被拒绝」在本机有一条能真跑的测试。指向文件的符号链接的三条测试在本机因权限被跳过，那一段逻辑没有被实际执行过。
- Task 2：测试夹具里带换行的文件按字节写出，或者给 `write_text` 传 `newline="\n"`。Windows 上 `write_text` 默认会把 `\n` 写成 `\r\n`。
- Task 5：建完之后先看一眼正式位置，发现别的进程已经抢先建好，就直接用对方的，不再去读自己那份的依赖版本。这条是「竞争中输掉」的测试暴露出来的。
- Task 6：Windows 上给 `.cmd` 传带空格的参数时，Python 会给它加上引号，批处理里要用 `%~1` 才能取到去掉引号的值。参数本身是完好的。计划里那张事实表我原来写成「输出正确」，其实探针的输出就是带引号的，是我转述时漏了。这一点对 `agent` 模块也有用：不要靠命令行参数给 `.cmd` 传含空格或特殊字符的长文本。
- Task 8：合成题目 `tests/fixtures/local-task/` 自带的 `tests/test_outputs.py` 文件名符合 pytest 的默认规则，会被当成我们的测试收集进来。所以 `tests/conftest.py` 里加了 `collect_ignore = ["fixtures"]`，夹具目录一律不收集。
- Task 5、Task 8：装了 `tinydemo` 的 venv 整个会话只建一次（夹具 `demo_venv`），「装依赖」的测试和运行脚本的环境测试共用它，省掉一次建 venv 的时间。
- Task 9：真题联调抓到 Task 5 的一个 bug，单独提交 `c5e3d17` 修复。venv 是先在临时目录里建好、再改名到正式位置的，而 pip 生成的启动器（`pytest.exe`、`pip.exe` 这些）把安装时 `python.exe` 的绝对路径写死在文件里。改名之后 `pytest` 一运行就退出，什么都不打印，所以套用标准答案之后 reward 仍然是 0。现在改名之后会把可执行目录下各文件里的旧路径换成新路径。离线测试之前没抓到，是因为只检查了 `pytest.exe` 存不存在；已经补上两个真的运行启动器的测试。教训：对生成出来的可执行文件，测试必须真的运行它。
- Task 9：三道真题用 trackday 自己的代码跑，一次判定 0.46 到 0.73 秒，套用标准答案 0.06 到 0.08 秒；第一次建 venv（含装 pytest 和 numpy）23.7 秒。
- Task 10：清单里写的是 README 不改，但 README 原来写着「目前完成的是 `tasks` 模块」，已经不准了，所以把这一句改成「完成了 `tasks` 和 `environment` 两个模块」。其余没有动。
- Task 10：用户确认后（2026-12-22）给 spec 的「venv」一节补了一句：改名之后把可执行目录下各文件里写死的临时路径换成正式路径。也就是 `c5e3d17` 修复的那一步。

## 约定

**命令**（在仓库根目录执行，`python` 指 `.venv/Scripts/python`）

```
python -m pytest -q                          # 不联网的测试
python -m pytest -q -m network               # 真实安装依赖与真题联调，需要联网
python -m ruff check . && python -m ruff format --check .
```

**完成的含义**：一个任务要同时满足它自己的验收条件和 `tasks/plan-environment.md` 里的「完成标准」。行为在运行时验证过才算完成，只有测试通过不算。

**提交与分支**：用户已授权（2026-12-21）每个任务验证通过后提交一次，只提交、不推送。本模块在分支 `environment-module` 上开发，它是从 `tasks-module` 分出来的。推送和合并到 `main` 留到整个 MVP 完成之后一并做。

**测试约定**

- 新增的测试放在 `tests/environment/`，文件名与被测模块对应。本模块共用的夹具放在 `tests/environment/conftest.py`。`tests/conftest.py` 里已有的 `profile` 夹具（档位的本机运行信息）可以直接用。
- 规则类的东西（路径改写、shell 与解释器的选择）用构造出来的目录和假 PATH 测。需要替换外部动作的地方（验证 bash、向解释器要版本、建 venv）留成可以注入的参数。
- venv、进程、脚本在本机上真跑。整个测试会话只建一个不带依赖的 venv，约 5 到 7 秒。需要依赖的测试用现场打包的 wheel 离线安装。
- 「进程都死了」按进程名向系统查询：Windows 用 `tasklist`，其他系统用 `pgrep`。查询结果按系统的 OEM 编码解码，因为 Git Bash 报告的 pid 和 Windows 的不是一回事。
- 真实安装 pytest 和 numpy、执行真题脚本的测试标 `network`，默认不跑。真题只用 python-107、python-0、python-163 三道，它们的每个文件都逐行看过。
- 找不到可用的 bash 时，依赖 bash 的测试跳过并写明原因。
- 行尾一律在 Python 里按字节断言。

## 与 spec 的出入

实现时按下面三条做。它们都是对 spec 的澄清，不是改需求，用户已于 2026-12-21 确认：

1. **`start()` 幂等**。已经启动的环境再调用一次 `start()` 什么都不做。`stop()` 可以重复调用；`stop()` 之后再调用任何操作抛 `EnvironmentError`。
2. **改写时的「文本文件」指能用 UTF-8 解码的文件**。解不了码的文件（包括用别的编码保存的纯文本）按字节原样拷贝，不改写。
3. **指向目录的符号链接一律 `EnvironmentError`**，不管它指向目录内还是目录外。spec 里说的「目录内的符号链接按普通文件复制」指的是文件。

## 基准值

以下数值由今天的实测得出，写进测试或手动验证时对照：

- 建一个不带依赖的 venv 用 5 到 7 秒；装 pytest 和 numpy 约 20 秒；离线装一个手写的小 wheel 约 2 秒。
- 一道 HumanEvalFix 题在本机判定一次约 0.5 秒（venv 已经缓存）。
- 进程启动后 0.03 毫秒就加入了 Job Object。
- 真题的期望结果：python-107、python-0、python-163 在套用标准答案之前 reward 为 0，之后为 1。
- 开发机上 `find_shell()` 应该返回 `D:\Git\bin\bash.exe`；`find_python("3.12")` 应该返回 `.venv` 的基础解释器 `D:\Python\python.exe`（3.13.7）。

## 阶段 1：契约与路径改写

### Task 1: 契约与异常基类

**Description:** 定义 `environment` 模块对外的契约，并把异常基类挪到顶层。只有类型定义，没有行为。

**要点**

- `errors.py`：`TrackdayError` 原样挪过来（带可选的 `path` 和 `field`，文本的格式不变）。`tasks/model.py` 改成从 `trackday.errors` 导入它，`tasks/__init__.py` 的导出不变。
- `environment/contract.py`：`EnvPath`、`ExecResult`、`EnvironmentInfo`、`Environment`（用 `typing.Protocol`，标上 `runtime_checkable`）、`EnvironmentError`。字段和方法签名按 spec 的「公共接口」一节。
- `environment/__init__.py`：用 `__all__` 导出契约里的名字。`open_local`、`find_shell`、`find_python` 在各自的任务里加入导出。

**Acceptance criteria:**
- [ ] `from trackday.errors import TrackdayError` 和 `from trackday.tasks.model import TrackdayError` 得到的是同一个类；`tasks` 模块现有的测试一行不改，全部通过
- [ ] `EnvironmentError("出错了", path=p, field="env_path")` 是 `TrackdayError` 的子类，文本里同时有路径和字段名
- [ ] `ExecResult`、`EnvironmentInfo` 不可修改：对实例赋值抛出 `FrozenInstanceError`
- [ ] 一个把契约的方法都实现全的类，它的实例满足 `isinstance(对象, Environment)`；缺少 `localize` 的类不满足
- [ ] `from trackday.environment import EnvPath, ExecResult, EnvironmentInfo, Environment, EnvironmentError` 这一行能执行

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_contract.py`
- [ ] 既有测试不回归: `python -m pytest -q`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** 无

**Files likely touched:**
- `src/trackday/errors.py`
- `src/trackday/tasks/model.py`
- `src/trackday/environment/__init__.py`
- `src/trackday/environment/contract.py`
- `tests/environment/test_contract.py`

**Estimated scope:** S

### Task 2: 路径改写

**Description:** 实现「环境内路径」和「宿主机路径」之间的换算、文本改写，以及带改写的目录拷贝。这是本模块风险最高的一块，做成不碰全局状态的类，单独测透。

**要点**

- `rewrite.py`：
  - `check_trial_dir(trial_dir) -> Path`：必须是绝对路径；整个路径只含 ASCII 的字母、数字和 `/ \ : _ - . +`。不满足就抛 `EnvironmentError`，提示换一个不含空格或特殊字符的位置。
  - `PathMap(trial_dir, declared)`：`declared` 是档位声明的几个环境内路径。`host_path(env_path)` 做校验并返回宿主机路径；`rewrite(text)` 改写一段文本；`copy_tree(host_dir, env_path)` 拷贝目录。
  - 校验：环境内路径必须是绝对路径，按 POSIX 的规则规范化之后仍然在环境内，不能用 `..` 逃出去。
- 改写规则按 spec：几个路径有前缀关系时先替换长的；匹配的前一个字符不能是字母、数字、`_`、`.`、`/`、`-`，后一个字符不能是字母、数字、`_`、`.`、`-`；Windows 上替换成正斜杠的盘符路径。
- 拷贝规则按 spec：开头 8 KB 没有 `NUL`、不超过 8 MB、能用 UTF-8 解码的文件才改写；`.sh` 文件顺带把 CRLF 换成 LF；其余文件按字节拷贝。目标已经存在时合并，同名文件覆盖。
- 符号链接：指向目录的，或者指向目录外的，抛 `EnvironmentError`；指向目录内文件的，按普通文件复制。
- 嗅探长度和大小上限写成模块级的常量。测试用小的上限，不必真的造一个 8 MB 的文件。

**Acceptance criteria:**
- [ ] 对文本 `a "/workspace/Python__0.py" b /workspace c /workspace2 d ../workspace e file:///workspace f /logs/verifier/reward.txt g /logs h`，在声明了 `/workspace`、`/logs/verifier`、`/logs` 的映射下：第 1、2、7、8 处被替换，其余四处原样
- [ ] `/logs/verifier/reward.txt` 整段按长的那个路径替换，没有先被 `/logs` 替换掉一半
- [ ] Windows 上替换的结果形如 `C:/…/workspace/Python__0.py`：正斜杠，盘符开头
- [ ] 拷贝一个目录，里面有：含容器路径的 UTF-8 文本文件、开头带 `NUL` 的文件、超过大小上限的文件、GBK 编码的文本文件、CRLF 的 `.sh`、一层嵌套目录。结果：第一个被改写；第二、三、四个逐字节与源文件相同；`.sh` 变成 LF 并且路径被改写；嵌套的结构保留
- [ ] 目标目录里原有的、源目录里没有的文件，拷贝之后还在；同名的文件被覆盖
- [ ] `host_path("/workspace/../etc")` 和 `host_path("workspace")` 抛 `EnvironmentError`，文本里指出那个路径
- [ ] 试验目录含空格、含中文、是相对路径时，`check_trial_dir` 抛 `EnvironmentError`，文本里包含那个路径
- [ ] 上传的目录里有指向目录外的符号链接时抛 `EnvironmentError`（本机没有创建符号链接的权限时跳过这条测试）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_rewrite.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 1

**Files likely touched:**
- `src/trackday/environment/rewrite.py`
- `tests/environment/test_rewrite.py`

**Estimated scope:** M

### 检查点 1：基础件

- [ ] `python -m pytest -q` 与 ruff 全绿，`tasks` 模块的测试没有回归
- [ ] 路径改写的匹配边界、二进制文件、行尾转换都有测试

## 阶段 2：本机的四样能力

### Task 3: shell 探测

**Description:** 实现 `find_shell()`：找到本机可用的 POSIX shell，并且绕开 PATH 上那些 WSL 的启动器。

**要点**

- `shell.py`：`find_shell() -> Path`，结果在进程里记住，同一次运行不反复起进程去问。
- 顺序按 spec：Windows 上先用 `git --exec-path` 推出 Git 的安装根目录，取 `<根>/bin/bash.exe`；再找 PATH 上的 `bash`，跳过路径里含 `System32` 或 `WindowsApps` 的（不分大小写）；最后试 `C:\Program Files\Git\bin\bash.exe`。其他系统依次试 `/bin/bash` 和 PATH 上的 `bash`。
- 每个候选都要验证：运行 `bash --noprofile --norc -c "uname -s"`，超时 10 秒。Windows 上输出必须以 `MSYS`、`MINGW` 或 `CYGWIN` 开头；输出 `Linux` 的是 WSL，不能用。
- 「候选怎么产生」和「怎么验证」拆成可以注入参数的内部函数。测试用假的验证函数，不依赖开发机上装了什么。
- 都找不到时抛 `EnvironmentError`，Windows 上提示安装 Git for Windows。

**Acceptance criteria:**
- [ ] 候选依次是 `…/System32/bash.exe`、`…/Git/bin/bash.exe`，验证函数认为两个都可用：选中的是第二个
- [ ] 候选只有一个 `…/System32/bash.exe`：抛 `EnvironmentError`
- [ ] Windows 上验证函数对某个候选返回 `Linux`：这个候选被跳过
- [ ] `git --exec-path` 的输出是 `D:/Git/mingw64/libexec/git-core` 时，推出的候选是 `D:/Git/bin/bash.exe`；找不到 `git` 时跳过这一步，不报错
- [ ] 在开发机上运行 `find_shell()`，返回 `D:\Git\bin\bash.exe`，并且它真的能运行（手动验证并记录）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_shell.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 1

**Files likely touched:**
- `src/trackday/environment/shell.py`
- `src/trackday/environment/__init__.py`
- `tests/environment/test_shell.py`

**Estimated scope:** S

### Task 4: 基础解释器的选择

**Description:** 实现 `find_python(version)`：按 spec 里确认的规则，选出建 venv 用的基础解释器。

**要点**

- `python.py` 先只放 `find_python` 和它的辅助函数，venv 在 Task 5 加进同一个文件。
- 规则：先看正在运行 trackday 的解释器。主版本和档位要求相同、次要版本不低于要求的，直接用，不去找别的。在 venv 里运行时，用 `sys._base_executable` 作为基础解释器的路径。
- 不满足时才收集候选：PATH 上的 `python`、`python3`、`python3.N`；Windows 上再加 `py -0p` 登记的。路径里含 `WindowsApps` 的一律排除。
- 每个候选实际运行一次，取真实路径和版本（带 `-I` 运行，打印 JSON，超时 20 秒）。同一个真实路径只算一次，Windows 上比较时不分大小写。
- 在候选里选主版本相同、次要版本不低于要求的最低版本；并列时取先出现的。
- 档位里的版本只接受 `3` 或 `3.12` 两种写法。找不到时抛 `EnvironmentError`，列出找到的解释器和它们各自的版本。
- 「当前解释器」「候选列表」「向解释器要版本」都做成可以注入的参数，规则用假数据测。

**Acceptance criteria:**
- [ ] 当前是 3.13.7、要求 3.12：返回当前解释器的基础路径，没有向任何候选要过版本
- [ ] 当前是 3.11、要求 3.12，候选里有 3.11.9、3.12.7、3.13.2：返回 3.12.7 那一个
- [ ] 候选里有 `…/WindowsApps/python.exe`：它不在候选之列
- [ ] 候选的主版本和要求的不同（2.7、4.0），要求 3.12：不选它们
- [ ] 一个都没有时抛 `EnvironmentError`，文本里有 `3.12`，也有找到的每个解释器的路径和版本
- [ ] `py -0p` 的输出 ` -V:3.13 *        D:\Python\python.exe` 能解析出一个候选
- [ ] 版本写成 `three` 或 `3.12.7` 时抛 `EnvironmentError`
- [ ] 在开发机上运行 `find_python("3.12")`，返回 `.venv` 的基础解释器 `D:\Python\python.exe`（手动验证并记录）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_python.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 1

**Files likely touched:**
- `src/trackday/environment/python.py`
- `src/trackday/environment/__init__.py`
- `tests/environment/test_python.py`

**Estimated scope:** M

### Task 5: venv 缓存

**Description:** 实现 `ensure_venv`：按「基础解释器、Python 版本、依赖清单」缓存 venv。第一次建立时要联网，之后不再联网。

**要点**

- 加进 `python.py`。位置是 `<缓存根>/venv/py<实际版本>-<哈希前 12 位>`，缓存根沿用 `tasks` 模块的 `cache_root()`，`TRACKDAY_CACHE_DIR` 同样生效。目录名里写的是基础解释器的实际版本。
- 哈希的输入是基础解释器的真实路径（Windows 上不分大小写）、它的实际版本、档位里的 `python`、档位里的 `deps`。
- 建立的步骤：在旁边的临时目录 `<名字>.tmp-<进程号>` 里运行 `<解释器> -I -m venv`；Windows 上把 `Scripts/python.exe` 复制成 `python3.exe`；有依赖时运行 `<venv 的 python> -I -m pip install --disable-pip-version-check <deps>`，超时 600 秒；用 `pip freeze` 取实际装上的版本；最后写 `ready.json`。全部成功后改名到正式位置。
- 改名的时候发现正式位置已经存在，并且里面有 `ready.json`，就用它，把自己的临时目录删掉。
- 任何一步失败：删掉临时目录，抛 `EnvironmentError`，文本里带上输出（标准输出和标准错误）的末尾。
- 只有 `ready.json` 存在的 venv 才会被复用，半成品不算。
- 测试用的 wheel 在测试里现场打包：一个没有依赖的小包 `tinydemo`，带一个叫 `pytest` 的入口点。通过环境变量 `PIP_NO_INDEX` 和 `PIP_FIND_LINKS` 让 pip 只看本地目录，不联网。

**Acceptance criteria:**
- [ ] 不带依赖的档位第一次调用：建出 venv，`ready.json` 存在，`packages` 是空字典，耗时在 20 秒以内
- [ ] 同一个档位、同一个解释器第二次调用：返回同一个目录，没有重新建立（用注入的「建立」函数计次来证明）
- [ ] 档位的 `deps` 不同，或者解释器不同：得到不同的目录
- [ ] 依赖是现场打包的 `tinydemo`：离线安装成功，`ready.json` 里的 `packages` 是 `{"tinydemo": "1.0"}`，Windows 上 `Scripts/pytest.exe` 存在
- [ ] Windows 上 `Scripts/python3.exe` 存在，运行它打印的 `sys.prefix` 是这个 venv
- [ ] 依赖装不上（`PIP_NO_INDEX` 之下要求一个不存在的包）：抛 `EnvironmentError`，文本里有 pip 输出的末尾；临时目录被删掉；没有留下 `ready.json`
- [ ] 建立的过程中别人抢先建好了（注入的「建立」函数在改名之前造出正式位置）：返回已有的那一个，不报错
- [ ] 真实安装（标 `network`）：`deps = ("pytest", "numpy")` 成功，`packages` 里两个都有，总耗时在 90 秒以内

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_python.py`
- [ ] Tests pass: `python -m pytest -q -m network tests/environment/test_python.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 4

**Files likely touched:**
- `src/trackday/environment/python.py`
- `tests/environment/conftest.py`（现场打包 wheel 的函数、整个会话共用的 venv）
- `tests/environment/test_python.py`

**Estimated scope:** M

### Task 6: 进程启动、超时与进程树

**Description:** 实现带超时的进程启动：输出写进文件，超时之后终止整棵进程树，并留下可以留到 `stop()` 再终止的句柄。

**要点**

- `process.py`：`run_process(argv, *, cwd, env, stdin, stdout, stderr, timeout) -> (ExecResult, Tree | None)`。
- `argv[0]` 用 `shutil.which` 按传入的 `env` 里的 PATH 解析，Windows 上会按 PATHEXT 找到 `.cmd` 和 `.bat`。找不到就抛 `EnvironmentError`，指出命令名。
- `stdout`、`stderr` 给了宿主机路径，就把打开的文件句柄直接交给子进程（新建或者清空）；没给就用临时文件，结束后按 UTF-8 解码读回，解不了的字节用替换符。`stdin` 给了文本就写进临时文件交给子进程，没给就是空设备。
- Windows：每次启动建一个 Job Object（`KILL_ON_JOB_CLOSE`），`Popen` 返回后立刻把进程加进去，句柄放在返回的 `Tree` 里。加入失败就立刻终止这个进程并抛 `EnvironmentError`。其他系统：`start_new_session=True`，`Tree` 里记进程组号。`Tree.kill()` 可以重复调用。
- 超时：终止这棵树，等进程退出，返回 `timed_out=True`、`returncode=None`，已经产生的输出照常读回。正常结束时返回的 `Tree` 仍然有效，由调用方决定什么时候终止。
- ctypes 的结构体定义和平台差异收在模块内部；非 Windows 的系统上不加载 Windows 的那部分。

**Acceptance criteria:**
- [ ] `bash -c "echo hi; echo err >&2; exit 3"`：退出码 3，`stdout` 是 `hi\n`，`stderr` 是 `err\n`，`timed_out` 为假
- [ ] `stdin="hello"` 配合 `bash -c cat`：`stdout` 是 `hello`
- [ ] `env` 里给的变量在子进程里可见；`cwd` 生效（脚本在工作目录里建一个文件，宿主机上能看到）
- [ ] 给了 `stdout` 的路径：文件里是原始字节，结果里的 `stdout` 是空串
- [ ] 输出里有不是 UTF-8 的字节：读回的文本里有替换符，不抛异常
- [ ] `bash -c "sleep 60 & (sleep 60 &) ; echo before; sleep 60"`，`timeout=1`：10 秒之内返回，`timed_out` 为真，`returncode` 为 `None`，`stdout` 里有 `before`；随后系统里 `sleep` 的数量回到运行之前
- [ ] `bash -c "sleep 60 & exit 0"`：正常返回，这时系统里的 `sleep` 比原来多一个；调用 `Tree.kill()` 之后回到原来的数量
- [ ] `argv[0]` 是不存在的命令：抛 `EnvironmentError`，文本里有那个命令名
- [ ] Windows 上：一个 `.cmd` 文件用完整路径启动，退出码正确，带空格的参数完好
- [ ] 整个测试会话结束之后，系统里没有残留的 `sleep` 进程（手动验证并记录）

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_process.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 1（`EnvironmentError`）；测试里用 Task 3 的 `find_shell()` 找 bash

**Files likely touched:**
- `src/trackday/environment/process.py`
- `tests/environment/conftest.py`（`shell` 夹具、按进程名查询的辅助函数）
- `tests/environment/test_process.py`

**Estimated scope:** M

### 检查点 2：能起进程

- [ ] 不联网的测试全绿；`python -m pytest -q -m network tests/environment/test_python.py` 里真实安装 pytest 和 numpy 的测试通过
- [ ] 超时之后进程树里没有存活的进程，系统里没有残留的 `sleep`
- [ ] 在开发机上 `find_shell()` 和 `find_python("3.12")` 的结果与「基准值」一致

## 阶段 3：拼成 Environment

### Task 7: 生命周期与文件

**Description:** 实现 `LocalEnvironment` 的建立、启动、停止，以及上传、下载和文本改写。做完之后环境是「可用的」，但还不能运行东西。

**要点**

- `local.py`：`open_local(trial_dir, profile, *, cache_dir=None) -> Environment`，返回一个 `LocalEnvironment`。`profile.runtime` 不是 `python` 时立刻抛 `EnvironmentError`。构造时不碰文件系统，只校验试验目录。
- `start()`：试验目录不存在或者是空目录，否则抛 `EnvironmentError`。然后建出目录，建出 `workspace_path` 和 `verifier_logs_path` 对应的目录，找到 shell，选好解释器，确保 venv 就绪，最后算出子进程的环境变量（宿主机的环境，加上 `PYTHONUTF8=1`，PATH 最前面加上 venv 的可执行目录）。已经启动过就什么都不做；已经 `stop` 过再 `start` 抛错。
- `stop()`：终止留下来的所有进程树，标记成已停止。可以重复调用。
- 已经停止或者还没启动的时候调用任何操作，抛 `EnvironmentError`。
- `upload_dir`、`download_dir`、`localize` 基于 Task 2 的 `PathMap`。`download_dir` 是复制，环境里的原文件不动。
- `info` 在 `start()` 之后可用，内容来自 `find_shell`、解释器和 venv 的 `ready.json`。

**Acceptance criteria:**
- [ ] `start()` 之后：试验目录下有 `workspace` 和 `logs/verifier` 两个目录；`info.mode` 是 `local`，`info.python` 是当前解释器的版本，`info.venv_path` 在传入的 `cache_dir` 之下
- [ ] 连续两次 `start()` 不报错，也没有重建 venv
- [ ] `stop()` 之后再调用 `exec`、`upload_dir`、`localize` 都抛 `EnvironmentError`；`stop()` 调两次不报错
- [ ] 试验目录含空格：`open_local` 就抛 `EnvironmentError`；试验目录里已经有文件：`start()` 抛 `EnvironmentError`。两种情况的文本里都指出那个路径
- [ ] `profile.runtime` 是 `node`：`open_local` 抛 `EnvironmentError`
- [ ] 还没有 `start()` 就调用 `upload_dir`：抛 `EnvironmentError`
- [ ] 上传一个含容器路径的文件到 `/tests`，再从 `/tests` 下载到另一个宿主机目录：下载到的文件里是宿主机路径；环境里的那个文件还在
- [ ] `localize("cd /workspace && pytest /tests/test_outputs.py")` 的结果里两处都换成了宿主机路径
- [ ] `upload_dir(…, "/workspace/../../x")` 抛 `EnvironmentError`

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_local.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 2、Task 3、Task 4、Task 5

**Files likely touched:**
- `src/trackday/environment/local.py`
- `src/trackday/environment/__init__.py`
- `tests/environment/test_local.py`

**Estimated scope:** M

### Task 8: 运行命令与脚本

**Description:** 实现 `exec` 和 `run_script`，并用一道合成题目把整条链路走通：上传、运行、取回结果。

**要点**

- `exec(argv, *, cwd, timeout, env=None, stdin=None, stdout=None, stderr=None)`：把 `cwd` 换成宿主机路径（必须是已经存在的目录），把调用方给的 `env` 叠加到环境变量上，调用 Task 6 的 `run_process`，把返回的进程树记下来，留给 `stop()`。
- `run_script(script, *, timeout, …)`：把脚本的环境内路径换成宿主机路径（必须是文件），用 `<shell> --noprofile --norc <脚本>` 运行，工作目录是档位的 `workspace_path`。
- 新增合成题目 `tests/fixtures/local-task/`：Harbor 格式，`tests/test.sh` 往 `/logs/verifier/reward.txt` 写数，测试文件里写死了 `/workspace/…`。全部自己写，内容尽量短。
- 冒烟测试，也是检查点 3 的内容：建立环境，上传工作目录和测试，`run_script("/tests/test.sh")`，`download_dir("/logs/verifier")`，读到 reward。

**Acceptance criteria:**
- [ ] `exec(["python", "-c", "import sys; print(sys.prefix)"])` 的输出是 venv 的目录（比较时统一大小写和斜杠）
- [ ] Windows 上 `exec(["python3", "-c", …])` 得到同一个目录
- [ ] 上传一个内容是 `command -v pytest` 的脚本并且 `run_script`：输出指向 venv 里的 `pytest`
- [ ] `run_script` 的工作目录是 `workspace_path`：脚本用相对路径访问上传到工作目录里的文件，能找到
- [ ] 以 CRLF 保存的 `.sh` 上传之后，`run_script` 能跑通
- [ ] `exec` 的 `cwd` 不存在、`run_script` 的脚本不存在：抛 `EnvironmentError`，文本里指出那个路径
- [ ] `exec` 给了 `stdout`、`stderr` 的路径：内容写进了文件，结果里的对应字段是空串；调用方给的 `env` 在子进程里可见
- [ ] 冒烟测试：reward 文件被取回，内容和脚本写的一致
- [ ] 脚本留下一个后台的 `sleep`，`stop()` 之后它不在了

**Verification:**
- [ ] Tests pass: `python -m pytest -q tests/environment/test_local.py`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 6、Task 7

**Files likely touched:**
- `src/trackday/environment/local.py`
- `tests/environment/test_local.py`
- `tests/fixtures/local-task/`（新目录）

**Estimated scope:** M

### 检查点 3：合成题目走通

- [ ] 在一个临时试验目录里：上传工作目录和测试，`run_script` 把 reward 写进 `/logs/verifier`，`download_dir` 取回
- [ ] `exec` 里的 `python` 和 `pytest` 都解析到 venv
- [ ] 不联网的测试全绿，ruff 无报错

## 阶段 4：真题与收尾

### Task 9: 真题联调

**Description:** 写联网运行的联调测试：对三道真题各走一遍「用原始文件判定、套用标准答案、再判定」。只用 trackday 自己的代码，不用探针。

**要点**

- `tests/environment/test_network_real_task.py`，标 `network`。题目的缓存和 venv 的缓存都用临时目录，不碰用户真实的缓存。
- 题目用 `tasks` 模块的 `find_task(load_tier("quick"), "humanevalfix/<题名>")` 取，三道：python-107、python-0、python-163。只执行这三道的脚本。
- 每道题的步骤：`start()`；上传 `environment/workspace` 到 `/workspace`，上传 `tests` 到 `/tests`；`run_script("/tests/test.sh")`；`download_dir("/logs/verifier")` 读 reward，期望 `0`；上传 `solution` 到 `/solution`；`run_script("/solution/solve.sh")`；再跑一次 `test.sh`；reward 期望 `1`。
- venv 里是真实的 `pytest` 和 `numpy`，与 Task 5 的真实安装共用一个夹具。
- 把每一步的耗时记录下来，写进核对记录。

**Acceptance criteria:**
- [ ] 三道题都是先 0 后 1
- [ ] 每一次 `test.sh` 的耗时在 5 秒以内，实际数值记在核对记录里
- [ ] 这个文件在 3 分钟之内跑完

**Verification:**
- [ ] Tests pass: `python -m pytest -q -m network tests/environment/test_network_real_task.py`

**Dependencies:** Task 8

**Files likely touched:**
- `tests/environment/test_network_real_task.py`

**Estimated scope:** S

### Task 10: 成功标准核对

**Description:** 逐条核对 spec 的 10 条成功标准，把结果和证据填进下面的表；处理核对中发现的问题。本模块没有新的命令行用法，README 不改。

**Acceptance criteria:**
- [ ] 下面「成功标准核对记录」的 10 行都填了结果和证据
- [ ] `python -m pytest -q` 与 `python -m pytest -q -m network` 全部通过；ruff 无报错

**Verification:**
- [ ] Manual check: 逐条执行 spec 的成功标准，把输出贴进核对记录
- [ ] Tests pass: `python -m pytest -q` 和 `python -m pytest -q -m network`
- [ ] Lint: `python -m ruff check . && python -m ruff format --check .`

**Dependencies:** Task 9

**Files likely touched:**
- `tasks/todo-environment.md`

**Estimated scope:** S

#### 成功标准核对记录（Task 10 填写）

| # | 成功标准 | 结果 | 证据 |
|---|---|---|---|
| 1 | 上传时改写路径：该改的改了，不该改的和二进制文件原样 | 通过 | 测试 `test_only_whole_path_tokens_are_replaced`（8 处里该替换的 4 处替换了，其余 4 处原样）和 `test_copy_tree_rewrites_only_utf8_text_files`（带 `NUL` 的、超过大小上限的、GBK 编码的三个文件逐字节相同） |
| 2 | CRLF 的 `.sh` 上传后是 LF，并且能 `run_script` 跑通 | 通过 | 测试 `test_a_crlf_shell_script_runs_after_upload`。另外把仓库新克隆了一份，夹具 `test.sh` 里有 17 个 CR，测试照样全部通过 |
| 3 | `exec` 里的 `python`、`pytest` 都解析到 venv；同一档位只建一次 venv | 通过 | 测试 `test_exec_runs_python_from_the_venv`、`test_pytest_on_the_path_is_the_one_in_the_venv_and_it_runs`（真的运行了 `pytest`）、`test_the_same_profile_and_interpreter_reuse_the_venv` |
| 4 | 超时之后 10 秒内返回，整棵进程树都不再存活 | 通过 | 测试 `test_timeout_kills_the_whole_tree`：1.1 秒返回，之后系统里 `sleep` 的数量回到运行之前 |
| 5 | 找不到命令、`cwd` 不存在、`env_path` 逃出环境、试验目录含空格：都是 `EnvironmentError` 并指出位置 | 通过 | 实际运行的提示信息：「试验目录只能含字母、数字和 / \ : _ - . +，不能有空白字符或特殊字符（' '）。请换一个位置（…\with space）」；「找不到命令（no-such-command-xyz）」；「环境里没有这个工作目录（/nowhere）」；「环境内路径不能用 .. 逃出环境（/workspace/../../x）」 |
| 6 | `find_shell` 不选 `System32` 下的 `bash.exe`；开发机上返回 Git for Windows 的 | 通过 | 测试 `test_wsl_launchers_on_path_are_skipped`。开发机上 `find_shell()` 返回 `D:\Git\bin\bash.exe` |
| 7 | 没有可用版本时报错并列出解释器；开发机上 `find_python("3.12")` 返回正在运行 trackday 的那一个 | 通过 | 测试 `test_no_usable_interpreter_is_an_error_that_lists_what_was_found`。开发机上 `find_python("3.12")` 返回 `D:\Python\python.exe`；要求 4.0 时列出 `D:\Python\python.exe（3.13.7）` 和 `D:\Anaconda3\python.exe（3.12.7）` |
| 8 | 真题 python-107：先 0 后 1 | 通过 | `test_network_real_task.py`：python-107、python-0、python-163 三道都是先 0 后 1。它第一次运行时抓到了「venv 改名后 pip 的启动器失效」的 bug（提交 `c5e3d17`） |
| 9 | 缓存之后一次判定不超过 5 秒；第一次建 venv 不超过 90 秒 | 通过 | 缓存之后一次 `test.sh` 用 0.46 到 0.73 秒；第一次建 venv（含装 pytest 和 numpy）23.7 秒 |
| 10 | 不联网时 pytest 全绿，ruff 无报错 | 通过 | 223 个通过、5 个跳过，11 个联网测试默认被排除；ruff 的检查与格式检查通过。把仓库新克隆到一个全新的 venv 里再跑一遍，结果相同 |

### 检查点 4：完成

- [ ] spec 的 10 条成功标准都有核对记录
- [ ] 审阅后进入下一个模块。按构建顺序，`agent` 和 `verify` 都只依赖 `environment`
