# trackday

Lightweight harness to evaluate coding agents, pure program verification, no built-in LLM.

把 coding agent 放到公开赛道上计时：用公开题集评测你自己的 agent，读数是 token、时长和通过数。

> **开发中。** 目前完成了 `tasks` 模块（取题、看题、校验题目）、`environment` 模块（在本机上为题目准备运行环境）和 `verify` 模块（跑题目自带的测试，读出 reward）。后两个目前只有库，还没有对应的命令。运行 agent 还没有实现，**现在还不能跑评测**。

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

## 列出题目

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
