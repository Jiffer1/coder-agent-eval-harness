"""verify 的五步流程：前提检查、清除旧的 reward 文件、上传 tests/、运行测试脚本、取回、读数。

结果一律用真的本机环境测。调用的顺序、参数和前提检查用一个记录调用的假环境来测。
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from trackday.environment import (
    Environment,
    EnvironmentError,
    EnvironmentInfo,
    ExecResult,
)
from trackday.tasks import Task, parse_task
from trackday.verify import Verdict, VerifierError, verify

SYNTHETIC_TASK = Path(__file__).resolve().parents[1] / "fixtures" / "local-task"
NOOP_TEST_SH = "#!/bin/bash\nexit 0\n"


def synthetic_task(profile) -> Task:
    return parse_task(SYNTHETIC_TASK, profile=profile)


def prepare(environment, task: Task) -> None:
    """把题目的初始工作目录放进环境，相当于试验的 prepare 阶段。"""
    environment.upload_dir(task.path / "environment" / "workspace", "/workspace")


def solve(environment) -> None:
    """套用题目的标准答案，相当于 oracle 跑了一遍。"""
    environment.upload_dir(SYNTHETIC_TASK / "solution", "/solution")
    applied = environment.run_script("/solution/solve.sh", timeout=60)
    assert applied.returncode == 0, applied.stderr


class RecordingEnvironment:
    """把 ``Environment`` 协议的成员都实现出来，只记录调用。

    ``localize`` 给路径加上 ``/host`` 前缀；``exec`` 依次返回 ``exec_results`` 里的结果；
    ``download_dir`` 把 ``downloaded`` 里的文件写进目标目录。``failing`` 指定哪个操作抛
    ``EnvironmentError``。
    """

    def __init__(
        self,
        *,
        exec_results: Sequence[ExecResult] = (),
        downloaded: Mapping[str, bytes] | None = None,
        failing: str | None = None,
    ) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.exec_results = list(exec_results)
        self.downloaded = dict(downloaded or {})
        self.failing = failing
        self.info = EnvironmentInfo(
            mode="fake",
            shell="/fake/bin/bash",
            python="3.12.0",
            python_path="/fake/bin/python",
            venv_path="/fake/venv",
            packages={},
        )

    @property
    def operations(self) -> list[str]:
        return [name for name, _ in self.calls]

    def call(self, name: str, **arguments) -> None:
        self.calls.append((name, arguments))
        if self.failing == name:
            raise EnvironmentError(f"假的 {name} 失败")

    def start(self) -> None:
        self.call("start")

    def stop(self) -> None:
        self.call("stop")

    def exec(self, argv, *, cwd, timeout, env=None, stdin=None, stdout=None, stderr=None):
        self.call("exec", argv=list(argv), cwd=cwd, timeout=timeout)
        if self.exec_results:
            return self.exec_results.pop(0)
        return ExecResult(returncode=0, timed_out=False, duration_sec=0.0, stdout="", stderr="")

    def run_script(self, script, *, timeout, env=None, stdout=None, stderr=None):
        return self.exec(["bash", script], cwd="/", timeout=timeout)

    def upload_dir(self, host_dir, env_path) -> None:
        self.call("upload_dir", host_dir=host_dir, env_path=env_path)

    def download_dir(self, env_path, host_dir) -> None:
        self.call("download_dir", env_path=env_path, host_dir=host_dir)
        Path(host_dir).mkdir(parents=True, exist_ok=True)
        for name, content in self.downloaded.items():
            (Path(host_dir) / name).write_bytes(content)

    def localize(self, text: str) -> str:
        return "/host" + text


def finished(**changes) -> ExecResult:
    fields = {"returncode": 0, "timed_out": False, "duration_sec": 0.0, "stdout": "", "stderr": ""}
    return ExecResult(**{**fields, **changes})


# ---- 真环境：通过和不通过 ----


def test_an_unsolved_task_fails_with_a_real_zero(local_env, tmp_path):
    task = synthetic_task(local_env.profile)
    prepare(local_env.env, task)

    verdict = verify(local_env.env, task, local_env.profile, verifier_dir=tmp_path / "verifier")

    assert isinstance(verdict, Verdict)
    assert verdict.rewards == {"reward": 0.0}
    assert verdict.reward == 0.0
    assert verdict.passed is False
    assert verdict.failure is None
    assert verdict.reason == ""
    assert verdict.source == "reward.txt"
    assert verdict.returncode == 0
    assert verdict.timeout_sec == 60.0


def test_a_solved_task_passes(local_env, tmp_path):
    task = synthetic_task(local_env.profile)
    prepare(local_env.env, task)
    solve(local_env.env)

    verdict = verify(local_env.env, task, local_env.profile, verifier_dir=tmp_path / "verifier")

    assert verdict.rewards == {"reward": 1.0}
    assert verdict.passed is True
    assert verdict.failure is None


def test_the_test_output_and_the_reward_file_are_kept_as_written(local_env, tmp_path):
    task = synthetic_task(local_env.profile)
    prepare(local_env.env, task)
    verifier_dir = tmp_path / "verifier"

    verify(local_env.env, task, local_env.profile, verifier_dir=verifier_dir)
    after_solving = tmp_path / "after-solving"
    solve(local_env.env)
    verify(local_env.env, task, local_env.profile, verifier_dir=after_solving)

    output = (verifier_dir / "test-stdout.txt").read_text(encoding="utf-8")
    assert "answer.py" in output
    assert (verifier_dir / "reward.txt").read_bytes() == b"0\n"
    assert (after_solving / "reward.txt").read_bytes() == b"1\n"


def test_hidden_tests_appear_only_when_verifying(local_env, tmp_path):
    task = synthetic_task(local_env.profile)
    prepare(local_env.env, task)
    # agent 阶段确实用过环境
    solve(local_env.env)

    assert not (local_env.trial / "tests").exists()

    verify(local_env.env, task, local_env.profile, verifier_dir=tmp_path / "verifier")

    assert (local_env.trial / "tests" / "test.sh").is_file()


# ---- 假环境：顺序、参数、前提 ----


def test_the_steps_run_in_order_with_the_right_paths_and_timeouts(
    make_task, make_profile, tmp_path
):
    task = make_task(tmp_path / "task", test_sh=NOOP_TEST_SH)
    fake = RecordingEnvironment(downloaded={"reward.txt": b"1\n"})
    verifier_dir = tmp_path / "verifier"

    verdict = verify(fake, task, make_profile(), verifier_dir=verifier_dir, timeout_sec=7)

    assert fake.operations == ["exec", "upload_dir", "exec", "download_dir"]
    cleanup, run = (arguments for name, arguments in fake.calls if name == "exec")
    shell = ["/fake/bin/bash", "--noprofile", "--norc", "-c"]
    assert cleanup["argv"] == [
        *shell,
        "rm -f -- /host/logs/verifier/reward.txt /host/logs/verifier/reward.json",
    ]
    assert run["argv"] == [
        *shell,
        "(/host/tests/test.sh) > /host/logs/verifier/test-stdout.txt 2>&1",
    ]
    for arguments in (cleanup, run):
        assert arguments["cwd"] == "/workspace"
    assert cleanup["timeout"] == 60.0
    assert run["timeout"] == 7

    uploaded = next(arguments for name, arguments in fake.calls if name == "upload_dir")
    assert uploaded["host_dir"] == task.tests_dir
    assert uploaded["env_path"] == "/tests"
    downloaded = next(arguments for name, arguments in fake.calls if name == "download_dir")
    assert downloaded["env_path"] == "/logs/verifier"
    assert downloaded["host_dir"] == verifier_dir

    assert verdict.rewards == {"reward": 1.0}
    assert verdict.timeout_sec == 7


def test_the_timeout_comes_from_the_task_unless_overridden(make_task, make_profile, tmp_path):
    task = make_task(tmp_path / "task", test_sh=NOOP_TEST_SH)
    without_timeout = replace(task, verifier_timeout_sec=None)

    for candidate, expected in ((task, 60.0), (without_timeout, 600.0)):
        fake = RecordingEnvironment()
        verify(fake, candidate, make_profile(), verifier_dir=tmp_path / "out")
        run = [arguments for name, arguments in fake.calls if name == "exec"][1]
        assert run["timeout"] == expected


def test_an_unsupported_task_is_refused_before_touching_the_environment(
    make_task, make_profile, tmp_path
):
    task = replace(
        make_task(tmp_path / "task", test_sh=NOOP_TEST_SH), unsupported=("多步任务（[[steps]]）",)
    )
    fake = RecordingEnvironment()

    with pytest.raises(VerifierError) as excinfo:
        verify(fake, task, make_profile(), verifier_dir=tmp_path / "out")

    assert "多步任务" in str(excinfo.value)
    assert excinfo.value.path == task.path
    assert fake.calls == []


def test_a_task_without_test_sh_is_refused(make_task, make_profile, tmp_path):
    task = make_task(tmp_path / "task", test_sh=NOOP_TEST_SH)
    elsewhere = tmp_path / "elsewhere"
    fake = RecordingEnvironment()

    with pytest.raises(VerifierError) as excinfo:
        verify(
            fake, replace(task, tests_dir=elsewhere), make_profile(), verifier_dir=tmp_path / "o"
        )

    assert "test.sh" in str(excinfo.value)
    assert fake.calls == []


def test_a_failed_cleanup_stops_the_flow(make_task, make_profile, tmp_path):
    task = make_task(tmp_path / "task", test_sh=NOOP_TEST_SH)
    failure = finished(returncode=1, stderr="rm: cannot remove: Permission denied\n")
    fake = RecordingEnvironment(exec_results=[failure])

    with pytest.raises(VerifierError) as excinfo:
        verify(fake, task, make_profile(), verifier_dir=tmp_path / "out")

    assert "Permission denied" in str(excinfo.value)
    assert fake.operations == ["exec"]


def test_environment_errors_pass_through(make_task, make_profile, tmp_path):
    task = make_task(tmp_path / "task", test_sh=NOOP_TEST_SH)
    fake = RecordingEnvironment(failing="upload_dir")

    with pytest.raises(EnvironmentError):
        verify(fake, task, make_profile(), verifier_dir=tmp_path / "out")

    # 上传那一步记下了调用然后抛错；后面的运行和取回都没有发生
    assert fake.operations == ["exec", "upload_dir"]


def test_the_fake_environment_satisfies_the_contract():
    assert isinstance(RecordingEnvironment(), Environment)
