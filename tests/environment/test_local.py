"""本机模式的 environment：建立、启动、停止、上传、下载、文本改写。"""

import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from trackday.environment import EnvironmentError, open_local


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
