"""被测命令和两种基准 agent 的执行入口。"""

import math
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from trackday.environment import Environment, EnvPath, ExecResult
from trackday.errors import TrackdayError


@dataclass(frozen=True)
class CommandAgent:
    name: str
    argv: tuple[str, ...]
    parser: str = "text"
    env_refs: tuple[tuple[str, str], ...] = ()
    timeout_sec: float | None = None

    @classmethod
    def load(cls, path: Path) -> "CommandAgent":
        try:
            with path.open("rb") as stream:
                spec = tomllib.load(stream)
        except (OSError, ValueError) as exc:
            raise TrackdayError(f"读取 agent 配置失败：{exc}", path=path) from exc
        name, argv = spec.get("name"), spec.get("argv")
        if not isinstance(name, str) or not name.strip() or name in {"oracle", "empty"}:
            raise TrackdayError("需要非空且非保留的名称", path=path, field="name")
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
            raise TrackdayError("需要字符串参数数组", path=path, field="argv")
        if not argv[0].strip() or any("\0" in arg for arg in argv):
            raise TrackdayError("命令名为空或参数含 NUL", path=path, field="argv")
        parser = spec.get("parser", "text")
        if parser not in ("claude", "codex", "text"):
            raise TrackdayError("未知输出格式", path=path, field="parser")
        refs = spec.get("env_refs", {})
        if not isinstance(refs, dict) or not all(
            isinstance(v, str) and k.isidentifier() and v.isidentifier() for k, v in refs.items()
        ):
            raise TrackdayError("需要环境变量名映射", path=path, field="env_refs")
        limit = spec.get("timeout_sec")
        if limit is not None and (
            type(limit) not in (float, int) or not math.isfinite(limit) or limit <= 0
        ):
            raise TrackdayError("需要有限正数", path=path, field="timeout_sec")
        return cls(name, tuple(argv), parser, tuple(sorted(refs.items())), limit)


def run_agent(
    agent: CommandAgent | str,
    environment: Environment,
    *,
    workspace: EnvPath,
    instruction: str,
    timeout: float,
    solution: Path | None = None,
    stdout: Path | None = None,
    stderr: Path | None = None,
) -> ExecResult:
    """在已启动的环境中运行一次，调用方负责判定和清理。"""
    if not math.isfinite(timeout) or timeout <= 0:
        raise TrackdayError("超时必须是有限正数", field="timeout")
    if agent == "oracle":
        if solution is None or not solution.is_file():
            raise TrackdayError("oracle 需要标准答案脚本", path=solution)
        environment.upload_dir(solution.parent, EnvPath("/solution"))
        return environment.run_script(
            EnvPath(f"/solution/{solution.name}"), timeout=timeout, stdout=stdout, stderr=stderr
        )
    variables = {}
    if agent == "empty":
        argv = (environment.info.shell, "--noprofile", "--norc", "-c", "exit 0")
        prompt = None
    elif isinstance(agent, CommandAgent):
        argv = agent.argv
        prompt = environment.localize(instruction)
        if agent.timeout_sec is not None:
            timeout = min(timeout, agent.timeout_sec)
        for key, source in agent.env_refs:
            if source not in os.environ:
                raise TrackdayError("缺少环境变量", field=source)
            variables[key] = os.environ[source]
    else:
        raise TrackdayError(f"未知的内置 agent：{agent}")
    return environment.exec(
        argv,
        cwd=workspace,
        timeout=timeout,
        stdin=prompt,
        env=variables,
        stdout=stdout,
        stderr=stderr,
    )
