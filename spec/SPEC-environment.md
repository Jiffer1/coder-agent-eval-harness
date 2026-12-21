# Spec: environment 模块 — V1

状态：已批准（2026-12-21）。提出于 2026-12-21。
对应能力地图里的模块 `environment`（见 `spec/capability-map.md`），是构建顺序里的第二个模块。
项目基础的通则（技术栈、命令、代码风格、测试方式）沿用 `spec/SPEC-tasks.md`，这里只写本模块特有的部分。

## 假设

以下是写这份 spec 之前做的假设，用户已于 2026-12-21 逐条确认。标了日期的是当时专门提出来确认的：

1. **试验目录就是环境的根**。本机模式下，环境内路径 `/a/b` 对应宿主机上的 `<试验目录>/a/b`。档位里的 `workspace_path`、`tests_path`、`verifier_logs_path` 只是告诉上层模块：东西应该放进环境内的哪个路径。
2. **容器路径靠改写文本来落地**（已确认，2026-12-21）。文件进入环境时，以及把文字交给 agent 之前，把其中出现的档位声明的环境内路径替换成宿主机上的实际路径。在 Windows 上没有别的办法让 `/workspace` 原样可用：Git Bash 的根是 Git 的安装目录，在那里建目录要管理员权限；WSL 和 Docker 都违背「不装 Docker 也能用」。隐藏测试文件里的路径同样会被改写。
3. **解释器的版本规则**（已确认，2026-12-21）。基础解释器优先用正在运行 trackday 的那一个：它的主版本和档位要求相同、版本不低于档位要求的，就直接用，不去找别的；否则才去 PATH 和 `py` 启动器里找不低于要求版本的最低版本；都没有就报错，并列出找到的解释器。实际使用的版本记进结果。按这条规则，开发机上用的是 `.venv` 的 3.13.7，不去动 Anaconda 的 3.12。
4. **需要另找解释器时，只从两个来源找**：PATH 上的 `python`、`python3`、`python3.N`，以及 Windows 的 `py` 启动器登记的解释器。不去猜 conda、pyenv、uv 的安装目录。`WindowsApps` 下的商店占位程序一律排除。
5. **依赖不锁版本**。venv 按「基础解释器、Python 版本、依赖清单」缓存；第一次建立时要联网。
6. **子进程继承宿主机的环境变量**，PATH 最前面加上 venv 的可执行目录，另外设置 `PYTHONUTF8=1`（已确认，2026-12-21）。agent 的登录凭据都在宿主机的环境里，不继承的话 agent 跑不起来。
7. **试验目录由上层模块指定**，本模块只校验它。试验目录用完不删，留给上层决定。
8. **本机模式没有隔离，也不限制资源**。agent 对宿主机有完全的访问权限，`cpus`、`memory_mb`、`storage_mb` 不生效。这一点要如实告诉使用者。
9. `TrackdayError` 基类从 `tasks/model.py` 挪到顶层的 `trackday/errors.py`，`tasks` 里原名导出不变。后面的 `agent` 模块不依赖 `tasks`，但需要这个基类。

## Objective

`environment` 模块回答一个问题：**代码在哪里跑，怎么跑。** 它给上层一套契约，并把这套契约在本机上实现出来。

使用者是要评自己 agent 的开发者。对他们来说：

- 不装 Docker，quick 档的题在 Windows、macOS、Linux 上都能判定。
- 第一次运行时自动准备好 Python 依赖，之后不再联网。
- agent 超时之后不留任何进程，多次运行之间不互相干扰。
- 出问题时知道是哪里的问题：找不到 shell、找不到解释器、依赖装不上，各有各的明确报错。

对 `trial`、`agent`、`verify` 来说：

- 只面对一套契约：六个操作加「环境内路径」。不需要知道背后是本机还是容器。
- 传进传出的路径一律是环境内的写法。把环境内路径换成宿主机路径只发生在 `environment` 里。

## 已核实的事实

这些是本 spec 的依据，都是 2026-12-21 在开发机上核对过的。

