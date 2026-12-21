"""环境内路径与宿主机路径的换算，以及文本改写和带改写的目录拷贝。"""

import sys
from pathlib import Path

import pytest

from trackday.environment import EnvironmentError, EnvPath, rewrite
from trackday.environment.rewrite import PathMap, check_trial_dir

DECLARED = ("/workspace", "/logs/verifier", "/logs")


def host(tmp_path: Path, *parts: str) -> str:
    """宿主机路径的正斜杠写法，独立于被测代码算出来。"""
    return "/".join([tmp_path.joinpath("trial").as_posix(), *parts])


def test_only_whole_path_tokens_are_replaced(tmp_path):
    paths = PathMap(tmp_path / "trial", DECLARED)
    text = (
        'a "/workspace/Python__0.py" b /workspace c /workspace2 d ../workspace'
        " e file:///workspace f /logs/verifier/reward.txt g /logs h"
    )
    assert paths.rewrite(text) == (
        f'a "{host(tmp_path, "workspace")}/Python__0.py" b {host(tmp_path, "workspace")}'
        " c /workspace2 d ../workspace e file:///workspace"
        f" f {host(tmp_path, 'logs', 'verifier')}/reward.txt"
        f" g {host(tmp_path, 'logs')} h"
    )


def test_replacement_never_contains_a_backslash(tmp_path):
    # Windows 上是正斜杠的盘符路径，Git Bash 和原生程序都认；其他系统本来就是正斜杠
    result = PathMap(tmp_path / "trial", ("/workspace",)).rewrite("cd /workspace")
    assert result == f"cd {host(tmp_path, 'workspace')}"
    assert "\\" not in result


def test_undeclared_paths_are_left_alone(tmp_path):
    result = PathMap(tmp_path / "trial", ("/workspace",)).rewrite("bash /solution/solve.sh")
    assert result == "bash /solution/solve.sh"


def test_host_path_maps_into_the_trial_dir(tmp_path):
    paths = PathMap(tmp_path / "trial", DECLARED)
    expected = tmp_path / "trial" / "solution" / "solve.sh"
    assert paths.host_path(EnvPath("/solution/solve.sh")) == expected


@pytest.mark.parametrize(
    "bad",
    ["/workspace/../etc", "workspace", "/workspace/./x/../../y", "/c:/x", "/a\\b"],
    ids=["dot_dot", "relative", "dot_dot_after_dot", "drive_colon", "backslash"],
)
def test_host_path_rejects_paths_that_escape_or_cannot_exist(tmp_path, bad):
    paths = PathMap(tmp_path / "trial", DECLARED)
    with pytest.raises(EnvironmentError) as excinfo:
        paths.host_path(EnvPath(bad))
    assert bad in str(excinfo.value)


@pytest.mark.parametrize("kind", ["relative", "space", "chinese", "metachar"])
def test_trial_dir_must_be_absolute_and_shell_safe(tmp_path, kind):
    bad = {
        "relative": Path("relative/trial"),
        "space": tmp_path / "with space",
        "chinese": tmp_path / "试验",
        "metachar": tmp_path / "a&b",
    }[kind]
    with pytest.raises(EnvironmentError) as excinfo:
        check_trial_dir(bad)
    assert str(bad) in str(excinfo.value)


def test_a_clean_trial_dir_passes_through(tmp_path):
    trial = tmp_path / "trial-1_2.3"
    assert check_trial_dir(trial) == trial


def test_copy_tree_rewrites_only_utf8_text_files(tmp_path, monkeypatch):
    monkeypatch.setattr(rewrite, "TEXT_LIMIT", 64)
    source = tmp_path / "source"
    nested = source / "nested"
    nested.mkdir(parents=True)
    (source / "t.py").write_text('p = "/workspace/Python__0.py"\n', encoding="utf-8", newline="\n")
    (source / "binary.bin").write_bytes(b"\x00/workspace\x00")
    (source / "big.txt").write_text("/workspace" * 20, encoding="utf-8")
    (source / "gbk.txt").write_bytes("路径 /workspace".encode("gbk"))
    (source / "run.sh").write_bytes(b"cd /workspace\r\n")
    (nested / "n.py").write_text('"/workspace/x.py"', encoding="utf-8")

    PathMap(tmp_path / "trial", ("/workspace",)).copy_tree(source, EnvPath("/tests"))

    out = tmp_path / "trial" / "tests"
    workspace = host(tmp_path, "workspace")
    assert (out / "t.py").read_bytes() == f'p = "{workspace}/Python__0.py"\n'.encode()
    assert (out / "binary.bin").read_bytes() == b"\x00/workspace\x00"
    assert (out / "big.txt").read_bytes() == (source / "big.txt").read_bytes()
    assert (out / "gbk.txt").read_bytes() == "路径 /workspace".encode("gbk")
    assert (out / "run.sh").read_bytes() == f"cd {workspace}\n".encode()
    assert (out / "nested" / "n.py").read_bytes() == f'"{workspace}/x.py"'.encode()


