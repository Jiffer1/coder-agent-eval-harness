# Capability Map: 本机直跑的 coding agent 评测 harness（V1）

状态：已批准（2026-12-21）。提出于 2026-12-21。MVP 即本图的 V1 范围。

## 一句话目标

用户 clone 下来，不装 Docker，用自己已经装好的 agent，在十几分钟内、以可控的 token 消耗得到一份有原始记录支撑的成绩，并且之后能原样扩展到 Docker 里跑重型题集。

## 模块表

| Module id | 职责 | 依赖 |
|---|---|---|
| `tasks` | 题目模型与来源。解析 Harbor 任务目录（`task.toml`、`instruction.md`、`environment/`、`tests/`、`solution/`）；三种来源：本地目录、Harbor registry（按 commit 下载并缓存）、内置的 quick 档；档位用「筛选条件加固定种子」定义；题目在本机运行所需的补充信息（运行时、依赖、工作目录）作为档位数据维护 | — |
| `environment` | 执行环境的契约与 local 实现。契约是六个操作：`start`、`exec`、`run_script`、`upload_dir`、`download_dir`、`stop`，外加「环境内路径」的表示。local 实现负责：试验目录、按依赖哈希缓存的 venv、POSIX shell 探测、容器路径改写、跨平台的超时与进程树终止 | `tasks` |
| `agent` | 被测 agent 的接入。YAML 规格模型；CLI runner（prompt 传入方式、环境变量与密钥引用、限额）；输出解析器（Claude Code 的 stream-json、Codex 的 JSONL、通用文本）归一成运行摘要；错误特征到失败分类的映射；内置 oracle 与空跑两种特殊 agent；每个适配器的契约测试 | `environment` |
| `verify` | 判定。采用 Harbor 契约：判定前才注入 `tests/`，跑 `tests/test.sh`，读 `reward.txt` 或 `reward.json`；运行前清除旧文件，拒绝空文件、非数值和 NaN/Inf；保存原始输出 | `environment`、`tasks` |
| `trial` | 一次尝试的状态机：prepare → agent → verify → record → teardown。结果模型与失败分类：agent 失败、API 故障、限流、环境故障、判定器故障、配置错误、预算耗尽 | `tasks`、`environment`、`agent`、`verify` |
| `run` | 运行编排。manifest；「题目 × agent × 采样」的展开；并发调度；预算（token 与时长两种计量，不换算成金额）；限流时暂停并自动续跑；断点续跑；`results.jsonl`；聚合成报告；两次运行的对比 | `trial` |
| `cli` | 命令面与配置：`doctor`、`tasks`、`agents`、`run`、`report` | `tasks`、`agent`、`trial`、`run` |

## 构建顺序

```
tasks → environment → agent ┐
                           ├→ trial → run → cli
                 verify ────┘
```

`agent` 与 `verify` 都只依赖 `environment`，可以并行做。`trial` 是第一个把所有部分串起来的模块，`tasks validate`（oracle 必须通过、空跑必须不通过）是它的验收方式，这一步不需要花 API 钱。

## 跨模块规则

这些规则是为了不把本机模式写死。任何一条被违反，Docker 扩展就要改到核心模块。

1. 只有 `environment` 知道代码跑在本机还是容器里。
2. 模块之间只传「环境内路径」，不假设它等于宿主机路径。把环境内路径换成宿主机路径只有 `environment` 能做。
3. agent 一律通过 `environment.exec` 启动。本机模式下它就是在宿主机上起进程。
4. 判定只有一条路径：跑题目自带的测试脚本，读 reward 文件。题目没有测试脚本就不支持。
5. 隐藏测试在 agent 阶段结束之前不进入环境。
6. 编排与报告只读结构化结果（`result.json`、`results.jsonl`），不解析日志。
7. 核心不引入模型客户端、价目表、数据库和常驻服务。
8. 消耗只用 token 和时长两种计量。结构化结果里不出现货币金额，也不内置 token 到金额的换算；各解析器负责把 agent 的口径换算成统一口径，不重复计算。

## 延后的模块

| Module id | 职责 | 依赖 | 延后原因 |
|---|---|---|---|
| `environment-docker` | Docker 实现：起停容器、`exec`、文件上传下载、资源上限、镜像生命周期、agent 的预打包与安装 | `environment`、`agent` | 属于深档，需要 Docker 和镜像源，先把本机档做通 |
| `audit` | 判定器审计：截断 oracle 解答、已知错误解探针 | `trial`、`verify` | 是亮点而不是地基，V1 先保证跑通 |
| `stats` | 置信区间与配对比较 | `run` | V1 的题量太小，统计检验意义有限 |
| 更多 agent | Codex 等适配器 | `agent` | 先用 Claude Code 把 YAML 结构打磨稳，加 agent 是加数据不是加代码 |