- **真题的脚本长什么样**。本地缓存里有 31 道 HumanEvalFix 题目，结构完全一致：`tests/test.sh` 以 `#!/bin/bash` 开头，`set -Eeuo pipefail`，`cd /workspace`，运行 `pytest /tests/test_outputs.py`，把 0 或 1 写进 `/logs/verifier/reward.txt`，最后总是 `exit 0`。脚本里用到的命令只有 `python` 和 `pytest`。没有二进制文件，没有超过 500 KB 的文件。
- **测试文件里也写死了容器路径**。`tests/test_outputs.py` 用 `subprocess.run([sys.executable, "/workspace/Python__107.py"])` 运行被测文件。所以只改写 shell 脚本不够，上传的测试文件本身也要改写。
- **题目说明没有提到容器路径**。31 道题的 `instruction.md` 用的都是相对的文件名。别的题集未必如此，所以交给 agent 的文本也要过一遍改写。
- **路径改写这条路走得通**。用和本 spec 相同的匹配规则，对 python-107、python-0、python-163 三道题各做了一遍：拷入时改写路径，用 `D:/Git/bin/bash.exe --noprofile --norc` 运行 `tests/test.sh`。带 bug 的原始文件得到 reward 0，套用 `solution/solve.sh` 之后得到 reward 1，一次判定约 0.5 秒。被改写的只有三个脚本里的路径，Python 代码本身没动。
- **这些题在 3.13 上的结果相同**。同样三道题改用 3.13.7 的 venv 来跑，仍然是先 0 后 1。只抽了三道，没有跑全部 164 道。
- **不能用 PATH 上的 `bash`**。开发机上 Git 装在 `D:\Git`，系统 PATH 里只有它的 `cmd` 目录，没有 `bin` 和 `usr\bin`。只按系统 PATH 解析时，`bash` 只能找到 `C:\Windows\System32\bash.exe` 和 `WindowsApps\bash.exe`，两个都是 WSL 的启动器。本机 WSL 里只有一个发行版 `docker-desktop`。`git --exec-path` 的输出是 `D:/Git/mingw64/libexec/git-core`，可以由此推出 Git 的安装根目录。`bin/bash.exe` 和 `usr/bin/bash.exe` 都能把上面的脚本跑通。
- **解释器**。仓库的 `.venv` 基于 `D:\Python` 的 3.13.7，trackday 就是在它里面运行的。只按系统 PATH 解析时，第一个 `python` 是 Anaconda 的 3.12.7（`D:\Anaconda3`），其次是 `D:\Python` 的 3.13.7。`py -0p` 只登记了 3.13。`WindowsApps` 下有 `python.exe` 和 `python3.exe`，都是商店的重定向程序；PATH 上没有别的 `python3.exe`，所以脚本里调用 `python3` 会落到商店占位程序上。
- **PATH 上已经有一个 `pytest`**，是 Anaconda 的（`D:\Anaconda3\Scripts\pytest.exe`）。所以 venv 的可执行目录必须排在 PATH 的最前面，否则题目的 `test.sh` 会悄悄用到 Anaconda 的 pytest 和它的包，而不是 venv 里的。
- **建 venv 的开销**。两份解释器都能建 venv 并装上 pytest 和 numpy：建 venv 用 5 到 7 秒，装依赖用约 20 秒（PyPI 直连），一个 venv 约 80 MB。用 Anaconda 的解释器建出来的 venv 可以正常使用。
- **编码**。Windows 上往管道里输出的 Python 程序默认用系统编码，本机是 GBK。探针脚本打印 pytest 输出里的 `✓` 时抛了 `UnicodeEncodeError`。容器里 Python 默认用 UTF-8。给子进程设置 `PYTHONUTF8=1` 之后，本机的行为和容器一致。
- **已安装的 agent**。`claude.exe` 在 `C:\Users\Jiffer\.local\bin`，是原生安装，可以直接作为进程启动。`codex` 没有安装。

## 公共接口

其余模块只用这里列出的东西。契约定义在 `trackday/environment/contract.py`。

