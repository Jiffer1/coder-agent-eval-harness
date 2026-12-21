"""标准输出的写入：下游提前关掉管道不是错误，别的写入错误照常抛出。"""

import errno
import io
import sys

import pytest

from trackday.output import write_output


class _DeadStdout:
    """写不进去的标准输出，而且没有文件描述符可以改。"""

    def __init__(self, error: Exception):
        self._error = error

    def write(self, text: str) -> int:
        raise self._error

    def flush(self) -> None:
        pass

    def fileno(self) -> int:
        raise io.UnsupportedOperation("fileno")


@pytest.mark.parametrize(
    "error",
    [BrokenPipeError(errno.EPIPE, "Broken pipe"), OSError(errno.EINVAL, "Invalid argument")],
    ids=["posix", "windows"],
)
def test_closed_pipe_is_not_an_error(monkeypatch, error):
    monkeypatch.setattr(sys, "stdout", _DeadStdout(error))
    write_output("x")


def test_other_write_errors_still_raise(monkeypatch):
    monkeypatch.setattr(sys, "stdout", _DeadStdout(OSError(errno.ENOSPC, "No space")))
    with pytest.raises(OSError):
        write_output("x")
