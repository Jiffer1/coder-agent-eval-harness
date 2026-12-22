"""解析 Harbor 格式的任务目录。

题目目录是第三方数据：这里只按固定的相对路径读已知文件，不执行其中任何内容。
``task.toml`` 是「窄读取」，只取关心的键，其余忽略，这样 Harbor 以后加字段也不会弄坏这里。
"""

import tomllib
from pathlib import Path

from trackday.tasks.model import (
    LocalProfile,
    LocalSource,
    Task,
    TaskFormatError,
    TaskSource,
)

CONFIG_NAME = "task.toml"
INSTRUCTION_NAME = "instruction.md"
TEST_SCRIPT_NAME = "tests/test.sh"
# Harbor 按 .sh 优先于 .bat 发现脚本。MVP 只认 .sh，但只有 .bat 的题目要能被解析出来并标记。
TEST_SCRIPT_NAMES = ("tests/test.sh", "tests/test.bat")
SOLVE_SCRIPT_NAME = "solution/solve.sh"

# verifier 没写 timeout_sec 时的默认值，与 Harbor 的默认值相同。
DEFAULT_VERIFIER_TIMEOUT_SEC = 600.0

# 大小换算成 MB，与 Harbor 的规则一致，结果取整。
_MB_PER_UNIT = {"K": 1 / 1024, "M": 1, "G": 1024}


def _inside(task_dir: Path, relative: str) -> Path:
    """返回任务目录内一个文件的真实路径。

    解析后的路径必须仍在任务目录里，防着指向目录外的符号链接。
    """
    path = task_dir / relative
    if not path.is_file():
        raise TaskFormatError("缺少必需文件", path=path, field=relative)
    resolved = path.resolve()
    if not resolved.is_relative_to(task_dir.resolve()):
        raise TaskFormatError("文件指向任务目录之外", path=path, field=relative)
    return resolved


def _read_config(task_dir: Path) -> tuple[dict[str, object], Path]:
    config_path = _inside(task_dir, CONFIG_NAME)
    try:
        with config_path.open("rb") as handle:
            config = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        # 解析器的说明自带出错行号，原样保留。
        raise TaskFormatError(f"无法解析：{exc}", path=config_path, field=CONFIG_NAME) from None
    return config, config_path


def read_metadata(task_dir: Path) -> dict[str, object]:
    """只读 task.toml 里的 metadata，不要求目录完整。用于先筛选、后下载。

    Raises:
        TaskFormatError: 没有 task.toml，或它无法解析。
    """
    config, _ = _read_config(Path(task_dir))
    return _metadata_of(config)


def _metadata_of(config: dict[str, object]) -> dict[str, object]:
    """metadata 是自由字典，里面的键原样保留；它不是表时当作空。"""
    metadata = config.get("metadata", {})
    return dict(metadata) if isinstance(metadata, dict) else {}


def _table(config: dict[str, object], key: str, *, config_path: Path) -> dict[str, object]:
    value = config.get(key, {})
    if not isinstance(value, dict):
        raise TaskFormatError(f"[{key}] 必须是一个表", path=config_path, field=key)
    return value


def _number(section: dict[str, object], key: str, *, config_path: Path) -> float | None:
    value = section.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TaskFormatError(f"必须是数字，实际是 {value!r}", path=config_path, field=key)
    return float(value)


def _size_mb(section: dict[str, object], key: str, *, config_path: Path) -> int | None:
    """接受新写法的整数 MB，或旧写法的 '2G'、'512M'。"""
    value = section.get(key)
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().upper()
        if text and text[-1] in _MB_PER_UNIT:
            try:
                megabytes = float(text[:-1]) * _MB_PER_UNIT[text[-1]]
            except ValueError:
                pass
            else:
                return int(megabytes)
    raise TaskFormatError(
        f"无法解析大小 {value!r}，应形如 2048 或 '2G'", path=config_path, field=key
    )


def _current_or_legacy(section: dict[str, object], current: str, legacy: str) -> object:
    return section.get(current, section.get(legacy))