def test_copy_tree_keeps_crlf_in_files_that_are_not_shell_scripts(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "t.py").write_bytes(b"x = '/workspace'\r\n")

    PathMap(tmp_path / "trial", ("/workspace",)).copy_tree(source, EnvPath("/tests"))

    workspace = host(tmp_path, "workspace")
    assert (tmp_path / "trial" / "tests" / "t.py").read_bytes() == (
        f"x = '{workspace}'\r\n".encode()
    )


def test_copy_tree_merges_into_an_existing_target(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.txt").write_text("new /workspace\n", encoding="utf-8", newline="\n")
    target = tmp_path / "trial" / "tests"
    target.mkdir(parents=True)
    (target / "a.txt").write_text("old\n", encoding="utf-8")
    (target / "kept.txt").write_text("keep\n", encoding="utf-8")

    PathMap(tmp_path / "trial", ("/workspace",)).copy_tree(source, EnvPath("/tests"))

    assert (target / "a.txt").read_bytes() == f"new {host(tmp_path, 'workspace')}\n".encode()
    assert (target / "kept.txt").read_text(encoding="utf-8") == "keep\n"


def test_copy_tree_rejects_a_source_that_is_not_a_directory(tmp_path):
    file_path = tmp_path / "a.txt"
    file_path.write_text("a", encoding="utf-8")
    with pytest.raises(EnvironmentError) as excinfo:
        PathMap(tmp_path / "trial", ("/tests",)).copy_tree(file_path, EnvPath("/tests"))
    assert str(file_path) in str(excinfo.value)


def _symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"本机不能创建符号链接：{exc}")


def test_copy_tree_rejects_a_symlink_that_escapes_the_source(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.txt").write_text("a", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    _symlink(source / "link.txt", outside)

    with pytest.raises(EnvironmentError) as excinfo:
        PathMap(tmp_path / "trial", ("/tests",)).copy_tree(source, EnvPath("/tests"))
    assert str(source / "link.txt") in str(excinfo.value)


def test_copy_tree_copies_an_internal_symlink_as_a_regular_file(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.txt").write_text("a", encoding="utf-8")
    _symlink(source / "link.txt", source / "a.txt")

    PathMap(tmp_path / "trial", ("/tests",)).copy_tree(source, EnvPath("/tests"))

    copied = tmp_path / "trial" / "tests" / "link.txt"
    assert not copied.is_symlink()
    assert copied.read_text(encoding="utf-8") == "a"


def test_copy_tree_rejects_a_symlink_to_a_directory(tmp_path):
    source = tmp_path / "source"
    (source / "real").mkdir(parents=True)
    (source / "real" / "a.txt").write_text("a", encoding="utf-8")
    _symlink(source / "alias", source / "real")

    with pytest.raises(EnvironmentError):
        PathMap(tmp_path / "trial", ("/tests",)).copy_tree(source, EnvPath("/tests"))


@pytest.mark.skipif(sys.platform != "win32", reason="目录连接点是 Windows 才有的")
def test_copy_tree_rejects_a_junction_to_a_directory(tmp_path):
    # 目录连接点不需要特权就能建，作用等同指向目录的符号链接，在本机可以真跑
    import _winapi

    source = tmp_path / "source"
    (source / "real").mkdir(parents=True)
    (source / "real" / "a.txt").write_text("a", encoding="utf-8")
    _winapi.CreateJunction(str(source / "real"), str(source / "alias"))

    with pytest.raises(EnvironmentError) as excinfo:
        PathMap(tmp_path / "trial", ("/tests",)).copy_tree(source, EnvPath("/tests"))
    assert str(source / "alias") in str(excinfo.value)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 上的路径写法在 Windows 上另有规则")
def test_host_path_on_posix_is_the_native_path(tmp_path):
    paths = PathMap(tmp_path / "trial", ("/workspace",))
    assert str(paths.host_path(EnvPath("/workspace"))) == str(tmp_path / "trial" / "workspace")
