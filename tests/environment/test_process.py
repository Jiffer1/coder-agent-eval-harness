"""进程启动：输出、超时、进程树。用真的 bash 和真的 sleep 测。"""

import os
import sys
import time

import pytest

from trackday.environment import EnvironmentError, process

TREE_SCRIPT = "sleep 60 & ( sleep 60 & ) ; echo before; sleep 60"


def run(argv, tmp_path, **overrides):
    options = {
        "cwd": tmp_path,
        "env": dict(os.environ),
        "stdin": None,
        "stdout": None,
        "stderr": None,
        "timeout": 30,
    }
    options.update(overrides)
    return process.run_process(argv, **options)


def settled(sleep_count, expected: int, seconds: float = 5.0) -> int:
    """等系统里 sleep 的数量稳定下来，返回最后的数量。查询本身有延迟，所以要等。"""
    deadline = time.perf_counter() + seconds
    count = sleep_count()
    while count != expected and time.perf_counter() < deadline:
        time.sleep(0.1)
        count = sleep_count()
    return count


def test_exit_code_and_output_are_reported(shell, tmp_path):
    result, tree = run([str(shell), "-c", "echo hi; echo err >&2; exit 3"], tmp_path)

    assert result.returncode == 3
    assert result.stdout == "hi\n"
    assert result.stderr == "err\n"
    assert result.timed_out is False
    assert result.duration_sec >= 0
    assert tree is not None


def test_stdin_text_is_delivered(shell, tmp_path):
    result, _ = run([str(shell), "-c", "cat"], tmp_path, stdin="hello\n")
    assert result.stdout == "hello\n"


def test_env_and_cwd_take_effect(shell, tmp_path):
    env = dict(os.environ, TRACKDAY_TEST_MARKER="from-env")
    script = 'echo x > "$PWD/created.txt"; echo "$TRACKDAY_TEST_MARKER"'

    result, _ = run([str(shell), "-c", script], tmp_path, env=env)

    assert (tmp_path / "created.txt").read_text(encoding="utf-8") == "x\n"
    assert result.stdout == "from-env\n"


def test_output_files_receive_raw_bytes_and_the_result_stays_empty(shell, tmp_path):
    out, err = tmp_path / "out.log", tmp_path / "err.log"

    result, _ = run(
        [str(shell), "-c", "echo hi; echo err >&2"],
        tmp_path,
        stdout=out,
        stderr=err,
    )

    assert out.read_bytes() == b"hi\n"
    assert err.read_bytes() == b"err\n"
    assert result.stdout == ""
    assert result.stderr == ""


def test_output_that_is_not_utf8_becomes_replacement_characters(shell, tmp_path):
    result, _ = run([str(shell), "-c", r"printf '\xff\xfe'"], tmp_path)
    assert result.stdout == "\ufffd\ufffd"


def test_timeout_kills_the_whole_tree(shell, tmp_path, sleep_count, sleep_baseline):
    started = time.perf_counter()

    result, tree = run([str(shell), "-c", TREE_SCRIPT], tmp_path, timeout=1)

    assert time.perf_counter() - started < 10
    assert result.timed_out is True
    assert result.returncode is None
    assert "before" in result.stdout
    assert tree is None
    assert settled(sleep_count, sleep_baseline) == sleep_baseline


def test_a_tree_that_outlives_the_command_can_be_killed_later(
    shell, tmp_path, sleep_count, sleep_baseline
):
    result, tree = run([str(shell), "-c", "sleep 60 & exit 0"], tmp_path)

    assert result.returncode == 0
    assert tree is not None
    assert settled(sleep_count, sleep_baseline + 1) == sleep_baseline + 1

    tree.kill()
    tree.kill()  # 可以重复调用

    assert settled(sleep_count, sleep_baseline) == sleep_baseline


def test_a_missing_working_directory_is_an_error(tmp_path):
    with pytest.raises(EnvironmentError) as excinfo:
        run(["cmd"], tmp_path / "nope")
    assert str(tmp_path / "nope") in str(excinfo.value)


def test_an_unknown_command_is_an_error(tmp_path):
    with pytest.raises(EnvironmentError) as excinfo:
        run(["no-such-command-xyz"], tmp_path)
    assert "no-such-command-xyz" in str(excinfo.value)


@pytest.mark.skipif(sys.platform != "win32", reason=".cmd 是 Windows 才有的")
def test_a_batch_file_starts_directly_with_its_arguments_intact(tmp_path):
    # 带空格的参数会被加上引号传进去，批处理里按惯例用 %~1 取出去掉引号的值
    script = tmp_path / "hello.cmd"
    script.write_bytes(b"@echo off\r\necho args=[%~1] [%~2]\r\nexit /b 3\r\n")

    result, _ = run([str(script), "a b", "c"], tmp_path)

    assert result.returncode == 3
    assert result.stdout.strip() == "args=[a b] [c]"


def test_the_session_leaves_no_sleep_behind(sleep_count, sleep_baseline):
    assert sleep_count() == sleep_baseline