```python
EnvPath = NewType("EnvPath", str)       # 环境内的绝对路径，一律 POSIX 写法，例如 "/workspace"

@dataclass(frozen=True)
class ExecResult:
    returncode: int | None              # 超时被终止时为 None
    timed_out: bool
    duration_sec: float
    stdout: str                         # 指定了输出文件时为空串
    stderr: str

@dataclass(frozen=True)
class EnvironmentInfo:                  # 实际使用的运行环境，由上层写进结果
    mode: str                           # "local"
    shell: str
    python: str                         # 实际版本，例如 "3.12.7"
    python_path: str
    venv_path: str
    packages: dict[str, str]            # 每个依赖实际装上的版本

class Environment(Protocol):
    info: EnvironmentInfo
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def exec(self, argv: Sequence[str], *, cwd: EnvPath, timeout: float,
             env: Mapping[str, str] | None = None, stdin: str | None = None,
             stdout: Path | None = None, stderr: Path | None = None) -> ExecResult: ...
    def run_script(self, script: EnvPath, *, timeout: float,
                   env: Mapping[str, str] | None = None,
                   stdout: Path | None = None, stderr: Path | None = None) -> ExecResult: ...
    def upload_dir(self, host_dir: Path, env_path: EnvPath) -> None: ...
    def download_dir(self, env_path: EnvPath, host_dir: Path) -> None: ...
    def localize(self, text: str) -> str: ...

def open_local(trial_dir: Path, profile: LocalProfile, *,
               cache_dir: Path | None = None) -> Environment: ...
def find_shell() -> Path: ...
def find_python(version: str) -> Path: ...
```

`EnvironmentError` 继承 `TrackdayError`：环境建不起来、路径不合法、命令找不到，都用它。

每个操作的含义：

- **`start`**：让环境进入可用状态。本机实现做三件事：校验并建立试验目录，建好 `workspace_path` 和 `verifier_logs_path` 对应的空目录，确保 venv 就绪。`open_local` 返回的环境必须先 `start` 才能用。
- **`exec`**：在环境里运行一条命令。不经过 shell，`argv[0]` 按环境的 PATH 解析。`cwd` 是环境内的一个已存在的目录。`env` 是在继承的环境之上追加或覆盖的变量。`stdout`、`stderr` 给了宿主机上的文件路径时，原始字节直接写进文件，结果里对应字段是空串；不给时捕获成文本返回。到 `timeout` 秒还没结束就终止整棵进程树，`timed_out` 为真，`returncode` 为 `None`。
- **`run_script`**：用环境的 POSIX shell 运行环境内的一个脚本，工作目录是档位的 `workspace_path`（对应镜像的 `WORKDIR`）。其余和 `exec` 相同。
- **`upload_dir`**：把宿主机目录的内容放进环境内的 `env_path`。目标不存在就创建，已存在就合并覆盖。
- **`download_dir`**：把环境内的一个目录复制到宿主机。本机实现是复制，环境里的原文件不动。
- **`localize`**：把一段要交给 agent 的文本里的环境内路径，换成在这个环境里实际可用的写法。
- **`stop`**：这个环境启动的所有进程都不再运行。之后这个环境对象不能再使用。

通用的规则：

- `EnvPath` 必须是绝对路径，规范化之后仍然在环境内。用 `..` 逃出去的，一律 `EnvironmentError`。
- 上传的目录里如果有指向目录外的符号链接，`EnvironmentError`。目录内的符号链接按普通文件复制。
- 库代码不打印任何东西，进度和诊断信息靠返回值和异常传递。

### 与能力地图的出入

能力地图给这个模块定的是六个操作加「环境内路径」。下面三处是我的补充，属于澄清而不是改需求，需要你确认：

1. **多一个操作 `localize`**。题目说明可能写死容器路径，交给 agent 之前也要改写，否则 agent 在本机找不到文件。
2. **多一个只读的 `info`**。记录实际使用的 shell、解释器和依赖版本。档位要求的 Python 版本和实际用的可能不同，结果里要能看出来。
3. **`TrackdayError` 挪到顶层**（见假设 9）。

