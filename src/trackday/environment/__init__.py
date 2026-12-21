"""environment 模块：代码在哪里跑，怎么跑。

对外只导出 ``__all__`` 里的名字。
"""

from trackday.environment.contract import (
    Environment,
    EnvironmentError,
    EnvironmentInfo,
    EnvPath,
    ExecResult,
)
from trackday.environment.local import open_local
from trackday.environment.python import find_python
from trackday.environment.shell import find_shell

__all__ = [
    "EnvPath",
    "Environment",
    "EnvironmentError",
    "EnvironmentInfo",
    "ExecResult",
    "find_python",
    "find_shell",
    "open_local",
]
