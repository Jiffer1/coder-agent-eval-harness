"""夹具本身的检查：造出来的合成题是合法的，环境用的是整个会话只建一次的 venv。"""

from pathlib import Path

TEST_SH = "#!/bin/bash\necho 1 > /logs/verifier/reward.txt\n"


def test_make_task_builds_a_valid_task(tmp_path: Path, make_task):
    directory = tmp_path / "task"

    task = make_task(directory, test_sh=TEST_SH, workspace={"answer.py": "x = 1\n"})

    assert task.unsupported == ()
    assert task.path == directory
    assert task.verifier_timeout_sec == 60.0
    assert (task.tests_dir / "test.sh").is_file()
    written = (
        "task.toml",
        "instruction.md",
        "tests/test.sh",
        "environment/workspace/answer.py",
    )
    for relative in written:
        assert b"\r" not in (directory / relative).read_bytes(), relative
    assert (directory / "tests" / "test.sh").read_bytes() == TEST_SH.encode("utf-8")


def test_make_task_can_supply_task_toml(tmp_path: Path, make_task):
    task = make_task(
        tmp_path / "task",
        test_sh=TEST_SH,
        task_toml='version = "1.0"\n[verifier]\ntimeout_sec = 5\n',
    )

    assert task.unsupported == ()
    assert task.verifier_timeout_sec == 5.0


def test_local_env_is_started_on_the_session_venv(local_env, bare_venv):
    assert local_env.trial.is_dir()
    assert local_env.env.info.venv_path == str(bare_venv.venv.path)
    assert (local_env.trial / "workspace").is_dir()
    assert (local_env.trial / "logs" / "verifier").is_dir()
    assert not (local_env.trial / "tests").exists()


def test_the_bare_venv_is_built_once_per_session(bare_venv):
    assert len(bare_venv.calls) == 1
