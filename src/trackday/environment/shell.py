"""找到本机可用的 POSIX shell。

Windows 上不能直接用 PATH 上的 ``bash``：那通常是 WSL 的启动器（``System32\\bash.exe``、
``WindowsApps\\bash.exe``），它跑的是另一个系统里的文件，不是宿主机上的试验目录。
所以先从 git 的位置推出 Git for Windows 自带的 bash，再看 PATH（跳过上面两个目录）。
"""

import functools
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from trackday.environment.contract import EnvironmentError

_WSL_DIRS = frozenset({"system32", "windowsapps"})
_MSYS_PREFIXES = ("MSYS", "MINGW", "CYGWIN")
_DEFAULT_GIT_BASH = Path(r"C:\Program Files\Git\bin\bash.exe")
_PROBE_TIMEOUT = 10.0


@functools.cache
def find_shell() -> Path:
    """本机可用的 bash。同一次运行里只找一次。找不到就报错。"""
    return _select(
        _candidates(git_exec_path=_git_exec_path(), path_env=os.environ.get("PATH", "")),
        verify=_is_usable,
    )


def _git_exec_path() -> str | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        result = subprocess.run(
            [git, "--exec-path"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=_PROBE_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace").strip() or None


def _git_root(exec_path: Path) -> Path:
    """``<安装根>/mingw64/libexec/git-core`` 往上三层就是安装根目录。"""
    return exec_path.parents[2]


def _candidates(
    *, git_exec_path: str | None, path_env: str, platform: str = sys.platform
) -> list[Path]:
    found: list[Path] = []
    if platform == "win32":
        if git_exec_path:
            found.append(_git_root(Path(git_exec_path)) / "bin" / "bash.exe")
        found += _on_path(path_env, "bash.exe")
        found.append(_DEFAULT_GIT_BASH)
    else:
        found.append(Path("/bin/bash"))
        found += _on_path(path_env, "bash")
    return _dedupe(found, fold_case=platform == "win32")


def _on_path(path_env: str, name: str) -> list[Path]:
    found = []
    for entry in path_env.split(os.pathsep):
        if not entry.strip():
            continue
        directory = Path(entry.strip().strip('"'))
        # System32 和 WindowsApps 下的 bash.exe 是 WSL 的启动器，不能用
        if any(part.lower() in _WSL_DIRS for part in directory.parts):
            continue
        candidate = directory / name
        if candidate.is_file():
            found.append(candidate)
    return found


def _dedupe(paths: list[Path], *, fold_case: bool) -> list[Path]:
    seen: set[str] = set()
    unique = []
    for path in paths:
        key = str(path).lower() if fold_case else str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def _select(candidates: Iterable[Path], *, verify: Callable[[Path], bool]) -> Path:
    for candidate in candidates:
        if verify(candidate):
            return candidate
    raise EnvironmentError(
        "找不到可用的 bash。Windows 上请安装 Git for Windows（https://git-scm.com/download/win）"
    )


def _is_usable(bash: Path) -> bool:
    try:
        result = subprocess.run(
            [str(bash), "--noprofile", "--norc", "-c", "uname -s"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=_PROBE_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return _is_usable_output(result.returncode, result.stdout, expect_msys=sys.platform == "win32")


def _is_usable_output(returncode: int, output: bytes, *, expect_msys: bool) -> bool:
    if returncode != 0:
        return False
    name = output.decode("ascii", "replace").strip()
    if expect_msys:
        # 输出 Linux 的是 WSL，它跑不了宿主机上的试验目录
        return name.startswith(_MSYS_PREFIXES)
    return bool(name)
