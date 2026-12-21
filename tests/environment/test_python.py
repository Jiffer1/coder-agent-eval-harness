"""基础解释器的选择：规则用假数据测，最后在本机上真跑一次。"""

import os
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
