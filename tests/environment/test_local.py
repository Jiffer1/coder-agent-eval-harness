"""本机模式的 environment：建立、启动、停止、上传、下载、文本改写，以及运行命令和脚本。"""

import os
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from trackday.environment import Environment, EnvironmentError, open_local

SYNTHETIC_TASK = Path(__file__).resolve().parents[1] / "fixtures" / "local-task"


def host(trial: Path, *parts: str) -> str:
    return "/".join([trial.as_posix(), *parts])


@pytest.fixture
def trial(tmp_path) -> Path:
    return tmp_path / "trial"


def started(trial: Path, profile, cache):
    environment = open_local(trial, profile, cache_dir=cache)
    environment.start()
    return environment


def test_start_creates_the_declared_dirs_and_fills_in_info(trial, make_profile, bare_venv):
    environment = started(trial, make_profile(), bare_venv.cache)

    assert (trial / "workspace").is_dir()
    assert (trial / "logs" / "verifier").is_dir()
    info = environment.info
    assert info.mode == "local"
    assert info.python == ".".join(map(str, sys.version_info[:3]))
    assert info.python_path == str(bare_venv.interpreter)
    assert Path(info.venv_path) == bare_venv.venv.path
    assert info.packages == {}
    assert "bash" in info.shell.lower()


def test_starting_twice_changes_nothing(trial, make_profile, bare_venv):
    environment = started(trial, make_profile(), bare_venv.cache)
    before = environment.info

    environment.start()

    assert environment.info == before
    assert sorted(p.name for p in trial.iterdir()) == ["logs", "workspace"]


def test_operations_before_start_are_refused(trial, make_profile):
    environment = open_local(trial, make_profile(), cache_dir=trial.parent / "cache")

    for call in (
        lambda: environment.upload_dir(trial.parent, "/tests"),
        lambda: environment.download_dir("/tests", trial.parent / "out"),
        lambda: environment.localize("/workspace"),
        lambda: environment.exec(["cmd"], cwd="/workspace", timeout=1),
        lambda: environment.run_script("/tests/test.sh", timeout=1),
        lambda: environment.info,
    ):
        with pytest.raises(EnvironmentError):
            call()


def test_after_stop_the_environment_is_dead_but_stop_can_be_repeated(
    trial, make_profile, bare_venv
):
    environment = started(trial, make_profile(), bare_venv.cache)

    environment.stop()
    environment.stop()

    for call in (
        lambda: environment.start(),
        lambda: environment.upload_dir(trial.parent, "/tests"),
        lambda: environment.localize("/workspace"),
        lambda: environment.exec(["cmd"], cwd="/workspace", timeout=1),
        lambda: environment.run_script("/tests/test.sh", timeout=1),
        lambda: environment.info,
    ):
        with pytest.raises(EnvironmentError):
            call()


def test_a_trial_dir_with_a_space_in_it_is_refused(tmp_path, make_profile):
    bad = tmp_path / "with space"

    with pytest.raises(EnvironmentError) as excinfo:
        open_local(bad, make_profile())
    assert str(bad) in str(excinfo.value)
    assert not bad.exists()


def test_a_trial_dir_that_already_holds_something_is_refused_at_start(
    trial, make_profile, bare_venv
):
    trial.mkdir()
    (trial / "leftover.txt").write_text("x", encoding="utf-8")
    environment = open_local(trial, make_profile(), cache_dir=bare_venv.cache)

    with pytest.raises(EnvironmentError) as excinfo:
        environment.start()
    assert str(trial) in str(excinfo.value)


def test_only_python_is_supported(tmp_path, make_profile):
    with pytest.raises(EnvironmentError) as excinfo:
        open_local(tmp_path / "trial", replace(make_profile(), runtime="node"))
    assert "node" in str(excinfo.value)


def test_an_empty_existing_trial_dir_is_fine(trial, make_profile, bare_venv):
    trial.mkdir()
    started(trial, make_profile(), bare_venv.cache)
    assert (trial / "workspace").is_dir()


