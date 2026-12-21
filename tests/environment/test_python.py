"""基础解释器的选择，以及 venv 缓存。规则用假数据测；建 venv 在本机上真跑。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from trackday.environment import EnvironmentError, find_python
from trackday.environment import python as py

PY27 = py._Interpreter(Path("C:/py27/python.exe"), (2, 7, 18))
PY3119 = py._Interpreter(Path("C:/py311/python.exe"), (3, 11, 9))
PY3127 = py._Interpreter(Path("C:/py312/python.exe"), (3, 12, 7))
PY3132 = py._Interpreter(Path("C:/py313/python.exe"), (3, 13, 2))
PY3137 = py._Interpreter(Path("D:/Python/python.exe"), (3, 13, 7))
PY40 = py._Interpreter(Path("C:/py40/python.exe"), (4, 0, 0))


def test_version_accepts_a_major_or_a_major_and_minor():
    assert py._parse("3") == (3, None)
    assert py._parse("3.12") == (3, 12)


@pytest.mark.parametrize("bad", ["three", "3.12.7", "", "v3"])
def test_any_other_version_spelling_is_an_error(bad):
    with pytest.raises(EnvironmentError) as excinfo:
        py._parse(bad)
    assert repr(bad) in str(excinfo.value)


def test_the_running_interpreter_wins_when_its_version_is_high_enough():
    probed = []

    def probe(path):
        probed.append(path)
        return PY3127

    chosen = py._choose((3, 12), current=PY3137, candidates=[PY3127.path], probe=probe)

    assert chosen is PY3137
    assert probed == []


def test_a_major_only_request_accepts_any_minor_of_the_running_interpreter():
    assert py._choose((3, None), current=PY3119, candidates=[], probe=None) is PY3119


def test_a_lower_running_interpreter_falls_back_to_the_lowest_higher_candidate():
    table = {PY3119.path: PY3119, PY3132.path: PY3132, PY3127.path: PY3127}
    candidates = [PY3119.path, PY3132.path, PY3127.path]

    chosen = py._choose((3, 12), current=PY3119, candidates=candidates, probe=table.__getitem__)

    assert chosen is PY3127


def test_ties_keep_the_first_candidate():
    twin = py._Interpreter(Path("C:/other/python.exe"), (3, 12, 7))
    table = {PY3127.path: PY3127, twin.path: twin}

    chosen = py._choose(
        (3, 12), current=PY3119, candidates=[PY3127.path, twin.path], probe=table.__getitem__
    )

    assert chosen is PY3127


def test_no_usable_interpreter_is_an_error_that_lists_what_was_found():
    table = {PY27.path: PY27, PY40.path: PY40, PY3119.path: PY3119}
    candidates = [PY40.path, PY27.path]

    with pytest.raises(EnvironmentError) as excinfo:
        py._choose((3, 12), current=PY3119, candidates=candidates, probe=table.__getitem__)

    text = str(excinfo.value)
    assert "3.12" in text
    for found in (PY27, PY40, PY3119):
        assert str(found.path) in text
        assert ".".join(map(str, found.version)) in text


def test_when_nothing_is_found_the_running_interpreter_is_still_listed():
    with pytest.raises(EnvironmentError) as excinfo:
        py._choose((4, 0), current=PY3137, candidates=[], probe=None)
    assert str(PY3137.path) in str(excinfo.value)


def with_file(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_bytes(b"")
    return directory


def test_candidates_come_from_path_and_the_launcher_and_skip_the_store_stubs(tmp_path):
    good = with_file(tmp_path / "Python312", "python.exe")
    with_file(good, "python3.exe")
    with_file(good, "python3.12.exe")
    stubs = with_file(tmp_path / "WindowsApps", "python.exe")
    conda = with_file(tmp_path / "Anaconda3", "python.exe")
    path_env = os.pathsep.join(map(str, (stubs, good, conda)))

    found = py._candidates(
        path_env=path_env,
        launcher_output=" -V:3.13 *        D:\\Python\\python.exe\r\n",
        minor=12,
        platform="win32",
    )

    assert found == [
        good / "python.exe",
        good / "python3.exe",
        good / "python3.12.exe",
        conda / "python.exe",
        Path("D:/Python/python.exe"),
    ]


def test_the_store_stub_is_skipped_whatever_case_the_directory_has(tmp_path):
    stubs = with_file(tmp_path / "windowsapps", "python.exe")
    found = py._candidates(path_env=str(stubs), launcher_output=None, minor=None, platform="win32")
    assert found == []


def test_no_launcher_output_is_not_an_error():
    found = py._candidates(path_env="", launcher_output=None, minor=None, platform="win32")
    assert found == []


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (" -V:3.13 *        D:\\Python\\python.exe", Path("D:/Python/python.exe")),
        (" -V:3.13-64 *     D:\\Python\\python.exe", Path("D:/Python/python.exe")),
        (
            " -V:3.12          C:\\Program Files\\Python312\\python.exe",
            Path("C:/Program Files/Python312/python.exe"),
        ),
    ],
    ids=["default", "with_arch", "spaced_path_without_default_mark"],
)
def test_launcher_lines_are_parsed(line, expected):
    assert py._parse_launcher(line) == [expected]


def test_probe_reads_the_real_version_and_path_of_an_interpreter():
    info = py._probe(Path(sys.executable))
    assert info is not None
    assert info.version == tuple(sys.version_info[:3])
    assert os.path.normcase(str(info.path)) == os.path.normcase(sys.executable)


def test_probe_of_something_that_is_not_python_is_none(tmp_path):
    fake = tmp_path / "python.exe"
    fake.write_bytes(b"not an executable")
    assert py._probe(fake) is None


def test_find_python_uses_the_running_interpreter_when_its_version_is_high_enough():
    base = Path(getattr(sys, "_base_executable", sys.executable))
    assert find_python(f"3.{sys.version_info[1]}") == base


# ---- venv 缓存 ----

INFO = py._Interpreter(Path("D:/Python/python.exe"), (3, 13, 7))


def test_a_bare_venv_is_built_once_and_reasonably_fast(bare_venv):
    venv = bare_venv.venv
    assert (venv.path / "ready.json").is_file()
    assert venv.packages == {}
    assert venv.bin_dir.is_dir()
    assert venv.path.parent == bare_venv.cache / "venv"
    assert venv.path.name.startswith("py3.")
    assert bare_venv.elapsed < 20
    assert len(bare_venv.calls) == 1


def test_the_same_profile_and_interpreter_reuse_the_venv(bare_venv, make_profile):
    def unexpected(target, deps):
        raise AssertionError("不应该重新建 venv")

    again = py.ensure_venv(
        make_profile(), bare_venv.interpreter, cache_dir=bare_venv.cache, build=unexpected
    )

    assert again == bare_venv.venv
    assert len(bare_venv.calls) == 1


def test_the_cache_key_depends_on_interpreter_and_deps(make_profile):
    base = py._cache_key(make_profile(), INFO)
    assert base == py._cache_key(make_profile(), INFO)
    assert base != py._cache_key(make_profile(), py._Interpreter(INFO.path, (3, 14, 0)))
    assert base != py._cache_key(
        make_profile(), py._Interpreter(Path("C:/other/python.exe"), (3, 13, 7))
    )
    assert base != py._cache_key(make_profile(deps=("pytest",)), INFO)
    assert base != py._cache_key(make_profile(python="3.13"), INFO)


@pytest.mark.skipif(sys.platform != "win32", reason="路径不分大小写是 Windows 的规则")
def test_the_cache_key_ignores_case_in_the_interpreter_path(make_profile):
    lower = py._Interpreter(Path("d:/python/python.exe"), (3, 13, 7))
    assert py._cache_key(make_profile(), INFO) == py._cache_key(make_profile(), lower)


def test_dependencies_are_installed_and_recorded(demo_venv):
    # 这个 venv 是用现场打包的 wheel 离线装出来的，整个会话只建一次
    venv = demo_venv.venv

    assert venv.packages == {"tinydemo": "1.0"}
    pytest_exe = venv.bin_dir / ("pytest.exe" if sys.platform == "win32" else "pytest")
    assert pytest_exe.is_file()
    assert venv.path.name.startswith("py3.")
    assert venv.path.parent == demo_venv.cache / "venv"


def test_the_console_script_launcher_actually_runs(demo_venv):
    # venv 是先在临时目录里建好、再改名到正式位置的。pip 的启动器把安装时 python.exe 的
    # 绝对路径写死在文件里，改名之后那个路径就不存在了。只看文件在不在发现不了，要真的运行。
    launcher = demo_venv.venv.bin_dir / ("pytest.exe" if sys.platform == "win32" else "pytest")

    result = subprocess.run(
        [str(launcher)], capture_output=True, stdin=subprocess.DEVNULL, timeout=30
    )

    assert result.returncode == 0, result.stderr
    assert b"fake pytest" in result.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="python3.exe 是 Windows 上才需要补的")
def test_python3_alias_points_at_the_venv(bare_venv):
    alias = bare_venv.venv.bin_dir / "python3.exe"
    result = subprocess.run(
        [str(alias), "-I", "-c", "import sys; print(sys.prefix)"],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    assert result.returncode == 0
    assert os.path.normcase(result.stdout.decode().strip()) == os.path.normcase(
        str(bare_venv.venv.path)
    )


def test_a_dependency_that_cannot_be_installed_is_an_error_that_leaves_nothing_behind(
    tmp_path, offline_pip, make_profile, base_interpreter
):
    profile = make_profile(deps=("no-such-package-xyz",))
    with pytest.raises(EnvironmentError) as excinfo:
        py.ensure_venv(profile, base_interpreter, cache_dir=tmp_path)

    assert "no-such-package-xyz" in str(excinfo.value)
    venvs = tmp_path / "venv"
    assert not list(venvs.rglob("ready.json"))
    assert not list(venvs.rglob("*.tmp-*"))


def test_losing_the_race_to_build_returns_the_winners_venv(bare_venv, make_profile):
    def losing_build(target: Path, deps):
        # 模拟另一个进程抢先建好了
        final = target.with_name(target.name.split(".tmp-")[0])
        final.mkdir(parents=True)
        (final / "ready.json").write_text(
            json.dumps(
                {
                    "interpreter": str(bare_venv.interpreter),
                    "version": [3, 13, 7],
                    "python": "3",
                    "deps": [],
                    "packages": {"winner": "1"},
                }
            ),
            encoding="utf-8",
        )

    profile = make_profile(python="3")  # 一个还没有 venv 的档位

    venv = py.ensure_venv(
        profile, bare_venv.interpreter, cache_dir=bare_venv.cache, build=losing_build
    )

    assert venv.packages == {"winner": "1"}
    assert not list((bare_venv.cache / "venv").glob("*.tmp-*"))


@pytest.mark.network
def test_real_dependencies_install_within_the_budget(real_venv):
    # 这个 venv 是联网装了真实的 pytest 和 numpy 的，整个会话只建一次
    assert set(real_venv.venv.packages) >= {"pytest", "numpy"}
    assert real_venv.elapsed < 90
