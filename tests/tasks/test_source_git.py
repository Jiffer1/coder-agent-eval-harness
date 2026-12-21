"""按固定提交从 git 仓库取出部分目录。"""

from pathlib import Path

import pytest

from trackday.tasks import SourceError
from trackday.tasks.git_checkout import cache_path_for, materialize, run_git


def materialized(root: Path) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.parts
    )


def test_materializes_only_the_requested_dirs(tmp_path, git_repo):
    uri, sha = git_repo
    cache = tmp_path / "cache"
    root = materialize(uri, sha, dirs=["datasets/ds-a/t1"], cache_dir=cache)
    assert materialized(root) == [
        "datasets/ds-a/t1/task.toml",
        "datasets/ds-a/t1/tests/test.sh",
    ]
    assert root == cache_path_for(uri, sha, cache_dir=cache)
    assert root.is_dir()


def test_second_call_widens_and_keeps_a_union_of_patterns(tmp_path, git_repo, git):
    uri, sha = git_repo
    cache = tmp_path / "cache"
    materialize(uri, sha, dirs=["datasets/ds-a/t1"], cache_dir=cache)
    root = materialize(uri, sha, dirs=["datasets/ds-a/t1", "datasets/ds-a/t2"], cache_dir=cache)
    assert materialized(root) == [
        "datasets/ds-a/t1/task.toml",
        "datasets/ds-a/t1/tests/test.sh",
        "datasets/ds-a/t2/task.toml",
        "datasets/ds-a/t2/tests/test.sh",
    ]
    assert git(root, "sparse-checkout", "list").split() == [
        "/datasets/ds-a/t1/",
        "/datasets/ds-a/t2/",
    ]


def test_file_only_patterns(tmp_path, git_repo):
    uri, sha = git_repo
    root = materialize(
        uri,
        sha,
        files=["datasets/ds-a/t1/task.toml", "datasets/ds-a/t2/task.toml"],
        cache_dir=tmp_path / "cache",
    )
    assert materialized(root) == [
        "datasets/ds-a/t1/task.toml",
        "datasets/ds-a/t2/task.toml",
    ]


def test_line_endings_survive_a_hostile_autocrlf(tmp_path, git_repo, hostile_autocrlf):
    uri, sha = git_repo
    root = materialize(uri, sha, dirs=["datasets/ds-a/t1"], cache_dir=tmp_path / "cache")
    data = (root / "datasets/ds-a/t1/tests/test.sh").read_bytes()
    assert b"line1\nline2\n" in data
    assert b"\r" not in data


def test_second_call_with_the_same_commit_does_not_fetch(tmp_path, git_repo):
    uri, sha = git_repo
    cache = tmp_path / "cache"
    commands: list[str] = []

    def recording(args, *, cwd, stdin=None, timeout=60.0):
        commands.append(args[0])
        return run_git(args, cwd=cwd, stdin=stdin, timeout=timeout)

    materialize(uri, sha, dirs=["datasets/ds-a/t1"], cache_dir=cache, runner=recording)
    first = list(commands)
    commands.clear()
    materialize(uri, sha, dirs=["datasets/ds-a/t1"], cache_dir=cache, runner=recording)
    assert "fetch" in first
    assert "fetch" not in commands
    assert "checkout" not in commands


def test_missing_commit_is_an_error(tmp_path, git_repo):
    uri, _ = git_repo
    with pytest.raises(SourceError) as excinfo:
        materialize(
            uri,
            "0" * 40,
            dirs=["datasets/ds-a/t1"],
            cache_dir=tmp_path / "cache",
            sleep=lambda seconds: None,
        )
    assert "000000000000" in str(excinfo.value)


def test_unrecognized_url_is_an_error():
    with pytest.raises(SourceError):
        cache_path_for("not a url", "0" * 40, cache_dir=Path("cache"))


def test_cache_path_for_github_and_file_urls():
    cache = Path("cache")
    assert cache_path_for("https://github.com/owner/repo.git", "a" * 40, cache_dir=cache) == (
        cache / "git" / "github.com" / "owner" / "repo" / ("a" * 40)
    )
    assert cache_path_for("file:///C:/work/x/src", "b" * 40, cache_dir=cache) == (
        cache / "git" / "file" / "x" / "src" / ("b" * 40)
    )