def test_upload_rewrites_and_download_copies(trial, make_profile, bare_venv, tmp_path):
    environment = started(trial, make_profile(), bare_venv.cache)
    source = tmp_path / "source"
    source.mkdir()
    (source / "t.py").write_text('run("/workspace/Python__0.py")\n', encoding="utf-8", newline="\n")

    environment.upload_dir(source, "/tests")
    out = tmp_path / "out"
    environment.download_dir("/tests", out)

    expected = f'run("{host(trial, "workspace")}/Python__0.py")\n'.encode()
    assert (out / "t.py").read_bytes() == expected
    assert (trial / "tests" / "t.py").read_bytes() == expected


def test_localize_rewrites_every_declared_path(trial, make_profile, bare_venv):
    environment = started(trial, make_profile(), bare_venv.cache)

    text = environment.localize("cd /workspace && pytest /tests/test_outputs.py")

    assert text == f"cd {host(trial, 'workspace')} && pytest {host(trial, 'tests')}/test_outputs.py"


def test_an_env_path_that_escapes_is_refused(trial, make_profile, bare_venv, tmp_path):
    environment = started(trial, make_profile(), bare_venv.cache)
    source = tmp_path / "source"
    source.mkdir()

    with pytest.raises(EnvironmentError):
        environment.upload_dir(source, "/workspace/../../x")


def test_downloading_something_that_is_not_there_is_an_error(
    trial, make_profile, bare_venv, tmp_path
):
    environment = started(trial, make_profile(), bare_venv.cache)

    with pytest.raises(EnvironmentError) as excinfo:
        environment.download_dir("/nowhere", tmp_path / "out")
    assert "/nowhere" in str(excinfo.value)


def test_the_child_environment_puts_the_venv_first(trial, make_profile, bare_venv):
    environment = started(trial, make_profile(), bare_venv.cache)

    child_env = environment._child_environment()

    assert child_env["PYTHONUTF8"] == "1"
    assert child_env["PATH"].split(os.pathsep)[0] == str(bare_venv.venv.bin_dir)
    assert os.environ["PATH"] in child_env["PATH"]


# ---- 运行命令和脚本 ----


@pytest.fixture
def demo_env(trial, demo_venv):
    """已经启动的环境，它的 venv 里有一个假的 pytest。"""
    environment = open_local(trial, demo_venv.profile, cache_dir=demo_venv.cache)
    environment.start()
    yield environment
    environment.stop()


def upload_scripts(environment, tmp_path: Path, **scripts: bytes) -> None:
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir(exist_ok=True)
    for name, content in scripts.items():
        (scripts_dir / name).write_bytes(content)
    environment.upload_dir(scripts_dir, "/tests")


def normalized(text: str) -> str:
    return os.path.normcase(os.path.normpath(text.strip()))


def reward_of(environment, tmp_path: Path) -> str:
    logs = tmp_path / "verifier-logs"
    shutil.rmtree(logs, ignore_errors=True)
    environment.download_dir("/logs/verifier", logs)
    return (logs / "reward.txt").read_text(encoding="utf-8").strip()


def test_local_environment_satisfies_the_contract(demo_env):
    assert isinstance(demo_env, Environment)


def test_exec_runs_python_from_the_venv(demo_env, demo_venv):
    result = demo_env.exec(
        ["python", "-c", "import sys; print(sys.prefix)"], cwd="/workspace", timeout=60
    )

    assert result.returncode == 0, result.stderr
    assert normalized(result.stdout) == normalized(str(demo_venv.venv.path))


@pytest.mark.skipif(sys.platform != "win32", reason="python3.exe 是 Windows 上才需要补的")
def test_python3_also_lands_in_the_venv(demo_env, demo_venv):
    result = demo_env.exec(
        ["python3", "-c", "import sys; print(sys.prefix)"], cwd="/workspace", timeout=60
    )

    assert result.returncode == 0, result.stderr
    assert normalized(result.stdout) == normalized(str(demo_venv.venv.path))