## 本机实现

### 试验目录

- 由上层给出。本模块要求它是绝对路径，只含 ASCII 的字母、数字和 `/ \ : _ - . +`，也就是不能有空白字符和 shell 的特殊字符。原因是有不少脚本把路径直接写在命令行里，不带引号，路径里有空格就会断成两个参数。不满足时 `EnvironmentError`，并建议换一个不带空格的位置。
- `start` 时目录可以不存在，也可以是空目录；已经装有东西就 `EnvironmentError`，避免两次试验混在一起。

### 路径改写

- **改写哪些路径**：档位里的 `workspace_path`、`tests_path`、`verifier_logs_path`。几个路径有前缀关系时，先替换长的。
- **什么时候改写**：`upload_dir` 拷入的文件，以及 `localize` 的文本。题目目录本身永远不动。
- **改写哪些文件**：只改写文本文件，也就是开头 8 KB 里没有 `NUL` 字节、并且不超过 8 MB 的文件。其余文件按字节原样拷贝。`.sh` 文件顺带把 CRLF 换成 LF，否则 bash 会把 `\r` 当成命令的一部分。
- **怎么才算一次匹配**：路径的前一个字符不能是字母、数字、`_`、`.`、`/`、`-`，后一个字符不能是字母、数字、`_`、`.`、`-`。所以 `/workspace/Python__0.py` 和 `"/workspace"` 会被替换，`/workspace2`、`../workspace`、`file:///workspace` 不会。
- **替换成什么**：Windows 上是正斜杠的盘符路径（`C:/…/workspace`），Git Bash 和原生 Windows 程序都认这种写法；其他系统就是原生路径。
- **局限**：代码如果把当前目录的字符串和 `"/workspace"` 作比较，在本机会不相等。这种情况没有处理，如实记为已知局限。

### venv

- **位置**：`<缓存根>/venv/<Python 版本>-<哈希前 12 位>`。缓存根沿用 `tasks` 模块的 `cache_root()`，`TRACKDAY_CACHE_DIR` 同样生效。哈希的输入是基础解释器的路径、它的实际版本、档位里的 `python` 和 `deps`。
- **建立过程**：`<解释器> -I -m venv <目录>`，然后 `<venv 的 python> -I -m pip install <deps>`，最后写一个 `ready.json`，记录基础解释器、实际版本和每个依赖装上的版本。只有 `ready.json` 存在的 venv 才会被复用，半成品不算。
- **改名之后要修正路径**：把可执行目录下各文件里写死的临时路径换成正式路径。pip 生成的启动器和 activate 脚本里记着安装时 `python.exe` 的绝对路径，不换的话一运行就失败，而且什么都不打印。
- **并发**：先在临时目录里建，成功后改名。改名时发现别人已经建好了，就用别人的，把自己的临时目录删掉。
- **失败**：把 pip 输出的末尾放进 `EnvironmentError`，然后换下一个候选解释器再试。所有候选都失败才报错。
- **PATH**：子进程的 PATH 最前面是 venv 的可执行目录。Windows 上在 venv 的 `Scripts` 里另外放一份 `python3.exe`，让脚本里的 `python3` 落到 venv 上，而不是落到商店的占位程序上。
- **`PYTHONUTF8=1`**：本环境启动的所有进程都带上。

### shell 探测

按顺序找，找到第一个能用的为止：

1. Windows 上，从 `git --exec-path` 推出 Git 的安装根目录，取 `<根>/bin/bash.exe`。
2. PATH 上的 `bash`，跳过 `System32` 和 `WindowsApps` 下的，并且运行 `uname -s` 确认结果是 MSYS 或 Cygwin。输出是 `Linux` 的说明它是 WSL，不能用。
3. `C:\Program Files\Git\bin\bash.exe`。非 Windows 系统上依次试 `/bin/bash` 和 PATH 上的 `bash`。

找不到就 `EnvironmentError`，Windows 上提示安装 Git for Windows。

### 基础解释器的选择