def _unsupported_reasons(
    task_dir: Path, config: dict[str, object], profile: LocalProfile | None
) -> list[str]:
    """列出本机模式跑不了这道题的原因。解析照常完成，只是标记出来。"""
    reasons: list[str] = []
    if config.get("steps"):
        reasons.append("多步任务（[[steps]]）本机模式不支持")
    verifier = config.get("verifier")
    if isinstance(verifier, dict) and (
        verifier.get("environment_mode") == "separate" or "environment" in verifier
    ):
        reasons.append("需要独立的判定环境，本机模式不支持")
    # Harbor 会把 [verifier.env] 里的变量传给判定脚本；本机模式没有实现这一步。
    if isinstance(verifier, dict) and verifier.get("env"):
        reasons.append("用到了 [verifier.env]，本机模式不支持")
    environment = config.get("environment")
    if isinstance(environment, dict) and str(environment.get("os", "")).lower() == "windows":
        reasons.append("目标系统是 Windows 容器，本机模式不支持")
    if not (task_dir / TEST_SCRIPT_NAME).is_file():
        reasons.append("只有 .bat 脚本，本机模式不支持")
    if profile is not None:
        workspace = task_dir / profile.workspace_from
        if not workspace.is_dir():
            reasons.append(f"档位要求的工作目录 {profile.workspace_from} 不存在")
        elif not workspace.resolve().is_relative_to(task_dir.resolve()):
            reasons.append(f"档位要求的工作目录 {profile.workspace_from} 指向任务目录之外")
    return reasons


def parse_task(
    task_dir: Path,
    *,
    profile: LocalProfile | None = None,
    source: TaskSource | None = None,
) -> Task:
    """解析一个 Harbor 格式的任务目录。

    不执行目录里的任何文件。不认识的 task.toml 字段会被忽略。

    Raises:
        TaskFormatError: 缺少必需文件，或 task.toml 无法解析。
    """
    task_dir = Path(task_dir)
    config, config_path = _read_config(task_dir)
    instruction_path = _inside(task_dir, INSTRUCTION_NAME)
    instruction = instruction_path.read_text(encoding="utf-8")
    if not instruction.strip():
        raise TaskFormatError("题目说明是空的", path=instruction_path, field=INSTRUCTION_NAME)
    # 判定脚本的内容归 verify 模块管，这里只确认它存在。只有 .bat 的题目格式合法，
    # 但本机模式跑不了，由 unsupported 标记；两种都没有才算不合法。
    has_test_script = any((task_dir / name).is_file() for name in TEST_SCRIPT_NAMES)
    if not has_test_script:
        raise TaskFormatError(
            "缺少必需文件", path=task_dir / TEST_SCRIPT_NAME, field=TEST_SCRIPT_NAME
        )

    metadata = _metadata_of(config)
    agent = _table(config, "agent", config_path=config_path)
    verifier = _table(config, "verifier", config_path=config_path)
    environment = _table(config, "environment", config_path=config_path)

    verifier_timeout = _number(verifier, "timeout_sec", config_path=config_path)
    solution_script = task_dir / SOLVE_SCRIPT_NAME

    dataset = source.dataset if source is not None else "local"
    return Task(
        id=f"{dataset}/{task_dir.name}",
        name=task_dir.name,
        dataset=dataset,
        path=task_dir,
        instruction=instruction,
        agent_timeout_sec=_number(agent, "timeout_sec", config_path=config_path),
        verifier_timeout_sec=(
            DEFAULT_VERIFIER_TIMEOUT_SEC if verifier_timeout is None else verifier_timeout
        ),
        tests_dir=task_dir / "tests",
        solution_script=solution_script if solution_script.is_file() else None,
        metadata=dict(metadata),
        source=source if source is not None else LocalSource(path=task_dir, dataset="local"),
        unsupported=tuple(_unsupported_reasons(task_dir, config, profile)),
        cpus=_number(environment, "cpus", config_path=config_path),
        memory_mb=_size_mb(environment, "memory_mb", config_path=config_path)
        if "memory_mb" in environment
        else _size_mb(environment, "memory", config_path=config_path),
        storage_mb=_size_mb(environment, "storage_mb", config_path=config_path)
        if "storage_mb" in environment
        else _size_mb(environment, "storage", config_path=config_path),
    )
