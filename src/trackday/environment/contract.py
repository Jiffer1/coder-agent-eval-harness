"""执行环境的契约。

这里只有类型和协议，不含任何行为。其余模块只面对这一层，不需要知道背后是本机还是容器。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NewType, Protocol, runtime_checkable

from trackday.errors import TrackdayError

EnvPath = NewType("EnvPath", str)
"""环境内的绝对路径，一律 POSIX 写法，例如 ``/workspace``。"""


class EnvironmentError(TrackdayError):
    """环境建不起来、路径不合法、命令找不到。"""


@dataclass(frozen=True)
class ExecResult:
    """一次运行的结果。指定了输出文件时，``stdout`` 和 ``stderr`` 是空串。"""

    returncode: int | None  # 超时被终止时为 None
    timed_out: bool
    duration_sec: float
    stdout: str
    stderr: str


@dataclass(frozen=True)
class EnvironmentInfo:
    """实际使用的运行环境，由上层写进结果。"""

    mode: str
    shell: str
    python: str  # 实际版本，例如 "3.13.7"
    python_path: str
    venv_path: str
    packages: dict[str, str]  # 每个依赖实际装上的版本


@runtime_checkable
class Environment(Protocol):
    """代码在哪里跑、怎么跑。

    ``open_local`` 返回的环境要先 ``start`` 才能用；``stop`` 之后不能再使用。
    """

    info: EnvironmentInfo

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def exec(
        self,
        argv: Sequence[str],
        *,
        cwd: EnvPath,
        timeout: float,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        stdout: Path | None = None,
        stderr: Path | None = None,
    ) -> ExecResult: ...

    def run_script(
        self,
        script: EnvPath,
        *,
        timeout: float,
        env: Mapping[str, str] | None = None,
        stdout: Path | None = None,
        stderr: Path | None = None,
    ) -> ExecResult: ...

    def upload_dir(self, host_dir: Path, env_path: EnvPath) -> None: ...

    def download_dir(self, env_path: EnvPath, host_dir: Path) -> None: ...

    def localize(self, text: str) -> str: ...