- 先看正在运行 trackday 的解释器。满足假设 3 的条件就直接用，不去找别的。trackday 自己装在 venv 里时，用的是这个 venv 的基础解释器。
- 不满足时，候选来自 PATH 上的 `python`、`python3`、`python3.N` 和 `py -0p`。路径里有 `WindowsApps` 的一律排除。
- 每个候选都实际运行一次，取它的真实路径和版本，不去猜。同一个真实路径只算一次。
- `profile.runtime` 不是 `python` 的直接报错，MVP 只有这一种运行时。

### 执行、超时与进程树

- `exec` 直接启动进程，不经过 shell。Windows 上的 `.cmd` 和 `.bat` 用完整路径启动。
- 超时的要求是结果：到时间之后，这个进程和它派生的所有进程都不再运行，`exec` 在几秒之内返回。用什么机制做到，放到计划阶段决定。
- `stop` 的做法相同：把本环境启动过、还活着的进程全部终止。

## Project Structure

本模块新增的部分：

```
src/trackday/
  errors.py                 # TrackdayError，从 tasks/model.py 挪来
  environment/
    __init__.py             # 只导出「公共接口」一节列出的名字
    contract.py             # EnvPath、ExecResult、EnvironmentInfo、Environment 协议、EnvironmentError
    local.py                # 本机实现：把下面几部分拼成 Environment
    rewrite.py              # 环境内路径与宿主机路径的对应，文本改写
    shell.py                # find_shell
    python.py               # find_python 与 venv 缓存
    process.py              # 带超时和进程树终止的进程启动
tests/
  environment/              # 与上面的文件一一对应
```

## Code Style

沿用 `spec/SPEC-tasks.md`。本模块有代表性的一段：

```python
def upload_dir(self, host_dir: Path, env_path: EnvPath) -> None:
    """把宿主机的一个目录放进环境。

    目标目录不存在就创建，已存在就合并覆盖。文本文件里出现的环境内路径
    会被替换成宿主机上的实际路径，宿主机上的原目录不动。

    Raises:
        EnvironmentError: env_path 不在环境内，或者目录里有指向外部的符号链接。
    """
```

## Testing Strategy

- 测试放在 `tests/environment/`，用 pytest。
- **路径改写**用单元测试覆盖：匹配的边界、二进制文件和超大文件不改写、CRLF 转 LF、有前缀关系的路径。
- **shell、解释器、venv**在本机上真跑。venv 用当前运行测试的解释器来建，建一次之后整个测试会话复用。装依赖的测试用一个测试里现场打包的本地 wheel，不联网；真实安装 pytest 和 numpy 的测试标 `network`。
- **执行与超时**用真的 bash 和真的 `sleep` 测：子进程派生出孙子进程，超时之后用 pid 逐个确认它们都不在了。
- **shell 和解释器的探测规则**用构造出来的假 PATH 和假目录测，不依赖开发机上装了什么。开发机上的实际结果作为手动验证记录下来。
- **真题联调**标 `network`：对 quick 档的一道题走完「原始文件判定、套用标准答案、再判定」，期望 reward 先 0 后 1。只会执行人工逐行看过的题目的脚本。
- 需要 bash 的测试在找不到合适的 bash 时跳过并说明原因，不悄悄通过。

## Boundaries

**Always**

- 提交前测试和 ruff 全部通过。
- 每个公共操作和每条错误路径都有测试。
- 题目目录只读。改写只发生在拷贝进试验目录之后。
- `stop` 之后，本环境启动的进程都不再运行。
- 错误信息指出出错的路径或命令。
- 在 Windows 上实际跑通后才算完成（开发机就是 Windows）。

**Ask first**

- 新增任何运行时依赖或开发期依赖。
- 改动已批准的 spec 或能力地图。
- 改动缓存目录的默认位置。
- 提交或推送。

**Never**

- 不启动 Docker、WSL 或任何容器。不运行 PATH 上来历不明的 `bash`。
- 不在 `environment` 里启动 agent、读 reward 文件、判断题目是否通过。
- 不把宿主机环境变量的值写进任何文件。`EnvironmentInfo` 里只有路径和版本号。
- 不假装本机模式有隔离或资源限制。
- 不出现货币金额。

