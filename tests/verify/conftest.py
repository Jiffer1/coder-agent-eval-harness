"""verify 模块共用的夹具：现场造的合成题，和启动好的本机环境。"""

from collections.abc import Callable, Mapping
from pathlib import Path
from types import SimpleNamespace

import pytest

from trackday.environment import open_local
from trackday.tasks import Task, parse_task

DEFAULT_TASK_TOML = 'version = "1.0"\n\n[verifier]\ntimeout_sec = 60.0\n'


@pytest.fixture
def make_task(make_profile) -> Callable[..., Task]:
    """现场造一道合成题：``make_task(目录, test_sh="…")``。写出的文件一律是 LF。"""

    def make(
        directory: Path,
        *,
        test_sh: str,
        workspace: Mapping[str, str] | None = None,
        task_toml: str | None = None,
    ) -> Task:
        files = {
            "task.toml": DEFAULT_TASK_TOML if task_toml is None else task_toml,
            "instruction.md": "修好这道题。\n",
            "tests/test.sh": test_sh,
            **{f"environment/workspace/{name}": text for name, text in (workspace or {}).items()},
        }
        (directory / "environment" / "workspace").mkdir(parents=True, exist_ok=True)
        for relative, text in files.items():
            path = directory / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        return parse_task(directory, profile=make_profile())

    return make


@pytest.fixture
def local_env(tmp_path, make_profile, bare_venv):
    """启动好的本机环境、它的试验目录和档位。测试结束时 ``stop()``。"""
    trial = tmp_path / "trial"
    environment = open_local(trial, make_profile(), cache_dir=bare_venv.cache)
    environment.start()
    try:
        yield SimpleNamespace(env=environment, trial=trial, profile=make_profile())
    finally:
        environment.stop()
