"""全部测试共用的夹具。"""

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from trackday.tasks import LocalProfile

# 夹具目录里放着题目自带的测试文件。它们是被测数据，不是我们的测试，不能被 pytest 收集。
collect_ignore = ["fixtures"]

# 与开发机的 git 配置隔离，测试结果不随机器变化。
_ISOLATED_GIT = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
    "GIT_AUTHOR_NAME": "trackday-test",
    "GIT_AUTHOR_EMAIL": "trackday-test@example.com",
    "GIT_COMMITTER_NAME": "trackday-test",
    "GIT_COMMITTER_EMAIL": "trackday-test@example.com",
}

THREE_TASK_REPO = {
    "datasets/ds-a/t1/task.toml": 'version = "1.0"\n\n[metadata]\ndifficulty = "easy"\n',
    "datasets/ds-a/t1/tests/test.sh": "#!/bin/bash\nline1\nline2\n",
    "datasets/ds-a/t2/task.toml": 'version = "1.0"\n\n[metadata]\ndifficulty = "hard"\n',
    "datasets/ds-a/t2/tests/test.sh": "#!/bin/bash\nline1\n",
    "datasets/ds-a/t3/task.toml": 'version = "1.0"\n\n[metadata]\ndifficulty = "easy"\n',
    "datasets/ds-a/t3/tests/test.sh": "#!/bin/bash\nline1\n",
    "other/README.md": "与题目无关的文件\n",
}


@pytest.fixture
def profile() -> LocalProfile:
    """与内置 quick 档一致的本机运行信息。"""
    return LocalProfile(
        runtime="python",
        python="3.12",
        deps=("pytest", "numpy"),
        workspace_from="environment/workspace",
        workspace_path="/workspace",
        tests_path="/tests",
        verifier_logs_path="/logs/verifier",
    )


@pytest.fixture
def git() -> Callable[..., str]:
    """在仓库里执行一条 git 命令并返回标准输出，失败时测试直接报错。"""

    def run(repo: Path, *args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=os.environ,
        )
        return result.stdout

    return run


def _write_files(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def make_git_repo(tmp_path: Path) -> Callable[..., tuple[str, str]]:
    """现建一个源仓库并提交，返回它的 file:// 地址和提交号。"""

    def make(files: dict[str, str], name: str = "src") -> tuple[str, str]:
        source = tmp_path / name
        _write_files(source, files)
        env = dict(os.environ)
        env.update(_ISOLATED_GIT)
        for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "init")):
            subprocess.run(
                ["git", "-C", str(source), *args],
                check=True,
                capture_output=True,
                env=env,
            )
        sha = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        ).stdout.strip()
        return source.as_uri(), sha

    return make


@pytest.fixture
def git_repo(make_git_repo) -> tuple[str, str]:
    """含 3 道题和一个无关目录的源仓库，返回 (地址, 提交号)。"""
    return make_git_repo(THREE_TASK_REPO)


@pytest.fixture
def hostile_autocrlf(monkeypatch) -> None:
    """模拟一台把 git 配成 autocrlf=true 的机器（中文 Windows 的常见状态）。"""
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.autocrlf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "true")
