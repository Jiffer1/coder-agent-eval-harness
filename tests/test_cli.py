"""顶层入口的行为。"""

import os
import subprocess
import sys

import pytest

from trackday.cli import main


def test_version_prints_name_and_version(capsys):
    # argparse 的 --version 会直接退出进程，所以进程内调用看到的是 SystemExit
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    # 形如 "trackday 0.1.0"，名字和版本号各占一个词
    assert out.startswith("trackday ")
    assert len(out.split()) == 2


def test_no_args_prints_usage_and_returns_2(capsys):
    assert main([]) == 2
    assert "usage" in capsys.readouterr().err


def test_help_into_a_closed_pipe_does_not_crash():
    """`trackday --help | head -n 1`：帮助信息是 argparse 自己写的，同样不该在退出时崩。"""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-m", "trackday", "--help"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    process.stdout.close()
    process.stdout = None
    _, stderr = process.communicate(timeout=60)
    assert process.returncode == 0, stderr.decode("utf-8", "replace")
    assert b"Traceback" not in stderr
