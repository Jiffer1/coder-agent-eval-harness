"""shell 探测：候选怎么来、怎么验证。用假的目录和假的验证函数测，不依赖开发机上装了什么。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from trackday.environment import EnvironmentError, find_shell, shell

DEFAULT_GIT_BASH = Path(r"C:\Program Files\Git\bin\bash.exe")


def path_of(*directories: Path) -> str:
    return os.pathsep.join(str(directory) for directory in directories)


def with_bash(directory: Path) -> Path:
    directory.mkdir(parents=True)
    (directory / "bash.exe").write_bytes(b"")
    return directory


def test_wsl_launchers_on_path_are_skipped(tmp_path):
    system32 = with_bash(tmp_path / "System32")
    git_bin = with_bash(tmp_path / "Git" / "bin")
    windowsapps = with_bash(tmp_path / "WindowsApps")

    found = shell._candidates(
        git_exec_path=None, path_env=path_of(system32, git_bin, windowsapps), platform="win32"
    )

    assert found == [git_bin / "bash.exe", DEFAULT_GIT_BASH]


@pytest.mark.parametrize("name", ["System32", "system32", "WindowsApps", "windowsapps"])
def test_skipped_directories_are_matched_case_insensitively(tmp_path, name):
    found = shell._candidates(
        git_exec_path=None, path_env=path_of(with_bash(tmp_path / name)), platform="win32"
    )
    assert found == [DEFAULT_GIT_BASH]


def test_git_install_root_is_derived_from_exec_path():
    assert shell._git_root(Path("D:/Git/mingw64/libexec/git-core")) == Path("D:/Git")


def test_the_shell_next_to_git_comes_first(tmp_path):
    exec_path = str(tmp_path / "Tools" / "Git" / "mingw64" / "libexec" / "git-core")
    found = shell._candidates(git_exec_path=exec_path, path_env="", platform="win32")
    assert found == [tmp_path / "Tools" / "Git" / "bin" / "bash.exe", DEFAULT_GIT_BASH]


def test_a_missing_git_command_only_skips_the_first_step():
    found = shell._candidates(git_exec_path=None, path_env="", platform="win32")
    assert found == [DEFAULT_GIT_BASH]


def test_candidates_are_deduplicated_keeping_order(tmp_path):
    same = with_bash(tmp_path / "Git" / "bin")
    found = shell._candidates(
        git_exec_path=str(tmp_path / "Git" / "mingw64" / "libexec" / "git-core"),
        path_env=path_of(same),
        platform="win32",
    )
    assert found == [same / "bash.exe", DEFAULT_GIT_BASH]


def test_posix_tries_bin_bash_then_the_path(tmp_path):
    found = shell._candidates(git_exec_path=None, path_env=str(tmp_path / "bin"), platform="linux")
    assert found == [Path("/bin/bash")]


@pytest.mark.parametrize(
    ("returncode", "output", "expect_msys", "usable"),
    [
        (0, b"MINGW64_NT-10.0-26300\n", True, True),
        (0, b"MSYS_NT-10.0-26300\n", True, True),
        (0, b"CYGWIN_NT-10.0\n", True, True),
        (0, b"Linux\n", True, False),
        (0, b"Linux\n", False, True),
        (0, b"Darwin\n", False, True),
        (127, b"MINGW64_NT-10.0-26300\n", True, False),
    ],
    ids=["mingw", "msys", "cygwin", "wsl", "linux", "darwin", "failed_command"],
)
def test_which_uname_output_counts_as_usable(returncode, output, expect_msys, usable):
    assert shell._is_usable_output(returncode, output, expect_msys=expect_msys) is usable


def test_select_returns_the_first_usable_candidate(tmp_path):
    first, second = tmp_path / "a" / "bash.exe", tmp_path / "b" / "bash.exe"
    chosen = shell._select([first, second], verify=lambda candidate: candidate == second)
    assert chosen == second


def test_select_raises_when_nothing_is_usable(tmp_path):
    with pytest.raises(EnvironmentError) as excinfo:
        shell._select([tmp_path / "bash.exe"], verify=lambda candidate: False)
    assert "bash" in str(excinfo.value)


def test_find_shell_is_remembered():
    assert find_shell() is find_shell()


def test_the_shell_found_on_this_machine_actually_runs():
    bash = find_shell()
    result = subprocess.run(
        [str(bash), "--noprofile", "--norc", "-c", "uname -s"],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    assert result.returncode == 0
    if sys.platform == "win32":
        lowered = {part.lower() for part in bash.parts}
        assert not lowered & {"system32", "windowsapps"}
