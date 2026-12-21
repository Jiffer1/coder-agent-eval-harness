"""选基础解释器，以及按依赖缓存 venv。"""

import functools
import hashlib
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
from trackday.tasks.cache import cache_root
from trackday.tasks.model import LocalProfile

_PROBE_TIMEOUT = 20.0
_PROBE_CODE = "import json, sys; print(json.dumps([*sys.version_info[:3], sys.executable]))"
_PIP_TIMEOUT = 600.0
_READY_FILE = "ready.json"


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


# ---- venv 缓存 ----


@dataclass(frozen=True)
class Venv:
    """一个建好并且核实过的 venv。"""

    path: Path
    bin_dir: Path  # 可执行目录：Windows 上是 Scripts，其他系统是 bin
    packages: dict[str, str]  # 每个依赖实际装上的版本
    interpreter: Path  # 建它用的基础解释器
    version: tuple[int, int, int]  # 基础解释器的实际版本


def ensure_venv(
    profile: LocalProfile,
    interpreter: Path,
    *,
    cache_dir: Path | None = None,
    build: Callable[[Path, tuple[str, ...]], None] | None = None,
) -> Venv:
    """取出这个档位对应的 venv，没有现成的就建一个。

    缓存键是「基础解释器的真实路径和版本、档位要求的 Python 版本、依赖清单」。
    只有带 ``ready.json`` 的 venv 才会被复用，半成品不算。建立的过程在旁边的临时目录里
    进行，成功后才改名到正式位置，所以两个进程同时建同一个 venv 也不会弄坏它。
    """
    info = _probe(Path(interpreter))
    if info is None:
        raise EnvironmentError("建 venv 用的解释器不能用", path=Path(interpreter))
    final = (
        cache_root(cache_dir)
        / "venv"
        / (f"py{'.'.join(map(str, info.version))}-{_cache_key(profile, info)}")
    )
    if (final / _READY_FILE).is_file():
        return _load_venv(final)
    if build is None:
        build = functools.partial(_build_venv, interpreter=info.path)
    temp = final.with_name(f"{final.name}.tmp-{os.getpid()}")
    shutil.rmtree(temp, ignore_errors=True)
    try:
        build(temp, tuple(profile.deps))
        # 建的过程中可能已经输给了同时在建的另一个进程，这时不必再往下做
        if not (final / _READY_FILE).is_file():
            packages = _frozen_packages(_venv_python(temp))
            ready = {
                "interpreter": str(info.path),
                "version": list(info.version),
                "python": profile.python,
                "deps": list(profile.deps),
                "packages": packages,
            }
            (temp / _READY_FILE).write_text(json.dumps(ready, indent=2), encoding="utf-8")
            final.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.rename(temp, final)
            except OSError:
                # 目标已经存在：别人抢先建好了。没有 ready.json 的话说明对方还没建完，照常报错
                if not (final / _READY_FILE).is_file():
                    raise
            else:
                _fix_recorded_paths(final, str(temp), str(final))
    except Exception:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    # 走到这里时 temp 要么已经改名成了 final，要么是输掉竞争留下的半成品
    shutil.rmtree(temp, ignore_errors=True)
    return _load_venv(final)


def _cache_key(profile: LocalProfile, info: _Interpreter) -> str:
    material = json.dumps([_key(info.path), list(info.version), profile.python, list(profile.deps)])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def _bin_dir(venv: Path) -> Path:
    return venv / ("Scripts" if sys.platform == "win32" else "bin")


def _venv_python(venv: Path) -> Path:
    return _bin_dir(venv) / ("python.exe" if sys.platform == "win32" else "python")


def _fix_recorded_paths(venv: Path, old: str, new: str) -> None:
    """venv 是先在临时目录里建好、再改名到现在的位置的，这里把文件里记下的旧路径换掉。

    pip 生成的启动器（``pytest.exe`` 这些）和 activate 脚本，会把安装时 ``python.exe`` 的
    绝对路径写死在文件里。不改的话，改名之后它们指向的是一个已经不存在的位置，
    一运行就失败，而且什么都不打印。
    """
    old_bytes, new_bytes = old.encode("utf-8"), new.encode("utf-8")
    for path in _bin_dir(venv).iterdir():
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if old_bytes in data:
            path.write_bytes(data.replace(old_bytes, new_bytes))


def _load_venv(path: Path) -> Venv:
    try:
        ready = json.loads((path / _READY_FILE).read_text(encoding="utf-8"))
        return Venv(
            path=path,
            bin_dir=_bin_dir(path),
            packages=dict(ready["packages"]),
            interpreter=Path(ready["interpreter"]),
            version=tuple(ready["version"]),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise EnvironmentError(
            "缓存里的 venv 信息读不出来，可以删掉这个目录重试", path=path
        ) from exc


def _build_venv(target: Path, deps: tuple[str, ...], *, interpreter: Path) -> None:
    """在一个空位置建出 venv 并装上依赖。失败时抛 EnvironmentError，清理留给调用方。"""
    _run([str(interpreter), "-I", "-m", "venv", str(target)], what="建 venv", where=target)
    if sys.platform == "win32":
        # PATH 上可能只有商店的 python3 占位程序。补一份 python3.exe，
        # 让脚本里的 python3 落到 venv 上
        shutil.copy2(_venv_python(target), _bin_dir(target) / "python3.exe")
    if deps:
        _run(
            [
                str(_venv_python(target)),
                "-I",
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--quiet",
                *deps,
            ],
            what="装依赖",
            where=target,
            timeout=_PIP_TIMEOUT,
        )


def _frozen_packages(python: Path) -> dict[str, str]:
    output = _run(
        [str(python), "-I", "-m", "pip", "freeze", "--disable-pip-version-check"],
        what="读取依赖的版本",
        where=python,
    )
    packages = {}
    for line in output.splitlines():
        name, _, version = line.strip().partition("==")
        if name and version:
            packages[name] = version
    return packages


def _run(args: list[str], *, what: str, where: Path, timeout: float = _PROBE_TIMEOUT) -> str:
    try:
        result = subprocess.run(
            args, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EnvironmentError(f"{what}失败：{exc}", path=where) from exc
    output = (result.stdout + result.stderr).decode("utf-8", "replace").strip()
    if result.returncode != 0:
        raise EnvironmentError(
            f"{what}失败（退出码 {result.returncode}）。输出的末尾：\n{output[-600:]}", path=where
        )
    return output