def test_pytest_on_the_path_is_the_one_in_the_venv(demo_env, demo_venv, tmp_path):
    upload_scripts(demo_env, tmp_path, **{"which.sh": b"command -v pytest\n"})

    result = demo_env.run_script("/tests/which.sh", timeout=60)

    assert result.returncode == 0, result.stderr
    assert demo_venv.venv.path.name in result.stdout
    assert "pytest" in result.stdout


def test_run_script_runs_in_the_workspace(demo_env, tmp_path):
    upload_scripts(demo_env, tmp_path, **{"check.sh": b"test -f marker.txt\n"})
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "marker.txt").write_text("here", encoding="utf-8")
    demo_env.upload_dir(workspace, "/workspace")

    result = demo_env.run_script("/tests/check.sh", timeout=60)

    assert result.returncode == 0, result.stderr


def test_a_crlf_shell_script_runs_after_upload(demo_env, tmp_path):
    upload_scripts(demo_env, tmp_path, **{"crlf.sh": b"echo ok\r\nexit 0\r\n"})

    result = demo_env.run_script("/tests/crlf.sh", timeout=60)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "ok\n"


def test_errors_name_the_path_that_is_wrong(demo_env):
    with pytest.raises(EnvironmentError) as excinfo:
        demo_env.exec(["python", "-c", "pass"], cwd="/nowhere", timeout=60)
    assert "/nowhere" in str(excinfo.value)

    with pytest.raises(EnvironmentError) as excinfo:
        demo_env.run_script("/tests/nope.sh", timeout=60)
    assert "/tests/nope.sh" in str(excinfo.value)


def test_exec_writes_output_files_and_passes_extra_env(demo_env, tmp_path):
    out, err = tmp_path / "out.log", tmp_path / "err.log"
    script = "import os, sys; print(os.environ['TRACKDAY_MARKER']); sys.exit(7)"

    result = demo_env.exec(
        ["python", "-c", script],
        cwd="/workspace",
        timeout=60,
        env={"TRACKDAY_MARKER": "seen"},
        stdout=out,
        stderr=err,
    )

    assert result.returncode == 7
    assert result.stdout == ""
    assert result.stderr == ""
    assert out.read_text(encoding="utf-8") == "seen\n"


def test_a_timed_out_command_reports_it(demo_env):
    result = demo_env.exec(
        ["python", "-c", "import time; time.sleep(30)"], cwd="/workspace", timeout=1
    )

    assert result.timed_out is True
    assert result.returncode is None


def test_a_synthetic_task_runs_end_to_end(demo_env, tmp_path):
    demo_env.upload_dir(SYNTHETIC_TASK / "environment" / "workspace", "/workspace")
    demo_env.upload_dir(SYNTHETIC_TASK / "tests", "/tests")

    first = demo_env.run_script("/tests/test.sh", timeout=60)

    assert first.returncode == 0, first.stderr
    assert reward_of(demo_env, tmp_path) == "0"

    demo_env.upload_dir(SYNTHETIC_TASK / "solution", "/solution")
    applied = demo_env.run_script("/solution/solve.sh", timeout=60)
    again = demo_env.run_script("/tests/test.sh", timeout=60)

    assert applied.returncode == 0, applied.stderr
    assert again.returncode == 0, again.stderr
    assert reward_of(demo_env, tmp_path) == "1"


def test_stop_kills_what_a_script_left_behind(
    trial, demo_venv, tmp_path, wait_for_sleep, sleep_baseline
):
    environment = open_local(trial, demo_venv.profile, cache_dir=demo_venv.cache)
    environment.start()
    upload_scripts(environment, tmp_path, **{"bg.sh": b"sleep 60 & exit 0\n"})

    result = environment.run_script("/tests/bg.sh", timeout=60)

    assert result.returncode == 0, result.stderr
    assert wait_for_sleep(sleep_baseline + 1) == sleep_baseline + 1

    environment.stop()

    assert wait_for_sleep(sleep_baseline) == sleep_baseline
