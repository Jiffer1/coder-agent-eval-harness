"""命令行输出。"""

import errno
import os
import sys

# 管道断开时，类 Unix 系统上报 EPIPE，Windows 上报 EINVAL。
_PIPE_CLOSED = (errno.EPIPE, errno.EINVAL)


def write_output(text: str) -> None:
    """把文本写到标准输出，并立刻刷出。"""
    try:
        sys.stdout.write(text)
    except OSError as exc:
        _raise_unless_pipe_closed(exc)
    flush_output()


def flush_output() -> None:
    """把标准输出的缓冲刷出。

    下游提前关掉管道（``| head``，或者在 ``| less`` 里按了 q）不是错误：安静地停下。
    只把「写标准输出」这一个动作里的管道错误当成这种情况，真正的读写错误照常抛出。
    """
    try:
        sys.stdout.flush()
    except OSError as exc:
        _raise_unless_pipe_closed(exc)


def _raise_unless_pipe_closed(error: OSError) -> None:
    if error.errno not in _PIPE_CLOSED:
        raise error
    _discard_stdout()


def _discard_stdout() -> None:
    """让标准输出改指向空设备。

    否则解释器退出时还会再刷新一次缓冲区，又撞上已经关闭的管道，进程以 120 退出。
    标准输出没有可以改的文件描述符时（嵌入在别的程序里的解释器），只能作罢。
    """
    try:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        pass
