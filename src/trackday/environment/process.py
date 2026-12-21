"""带超时的进程启动：输出写文件，超时之后终止整棵进程树。

输出一律不用管道。没有管道就不会出现两边互相等待；超时被终止时已经产生的输出不会丢；
孙进程继承了句柄也不会让等待卡住。

进程树靠 Job Object（Windows）或进程组（其他系统）管着，句柄留在返回的 ``Tree`` 里。
不在命令结束时立刻收掉，因为 agent 起的后台服务要活到环境的 ``stop()``，容器里也是这样。
"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from pathlib import Path

from trackday.environment.contract import EnvironmentError, ExecResult

_WAIT_AFTER_KILL = 10.0

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            (name, ctypes.c_uint64)
            for name in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    _JobObjectExtendedLimitInformation = 9
    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000

    class Tree:
        """一次运行留下的整棵进程树的句柄。``kill()`` 之后树里的进程都不再运行。"""

        def __init__(self, job: int) -> None:
            self._job = job
            self._killed = False

        def kill(self) -> None:
            """终止整棵进程树。可以重复调用。"""
            if self._killed:
                return
            self._killed = True
            # Job Object 设了 KILL_ON_JOB_CLOSE：句柄一关，里面的进程全部终止
            _kernel32.CloseHandle(self._job)

    def _track(process: subprocess.Popen[bytes]) -> Tree:
        """把刚启动的进程放进一个新的 Job Object。放不进去就终止它，不留孤儿进程。"""
        job = _kernel32.CreateJobObjectW(None, None)
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        configured = job and _kernel32.SetInformationJobObject(
            job,
            _JobObjectExtendedLimitInformation,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        )
        # 进程启动后要过上百毫秒才会执行到派生子进程的命令，所以现在加进去来得及
        assigned = bool(configured) and bool(
            _kernel32.AssignProcessToJobObject(job, process._handle)
        )
        if not assigned:
            if job:
                _kernel32.CloseHandle(job)
            process.kill()
            process.wait()
            raise EnvironmentError("没能把进程放进 Job Object，已经把它终止了")
        return Tree(job)

else:

    class Tree:
        """一次运行留下的整棵进程树的句柄。``kill()`` 之后树里的进程都不再运行。"""

        def __init__(self, group: int) -> None:
            self._group = group
            self._killed = False

        def kill(self) -> None:
            """终止整棵进程树。可以重复调用。"""
            if self._killed:
                return
            self._killed = True
            try:
                os.killpg(self._group, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def _track(process: subprocess.Popen[bytes]) -> Tree:
        # 进程是带着 start_new_session=True 启动的，它的进程组号就是它自己的 pid
        return Tree(process.pid)


def run_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    stdin: str | None = None,
    stdout: Path | None = None,
    stderr: Path | None = None,
    timeout: float,
) -> tuple[ExecResult, Tree | None]:
    """运行一条命令，返回结果和它的进程树的句柄。

    ``stdout``、``stderr`` 给了宿主机上的路径，就把文件句柄直接交给子进程，结果里对应的
    字段是空串；没给就捕获成文本返回。到了 ``timeout`` 秒还没结束，就终止整棵进程树，
    这时返回的句柄是 ``None``。
    """
    command = _resolve(argv, env)
    working_dir = Path(cwd)
    if not working_dir.is_dir():
        raise EnvironmentError("工作目录不存在", path=working_dir)
    popen_options = {} if sys.platform == "win32" else {"start_new_session": True}
    with ExitStack() as stack:
        out = _output(stack, stdout)
        err = _output(stack, stderr)
        if stdin is None:
            input_handle = subprocess.DEVNULL
        else:
            input_handle = stack.enter_context(
                tempfile.TemporaryFile("w+", encoding="utf-8", newline="\n")
            )
            input_handle.write(stdin)
            input_handle.flush()
            input_handle.seek(0)
        try:
            process = subprocess.Popen(
                command,
                cwd=str(working_dir),
                env=dict(env),
                stdin=input_handle,
                stdout=out,
                stderr=err,
                **popen_options,
            )
        except OSError as exc:
            raise EnvironmentError(f"启动 {argv[0]} 失败：{exc}", path=working_dir) from exc
        tree = _track(process)
        started = time.perf_counter()
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            tree.kill()
            process.wait(timeout=_WAIT_AFTER_KILL)
        duration = time.perf_counter() - started
        out_text = "" if stdout is not None else _read_back(out)
        err_text = "" if stderr is not None else _read_back(err)
    return (
        ExecResult(
            returncode=None if timed_out else process.returncode,
            timed_out=timed_out,
            duration_sec=duration,
            stdout=out_text,
            stderr=err_text,
        ),
        None if timed_out else tree,
    )


def _resolve(argv: Sequence[str], env: Mapping[str, str]) -> list[str]:
    """按环境变量里的 PATH 解析 ``argv[0]``。Windows 上会按 PATHEXT 找到 ``.cmd`` 和 ``.bat``。"""
    if not argv:
        raise EnvironmentError("命令不能为空")
    found = shutil.which(str(argv[0]), path=env.get("PATH") or os.defpath)
    if found is None:
        raise EnvironmentError(f"找不到命令：{argv[0]}", field=str(argv[0]))
    return [found, *(str(arg) for arg in argv[1:])]


def _output(stack: ExitStack, path: Path | None):
    if path is not None:
        return stack.enter_context(Path(path).open("wb"))
    return stack.enter_context(tempfile.TemporaryFile())


def _read_back(handle) -> str:
    handle.seek(0)
    return handle.read().decode("utf-8", "replace")
