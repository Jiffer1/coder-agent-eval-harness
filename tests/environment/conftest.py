"""environment 模块共用的夹具。"""

import base64
import hashlib
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from pytest import MonkeyPatch

from trackday.environment import EnvironmentError, find_shell
from trackday.environment import python as py
from trackday.tasks import LocalProfile

FAKE_PACKAGE = "tinydemo"


def _make_profile(deps: tuple[str, ...] = (), python: str = "3.12") -> LocalProfile:
    """一个档位的本机运行信息，测试里只关心 Python 版本和依赖。"""
    return LocalProfile(
        runtime="python",
        python=python,
        deps=tuple(deps),
        workspace_from="environment/workspace",
        workspace_path="/workspace",
        tests_path="/tests",
        verifier_logs_path="/logs/verifier",
    )


def build_fake_wheel(directory: Path) -> Path:
    """现场打包一个最小的 wheel。

    它没有依赖，只提供一个叫 ``pytest`` 的入口点。这样不联网也能测「装依赖」这一步，
    包括环境里的 ``pytest`` 是不是落到了 venv 里。
    """
    name, version = FAKE_PACKAGE, "1.0"
    dist = f"{name}-{version}.dist-info"
    files = {
        f"{name}/__init__.py": "def main():\n    print('fake pytest')\n    return 0\n",
        f"{dist}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
        f"{dist}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: trackday-tests\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n"
        ),
        f"{dist}/entry_points.txt": "[console_scripts]\npytest = tinydemo:main\n",
    }
    record = []
    for path, text in files.items():
        data = text.encode()
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        record.append(f"{path},sha256={digest.decode()},{len(data)}")
    record.append(f"{dist}/RECORD,,")
    wheel = directory / f"{name}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
        archive.writestr(f"{dist}/RECORD", "\n".join(record) + "\n")
    return wheel


def running_base_interpreter() -> Path:
    """正在运行测试的解释器的基础解释器，也就是测试里建 venv 用的那一个。"""
    return Path(getattr(sys, "_base_executable", sys.executable))


@pytest.fixture
def make_profile():
    """造一个档位的本机运行信息：``make_profile(deps=("pytest",))``。"""
    return _make_profile


@pytest.fixture
def base_interpreter() -> Path:
    return running_base_interpreter()


@pytest.fixture(scope="session")
def fake_wheel_dir(tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("wheels")
    build_fake_wheel(directory)
    return directory


@pytest.fixture
def offline_pip(fake_wheel_dir, monkeypatch) -> Path:
    """让 pip 只看本地的 wheel 目录，不联网。"""
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_FIND_LINKS", str(fake_wheel_dir))
    return fake_wheel_dir


@pytest.fixture(scope="session")
def demo_venv(tmp_path_factory, fake_wheel_dir):
    """整个会话只建一次的 venv，里面装了现场打包的 tinydemo（带一个假的 pytest）。"""
    cache = tmp_path_factory.mktemp("venv-cache-demo")
    profile = _make_profile(deps=(FAKE_PACKAGE,))
    interpreter = running_base_interpreter()
    with MonkeyPatch.context() as patch:
        patch.setenv("PIP_NO_INDEX", "1")
        patch.setenv("PIP_FIND_LINKS", str(fake_wheel_dir))
        venv = py.ensure_venv(profile, interpreter, cache_dir=cache)
    return SimpleNamespace(venv=venv, cache=cache, profile=profile)


@pytest.fixture(scope="session")
def real_venv(tmp_path_factory):
    """联网装了真实的 pytest 和 numpy 的 venv，整个会话只建一次。只有标了 network 的测试用它。"""
    cache = tmp_path_factory.mktemp("venv-cache-real")
    profile = _make_profile(deps=("pytest", "numpy"))
    interpreter = running_base_interpreter()
    started = time.perf_counter()
    venv = py.ensure_venv(profile, interpreter, cache_dir=cache)
    return SimpleNamespace(
        venv=venv, cache=cache, profile=profile, elapsed=time.perf_counter() - started
    )


@pytest.fixture
def reward_of():
    """取回环境里的 /logs/verifier，读出 reward.txt 的内容（去掉首尾空白）。"""

    def read(environment, tmp_path: Path) -> str:
        logs = tmp_path / "verifier-logs"
        shutil.rmtree(logs, ignore_errors=True)
        environment.download_dir("/logs/verifier", logs)
        return (logs / "reward.txt").read_text(encoding="utf-8").strip()

    return read


@pytest.fixture
def wait_for_sleep(sleep_count):
    """等系统里 sleep 的数量变成指定的值，返回最后的数量。查询本身有延迟，所以要等。"""

    def wait(expected: int, seconds: float = 5.0) -> int:
        deadline = time.perf_counter() + seconds
        count = sleep_count()
        while count != expected and time.perf_counter() < deadline:
            time.sleep(0.1)
            count = sleep_count()
        return count

    return wait


@pytest.fixture(scope="session")
def bare_venv(tmp_path_factory):
    """整个会话只建一次的不带依赖的 venv，连同它的缓存目录和建了几次的记录。"""
    cache = tmp_path_factory.mktemp("venv-cache")
    interpreter = running_base_interpreter()
    calls = []

    def build(target: Path, deps: tuple[str, ...]) -> None:
        calls.append(target)
        py._build_venv(target, deps, interpreter=interpreter)

    started = time.perf_counter()
    venv = py.ensure_venv(_make_profile(), interpreter, cache_dir=cache, build=build)
    return SimpleNamespace(
        venv=venv,
        cache=cache,
        interpreter=interpreter,
        calls=calls,
        elapsed=time.perf_counter() - started,
    )


@pytest.fixture(scope="session")
def shell() -> Path:
    """本机可用的 bash。找不到时，依赖它的测试跳过。"""
    try:
        return find_shell()
    except EnvironmentError as exc:
        pytest.skip(f"本机找不到可用的 bash：{exc}")


def _sleep_count() -> int:
    """系统里叫 sleep 的进程有几个。

    只能按名字查：Git Bash 报告的 pid 和 Windows 的不是一回事。
    """
    if sys.platform == "win32":
        # tasklist 输出的是系统的 OEM 编码
        raw = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq sleep.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
        ).stdout
        lines = raw.decode("oem", "replace").splitlines()
        return sum(1 for line in lines if line.startswith('"sleep.exe"'))
    output = subprocess.run(["pgrep", "-x", "sleep"], capture_output=True, timeout=30).stdout
    return len([line for line in output.decode().splitlines() if line.strip()])


@pytest.fixture
def sleep_count():
    return _sleep_count


@pytest.fixture(scope="session")
def sleep_baseline() -> int:
    """整个会话开始时系统里 sleep 的数量，用来判断测试有没有留下进程。"""
    return _sleep_count()
