# trackday

Lightweight harness to evaluate coding agents, pure program verification, no built-in LLM.

把 coding agent 放到公开赛道上计时：用公开题集评测你自己的 agent，读数是 token、时长和通过数。

命令行可以取题、运行本机 agent、用题目自带的测试读出 reward，并比较两次运行的成绩。

单题执行入口是 `trackday.agent.run_agent`。传入 `"oracle"` 会执行题目的标准答案，传入 `"empty"` 会让工作区保持初始状态。接入其他本机命令时，用 `CommandAgent.load(path)` 读取 TOML 文件，例如：

```toml
name = "my-agent"
argv = ["my-agent", "--read-stdin"]
```

把示例中的命令和参数换成实际工具支持的值。runner 在题目工作目录启动命令，通过标准输入交付题目说明。调用方可以指定超时和原始输出文件，再调用 `verify` 取得成绩。

## 特点

- **用公开题集。** 题目来自 Harbor 的题库，按 commit 固定。同样的档位在任何机器上、任何时候都得到同一组题。
- **用你自己的 agent。** 被测的是你机器上已经装好的命令行工具，trackday 不内置任何模型。
- **只认程序判定的结果。** 过没过由题目自带的测试脚本说了算。
- **轻量。** 运行时没有第三方依赖，只需要 Python 3.12 以上和 git，不装 Docker 也能用。

## 安装

还没有发布到 PyPI，先从源码安装。需要 Python 3.12 或更高版本，以及 git。

```bash
git clone https://github.com/Jiffer1/coder-agent-eval-harness.git
cd coder-agent-eval-harness
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux
pip install -e ".[dev]"
trackday --version
```

## 运行第一批评测

首次使用可以先跑仓库自带的一道合成题。输出目录选用仅含英文、数字和简单路径符号的位置。本机模式以当前用户权限执行代码，只使用你信任的题目脚本和 agent。

```bash
trackday doctor
trackday agents
trackday run --tier-file examples/smoke.toml --agent oracle --agent empty --workers 2 --out runs/smoke
trackday report runs/smoke
```

预期 oracle 通过、empty 得 0 分。也可以用 `trackday tasks validate tests/fixtures/local-task --tier-file examples/smoke.toml --baselines runs/check` 单独验题。

真实评测使用已安装并登录的 Claude Code：

```bash
trackday run --tier quick --agent claude --samples 1 --tokens 100000 --seconds 600 --out runs/quick
trackday run --tier quick --agent claude --samples 1 --tokens 200000 --seconds 1200 --out runs/quick --resume
trackday report runs/quick --compare runs/previous
```

预算按尝试累计，包含重试。设置预算时逐题结算，token 上限为软上限，单次调用可能超过剩余额度。通用文本 agent 缺少用量时只能使用时长预算。限流会暂停新任务，退避后最多重试两次。续跑校验题目和 agent 规格，复用已完成记录。自定义命令通过标准输入接收题目，在 TOML 中用 `parser = "claude"`、`"codex"` 或 `"text"` 选择输出格式，`[env_refs]` 表将子进程变量名映射到宿主机变量名。

运行目录保存 `manifest.json`、每次尝试的 `trials/<序号>/<次数>/result.json`、agent 原始输出及判定文件。`results.jsonl` 和报告使用每项的最终结果，`status.json` 统计包括重试在内的总消耗。报告中 `total` 为记录数，`scored` 为通过率分母，基础设施、配置、预算和 API 故障单列。两次运行的差值按同名 agent 的通过率计算。

如果试验进程中断，续跑会保留它的目录，重做这一次尝试。预算模式下，缺少完整用量记录的尝试会占用当时分配的剩余额度；提高相应预算即可继续。状态文件将这部分保留额度与实测 token 和时长分别列出。

## 查看 quick 档

```bash
trackday tasks list --tier quick
```

内置的 `quick` 档是 HumanEvalFix 里按固定种子抽出的 30 道小题。

第一次运行需要联网：先从 Harbor 的 registry 查到题目在哪个仓库的哪个提交，再用 git 只取这 30 道题。之后不再联网。下载的内容缓存在 `%LOCALAPPDATA%\trackday`（Windows）或 `~/.cache/trackday`（其他系统），大约 27 MB；想换位置就设置环境变量 `TRACKDAY_CACHE_DIR`。

加 `--json` 得到机器可读的结果，加 `--all` 列出数据集里的全部题目。

## 查看一道题

```bash
trackday tasks show humanevalfix/python-0 --tier quick
```

打印题目的说明、两个超时、测试脚本和标准答案的位置，以及在本机上跑它需要什么。这道题不必在档位的选题里。

## 校验题目目录

```bash
trackday tasks validate <题目目录>
```

检查一个题目目录是否完整，一次列出全部问题。退出码 0 表示没有错误，1 表示有错误；只有警告时仍是 0。

## 用自己的题目

题目目录采用 Harbor 的任务格式：`task.toml`、`instruction.md`、`tests/test.sh`，通常还有 `solution/solve.sh` 和 `environment/`。

写一个档位文件指向题目所在的目录：

```toml
name = "mine"
description = "我自己的题目"

[source]
local = "./my-dataset"       # 相对路径按档位文件所在的目录解释

[select]
count = 10                   # 抽多少道。大于题目总数会报错
seed = 0                     # 固定种子，保证每次抽到同一组题

[local]
runtime = "python"
python = "3.12"
deps = ["pytest"]
workspace_from = "environment/workspace"   # 题目目录里作为初始工作目录的部分
workspace_path = "/workspace"              # 它在环境里的路径
tests_path = "/tests"
verifier_logs_path = "/logs/verifier"
```

```bash
trackday tasks list --tier-file mine.toml
```

要用 Harbor registry 里的其他数据集，把 `[source]` 换成一行 `registry = "数据集名@版本"`，例如 `registry = "humanevalfix@1.0"`。

查看内置的档位：

```bash
trackday tasks tiers
```

## 开发

```bash
pip install -e ".[dev]"
python -m pytest -q                  # 不联网的测试
python -m pytest -q -m network       # 对真实题集的联调，需要联网
python -m ruff check . && python -m ruff format --check .
```

设计文档、实施计划和任务清单在 `spec/` 和 `tasks/` 目录下。

## 许可证

MIT
