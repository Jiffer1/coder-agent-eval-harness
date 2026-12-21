"""选基础解释器，以及按依赖缓存 venv。"""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from trackday.environment.contract import EnvironmentError

_PROBE_TIMEOUT = 20.0
_PROBE_CODE = "import json, sys; print(json.dumps([*sys.version_info[:3], sys.executable]))"


@dataclass(frozen=True)
class _Interpreter:
    """一个真实存在、版本已经核实过的解释器。"""

    path: Path
    version: tuple[int, int, int]

    def __str__(self) -> str:
        return f"{self.path}（{'.'.join(map(str, self.version))}）"


def find_python(version: str) -> Path:
    """选出一个建 venv 用的基础解释器，返回它的真实路径。

    优先用正在运行 trackday 的那一个：主版本和 ``version`` 相同、次要版本不低于它的，
    直接用，不去找别的。不满足时才到 PATH 和 Windows 的 ``py`` 启动器里找，取不低于
    要求的最低版本。都没有就报错，并列出找到的解释器。
    """
    major, minor = _parse(version)
    chosen = _choose(
        (major, minor),
        current=_running(),
        candidates=_candidates(
            path_env=os.environ.get("PATH", ""),
            launcher_output=_launcher_output(),
            minor=minor,
        ),
        probe=_probe,
    )
    return chosen.path


def _parse(version: str) -> tuple[int, int | None]:
    match = re.fullmatch(r"(\d+)(?:\.(\d+))?", version.strip())
    if match is None:
        raise EnvironmentError(
            f"Python 版本只能写成 3 或 3.12 这样的形式，收到的是 {version!r}", field="python"
        )
    return int(match[1]), None if match[2] is None else int(match[2])


def _running() -> _Interpreter:
    """正在运行 trackday 的解释器。装在 venv 里时，基础解释器才是建 venv 的那一个。"""
    in_venv = sys.prefix != sys.base_prefix
    path = Path(getattr(sys, "_base_executable", sys.executable) if in_venv else sys.executable)
    return _Interpreter(path, tuple(sys.version_info[:3]))


def _fits(info: _Interpreter, major: int, minor: int | None) -> bool:
    return info.version[0] == major and (minor is None or info.version[1] >= minor)


def _key(path: Path) -> str:
    return str(path).lower() if sys.platform == "win32" else str(path)


def _choose(
    requested: tuple[int, int | None],
    *,
    current: _Interpreter,
    candidates: Sequence[Path],
    probe: Callable[[Path], _Interpreter | None] | None,
) -> _Interpreter:
    major, minor = requested
    if _fits(current, major, minor):
        return current
    found = [current]
    seen = {_key(current.path)}
    best: _Interpreter | None = None
    for path in candidates:
        info = probe(path) if probe is not None else None
        if info is None or _key(info.path) in seen:
            continue
        seen.add(_key(info.path))
        found.append(info)
        if _fits(info, major, minor) and (best is None or info.version[1:] < best.version[1:]):
            best = info
    if best is not None:
        return best
    wanted = f"{major}.{minor}" if minor is not None else str(major)
    raise EnvironmentError(
        f"找不到不低于 {wanted} 的 Python 解释器。本机找到的有："
        + "；".join(str(info) for info in found),
        field=wanted,
    )


def _candidates(
    *,
    path_env: str,
    launcher_output: str | None,
    minor: int | None,
    platform: str = sys.platform,
) -> list[Path]:
    names = ["python", "python3"] + ([f"python3.{minor}"] if minor is not None else [])
    if platform == "win32":
        names = [f"{name}.exe" for name in names]
    found: list[Path] = []
    for entry in path_env.split(os.pathsep):
        if not entry.strip():
            continue
        directory = Path(entry.strip().strip('"'))
        # WindowsApps 下的 python.exe 是商店的重定向程序，运行它会打开应用商店
        if "windowsapps" in {part.lower() for part in directory.parts}:
            continue
        found += [directory / name for name in names if (directory / name).is_file()]
    if launcher_output:
        found += _parse_launcher(launcher_output)
    seen = set()
    unique = []
    for path in found:
        if _key(path) not in seen:
            seen.add(_key(path))
            unique.append(path)
    return unique


def _launcher_output() -> str | None:
    if sys.platform != "win32":
        return None
    launcher = shutil.which("py")
    if launcher is None:
        return None
    try:
        result = subprocess.run(
            [launcher, "-0p"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=_PROBE_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.decode("utf-8", "replace") if result.returncode == 0 else None


def _parse_launcher(output: str) -> list[Path]:
    """解析 ``py -0p`` 的输出，每行形如 `` -V:3.13 *        D:\\Python\\python.exe``。"""
    found = []
    for line in output.splitlines():
        match = re.match(r"\s*-V:\s*(\S+)\s+(.+?)\s*$", line)
        if match is None:
            continue
        rest = match[2].lstrip("*").strip()
        if rest:
            found.append(Path(rest))
    return found


def _probe(path: Path) -> _Interpreter | None:
    """实际运行一次，取解释器的真实路径和版本。不是 Python、或者跑不起来，就当没有。"""
    try:
        result = subprocess.run(
            [str(path), "-I", "-c", _PROBE_CODE],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=_PROBE_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        major, minor, micro, executable = json.loads(result.stdout.decode("utf-8", "replace"))
        return _Interpreter(Path(executable), (int(major), int(minor), int(micro)))
    except (TypeError, ValueError):
        return None