## Success Criteria

1. 用 `upload_dir` 上传一个目录，里面的 `t.py` 含 `"/workspace/Python__0.py"`、`"/workspace2"`、`"../workspace"` 三处，另有一个开头带 `NUL` 字节的文件。上传后第一处变成宿主机路径（Windows 上形如 `C:/…/workspace/Python__0.py`），后两处原样，二进制文件逐字节相同。
2. 一个以 CRLF 保存的 `.sh` 文件，上传之后是 LF，并且能用 `run_script` 跑通。
3. `exec(["python", "-c", "import sys; print(sys.prefix)"])` 的输出是缓存里 venv 的目录；在环境里运行 `command -v pytest`，得到的是 venv 里的那一个。同一个档位、不同的试验目录各 `start` 一次，venv 只建了一次。
4. 被启动的命令派生出两个 `sleep 60` 的子进程，`timeout=1`。`exec` 在 10 秒之内返回，`timed_out` 为真，随后用 pid 确认这棵进程树里没有任何进程存活。
5. 找不到命令、`cwd` 不存在、`env_path` 用 `..` 逃出环境、试验目录含空格：四种情况都抛 `EnvironmentError`，信息里指出是哪个路径或哪个命令。
6. 构造一个 `System32` 下有 `bash.exe` 的假 PATH，`find_shell` 不会选中它。在开发机上运行，返回的是 Git for Windows 的 `bash.exe`。
7. 档位要求 3.12、trackday 运行在 3.13.7 上时，选中的是正在运行 trackday 的那个解释器，没有去找别的。要求一个本机没有的 Python 版本（例如 4.0）时，抛 `EnvironmentError` 并列出找到的解释器。
8. 真题联调：quick 档的 `python-107`，先跑 `tests/test.sh` 得到 reward 0，上传并运行 `solution/solve.sh` 之后得到 reward 1。
9. venv 已经缓存之后，第 8 条里的一次判定在开发机上不超过 5 秒。第一次建 venv（含装依赖）不超过 90 秒。
10. 不联网时 `python -m pytest -q` 全部通过；`python -m ruff check .` 和 `python -m ruff format --check .` 无报错。

## Out of Scope (Deferred)

- **Docker 和 WSL 两种后端**。属于延后的 `environment-docker` 模块。
- **在本机执行资源上限**（`cpus`、`memory_mb`、`storage_mb`）。没有容器就做不到。
- **隔离**。本机模式下 agent 能访问整个宿主机和网络。
- **依赖锁定**。档位里不写版本，装的永远是最新版。等结果需要跨机器可比的时候再做。
- **用 uv 加速建环境**。开发机上没有装 uv。
- **Python 之外的运行时**（Node 等）。MVP 的档位只有 Python。
- **试验目录的清理策略**。由 `run` 模块决定保留多久。
- **Windows 上超过 260 个字符的路径**。把试验目录放在浅一点的位置可以避开，暂不专门处理。

## Open Questions

全部已确认（2026-12-21），没有待定项：

1. **解释器的版本规则**。优先用正在运行 trackday 的解释器，版本不低于档位要求就可以用，不必是同一个次要版本；实际版本记进结果。你的原话：「现在用的难道不是虚拟环境3.13嘛，如果可以用就接着用呗，不需要用conda」。
2. **改写测试文件里的容器路径**。接受。隐藏测试在本机模式下会被改写（只替换路径字符串），和容器里跑的原始测试不是逐字节相同；不改写的话，本机模式下这类题一道也跑不了。
3. **给所有子进程设置 `PYTHONUTF8=1`**。接受。本机和容器的默认编码一致，避免 GBK 带来的假失败。用 Python 写的 agent 输出中文时编码会是 UTF-8，trackday 自己按 UTF-8 读。
4. **与能力地图的三处出入**（多一个 `localize` 操作、多一个只读的 `info`、`TrackdayError` 挪到顶层）。接受。
