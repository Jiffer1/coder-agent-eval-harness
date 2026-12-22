"""判定流程：清除旧的 reward 文件、上传 ``tests/``、运行测试脚本、取回判定目录、读数。

只调用 ``Environment`` 的操作，不知道环境是本机还是容器。经手的宿主机路径只有三个：
``task.path``、``task.tests_dir`` 和调用方给的 ``verifier_dir``。
"""

import shlex
from pathlib import Path

from trackday.environment import Environment, EnvPath, ExecResult
from trackday.errors import TrackdayError
from trackday.tasks import LocalProfile, Task
from trackday.tasks.harbor_task import DEFAULT_VERIFIER_TIMEOUT_SEC
from trackday.verify.reward import (
    REWARD_JSON_NAME,
    REWARD_TEXT_NAME,
    Verdict,
    read_verdict,
)

TEST_OUTPUT_NAME = "test-stdout.txt"
CLEANUP_TIMEOUT_SEC = 60.0
_ERROR_TAIL = 300
_SHELL_OPTIONS = ("--noprofile", "--norc")


class VerifierError(TrackdayError):
    """判定没有做成：题目在本机模式不支持，或者判定的前置步骤失败。"""


def verify(
    env: Environment,
    task: Task,
    profile: LocalProfile,
    *,
    verifier_dir: Path,
    timeout_sec: float | None = None,
) -> Verdict:
    """在 agent 阶段结束之后判定一道题。

    把题目的 ``tests/`` 放进环境，运行 ``tests/test.sh``，读它写出的 reward 文件。
    测试脚本的输出和 reward 文件原样保存在 ``verifier_dir`` 里。

    Raises:
        VerifierError: 题目在本机模式不支持，``tests/test.sh`` 不存在，
            或者清除旧的 reward 文件失败。
        EnvironmentError: 环境没有 ``start()``，或者环境里的操作失败。
    """
    _check(task)
    timeout = _timeout(task, timeout_sec)
    workspace = EnvPath(profile.workspace_path)
    logs = profile.verifier_logs_path.rstrip("/")

    cleaned = _run(env, _cleanup_command(env, logs), workspace, CLEANUP_TIMEOUT_SEC)
    if cleaned.timed_out or cleaned.returncode != 0:
        detail = "超时" if cleaned.timed_out else _tail(cleaned.stderr)
        raise VerifierError(
            f"清除旧的 reward 文件失败：{detail or f'退出码 {cleaned.returncode}'}",
            field=profile.verifier_logs_path,
        )

    env.upload_dir(task.tests_dir, EnvPath(profile.tests_path))
    script = env.localize(f"{profile.tests_path.rstrip('/')}/test.sh")
    output = env.localize(f"{logs}/{TEST_OUTPUT_NAME}")
    run = _run(env, f"({shlex.quote(script)}) > {shlex.quote(output)} 2>&1", workspace, timeout)

    env.download_dir(EnvPath(profile.verifier_logs_path), Path(verifier_dir))
    return read_verdict(Path(verifier_dir), run, timeout_sec=timeout)


def _check(task: Task) -> None:
    """前提检查。不满足时还没有碰过环境。"""
    if task.unsupported:
        raise VerifierError(
            "这道题在本机模式下不支持：" + "；".join(task.unsupported), path=task.path
        )
    script = task.tests_dir / "test.sh"
    if not script.is_file():
        raise VerifierError("题目没有 tests/test.sh，无法判定", path=script)


def _timeout(task: Task, override: float | None) -> float:
    if override is not None:
        return override
    if task.verifier_timeout_sec is not None:
        return task.verifier_timeout_sec
    return DEFAULT_VERIFIER_TIMEOUT_SEC


def _cleanup_command(env: Environment, logs: str) -> str:
    """Harbor 的做法：只删两个 reward 文件，判定目录里的其他东西不动。"""
    rewards = [
        shlex.quote(env.localize(f"{logs}/{name}")) for name in (REWARD_TEXT_NAME, REWARD_JSON_NAME)
    ]
    return "rm -f -- " + " ".join(rewards)


def _run(env: Environment, command: str, cwd: EnvPath, timeout: float) -> ExecResult:
    """用环境的 shell 执行一条命令字符串。"""
    return env.exec([env.info.shell, *_SHELL_OPTIONS, "-c", command], cwd=cwd, timeout=timeout)


def _tail(text: str) -> str:
    stripped = text.strip()
    return stripped[-_ERROR_TAIL:] if stripped else ""
