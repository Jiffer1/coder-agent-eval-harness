"""对真实的 quick 档做端到端联调。

需要联网，默认不跑。显式指定才执行：

    python -m pytest -q -m network

用的是临时缓存目录，不碰用户真实的缓存。
"""

import json
from pathlib import Path

import pytest
from pytest import MonkeyPatch

from trackday.cli import main
from trackday.tasks import Task, load_tier, resolve_tasks
from trackday.tasks.source import find_task

pytestmark = pytest.mark.network

# 2026-12-21 独立算出的基准值：humanevalfix@1.0 共 164 题，count = 30，seed = 0。
GOLDEN = sorted(
    """python-107 python-114 python-12 python-120 python-13 python-131 python-145 python-148
    python-156 python-158 python-163 python-20 python-22 python-23 python-27 python-32
    python-33 python-4 python-44 python-48 python-51 python-6 python-61 python-63
    python-68 python-69 python-74 python-8 python-86 python-87""".split()
)
SCRIPTS = ("tests/test.sh", "solution/solve.sh")


@pytest.fixture(scope="module")
def quick(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[Task]]:
    """联网下载一次真实的 quick 档，模块内的测试共用。"""
    cache = tmp_path_factory.mktemp("trackday-cache")
    with MonkeyPatch.context() as patch:
        patch.delenv("TRACKDAY_REGISTRY_URL", raising=False)
        patch.delenv("TRACKDAY_CACHE_DIR", raising=False)
        tasks = resolve_tasks(load_tier("quick"), cache_dir=cache)
    return cache, tasks


def test_resolves_exactly_the_golden_tasks(quick):
    _, tasks = quick
    assert [task.id for task in tasks] == [f"humanevalfix/{name}" for name in GOLDEN]


def test_every_task_parses_and_is_ready_for_local_runs(quick):
    _, tasks = quick
    for task in tasks:
        assert task.unsupported == (), task.id
        assert (task.path / "environment" / "workspace").is_dir(), task.id
        assert task.verifier_timeout_sec == 600.0, task.id


def test_only_the_selected_dirs_are_in_the_cache(quick):
    cache, _ = quick
    dataset = (cache / "git" / "github.com" / "laude-institute" / "harbor-datasets").glob(
        "*/datasets/humanevalfix"
    )
    names = sorted(path.name for root in dataset for path in root.iterdir() if path.is_dir())
    assert names == GOLDEN


def test_scripts_keep_lf_line_endings(quick):
    _, tasks = quick
    for task in tasks:
        for relative in SCRIPTS:
            data = (task.path / relative).read_bytes()
            assert b"\r" not in data, f"{task.id}/{relative}"


def test_show_reaches_a_task_outside_the_selection(quick, capsys, monkeypatch):
    cache, _ = quick
    # python-0 不在选中的 30 题里，show 仍然能按数据集把它取出来
    assert "python-0" not in GOLDEN
    monkeypatch.setenv("TRACKDAY_CACHE_DIR", str(cache))
    monkeypatch.delenv("TRACKDAY_REGISTRY_URL", raising=False)
    assert main(["tasks", "show", "humanevalfix/python-0", "--tier", "quick"]) == 0
    out = capsys.readouterr().out
    assert "def has_close_elements" in out
    assert "600 秒" in out
    # 标准答案的路径（Windows 上是反斜杠，所以只认文件名）
    assert "solve.sh" in out


def test_cli_list_json_matches_the_golden_tasks(quick, capsys, monkeypatch):
    cache, _ = quick
    monkeypatch.setenv("TRACKDAY_CACHE_DIR", str(cache))
    monkeypatch.delenv("TRACKDAY_REGISTRY_URL", raising=False)
    assert main(["tasks", "list", "--tier", "quick", "--json"]) == 0
    raw = capsys.readouterr().out
    assert raw.isascii()
    data = json.loads(raw)
    assert [item["id"] for item in data] == [f"humanevalfix/{name}" for name in GOLDEN]
    for item in data:
        for key in ("id", "path", "agent_timeout_sec", "verifier_timeout_sec", "unsupported"):
            assert key in item


def test_find_task_agrees_with_the_registry(quick):
    cache, _ = quick
    tier = load_tier("quick")
    task = find_task(tier, "humanevalfix/python-163", cache_dir=cache)
    assert task.id == "humanevalfix/python-163"
    assert task.source.commit == "ab02ff13250fae8d91b93a6e4c11ce0bdcb78215"
    assert task.source.path == "datasets/humanevalfix/python-163"
