"""本地来源的 resolve_tasks，以及缓存目录的解析。"""

import shutil
import sys
from pathlib import Path

import pytest

from trackday.tasks import (
    LocalDataset,
    LocalProfile,
    LocalSource,
    RegistryDataset,
    Selection,
    SourceError,
    Tier,
    TierError,
    resolve_tasks,
)
from trackday.tasks.source import cache_root

DATASET_B = Path(__file__).resolve().parents[1] / "fixtures" / "dataset-b"


def make_tier(
    path: Path,
    profile: LocalProfile,
    *,
    count: int = 2,
    seed: int = 0,
    filters: dict[str, tuple[str, ...]] | None = None,
) -> Tier:
    return Tier(
        name="test",
        description="",
        source=LocalDataset(path=path),
        select=Selection(count=count, seed=seed, filters=filters or {}),
        local=profile,
    )


def test_resolves_sorted_valid_tasks_from_a_dataset_dir(profile):
    tasks = resolve_tasks(make_tier(DATASET_B, profile))
    # 排序后是 alpha、beta、delta、epsilon、gamma。5 道抽 2 道、种子 0 抽中的是第 4、5 个位置
    # （对应基准值 a 到 e 里的 d、e），也就是 epsilon 和 gamma
    assert [task.id for task in tasks] == ["dataset-b/epsilon", "dataset-b/gamma"]
    assert all(task.unsupported == () for task in tasks)
    for task in tasks:
        assert task.source == LocalSource(path=DATASET_B / task.name, dataset="dataset-b")


def test_single_task_dir_is_its_own_dataset(profile):
    tasks = resolve_tasks(make_tier(DATASET_B / "alpha", profile, count=1))
    assert [task.id for task in tasks] == ["local/alpha"]
    assert tasks[0].dataset == "local"


def test_filter_narrows_before_selecting(profile):
    tier = make_tier(DATASET_B, profile, count=2, filters={"difficulty": ("easy",)})
    assert [task.id for task in resolve_tasks(tier)] == ["dataset-b/alpha", "dataset-b/delta"]


def test_dir_without_tasks_is_an_error(tmp_path, profile):
    with pytest.raises(SourceError, match="没有找到题目"):
        resolve_tasks(make_tier(tmp_path, profile))


def test_missing_dir_is_an_error(tmp_path, profile):
    with pytest.raises(SourceError, match="没有找到题目"):
        resolve_tasks(make_tier(tmp_path / "nope", profile))


def test_broken_task_in_a_dataset_is_an_error(tmp_path, profile):
    dataset = tmp_path / "dataset"
    shutil.copytree(DATASET_B / "alpha", dataset / "alpha")
    (dataset / "broken").mkdir()
    (dataset / "broken" / "task.toml").write_text("version = \n", encoding="utf-8")
    with pytest.raises(SourceError) as excinfo:
        resolve_tasks(make_tier(dataset, profile, count=1))
    assert str(dataset / "broken") in str(excinfo.value)


def test_count_above_available_is_an_error(profile):
    with pytest.raises(TierError, match="只有 5 道"):
        resolve_tasks(make_tier(DATASET_B, profile, count=6))


def test_registry_tier_is_not_implemented_yet(profile):
    tier = Tier("t", "", RegistryDataset("ds", "1.0"), Selection(1, 0, {}), profile)
    with pytest.raises(SourceError):
        resolve_tasks(tier)


def test_cache_root_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKDAY_CACHE_DIR", str(tmp_path / "env"))
    # 显式传参优先于环境变量
    assert cache_root(tmp_path / "explicit") == tmp_path / "explicit"
    assert cache_root() == tmp_path / "env"


def test_cache_root_platform_default(tmp_path, monkeypatch):
    monkeypatch.delenv("TRACKDAY_CACHE_DIR", raising=False)
    if sys.platform == "win32":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
        expected = tmp_path / "local" / "trackday"
    else:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
        expected = tmp_path / "cache" / "trackday"
    assert cache_root() == expected
    # 只算路径，不创建目录
    assert not expected.exists()
