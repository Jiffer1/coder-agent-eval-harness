"""使用 registry 来源的档位：从选题到下载再到解析的完整流程。"""

import json
import subprocess
import urllib.request
from collections.abc import Callable
from pathlib import Path

import pytest

from trackday.tasks import (
    GitSource,
    LocalProfile,
    RegistryDataset,
    Selection,
    SourceError,
    Tier,
    TierError,
    resolve_tasks,
)
from trackday.tasks.git_checkout import cache_path_for
from trackday.tasks.source import find_task
from trackday.tasks.tier import select_names

NAMES = [f"t{index}" for index in range(1, 7)]
DIFFICULTIES = dict(zip(NAMES, ["easy", "hard", "easy", "hard", "easy", "hard"], strict=True))


def task_files(name: str) -> dict[str, str]:
    base = f"datasets/ds-a/{name}"
    header = 'version = "1.0"\n\n[metadata]\n'
    return {
        f"{base}/task.toml": f'{header}difficulty = "{DIFFICULTIES[name]}"\n',
        f"{base}/instruction.md": f"合成题目 {name}\n",
        f"{base}/tests/test.sh": "#!/bin/bash\nexit 0\n",
        f"{base}/environment/workspace/main.py": "x = 1\n",
    }


SIX_TASK_REPO: dict[str, str] = {}
for name in NAMES:
    SIX_TASK_REPO.update(task_files(name))


def make_tier(
    profile: LocalProfile,
    *,
    count: int = 3,
    filters: dict[str, tuple[str, ...]] | None = None,
) -> Tier:
    return Tier(
        name="test",
        description="",
        source=RegistryDataset("ds-a", "1.0"),
        select=Selection(count=count, seed=0, filters=filters or {}),
        local=profile,
    )


@pytest.fixture
def setup(
    make_git_repo: Callable[..., tuple[str, str]], tmp_path: Path, monkeypatch
) -> tuple[Path, str, str]:
    """现建一个 6 道题的仓库和指向它的 registry。返回 (缓存目录, 仓库地址, 提交号)。"""
    uri, sha = make_git_repo(SIX_TASK_REPO)
    registry = tmp_path / "registry.json"
    registry.write_text(
        json.dumps(
            [
                {
                    "name": "ds-a",
                    "version": "1.0",
                    "tasks": [
                        {
                            "name": name,
                            "git_url": uri,
                            "git_commit_id": sha,
                            "path": f"datasets/ds-a/{name}",
                        }
                        for name in NAMES
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TRACKDAY_REGISTRY_URL", registry.as_uri())
    return tmp_path / "cache", uri, sha


def dirs_in_cache(cache: Path, uri: str, sha: str) -> dict[str, list[str]]:
    """缓存里每道题目录下的文件（相对路径），只看确实被取下来的题目。"""
    root = cache_path_for(uri, sha, cache_dir=cache) / "datasets" / "ds-a"
    return {
        path.name: sorted(
            item.relative_to(path).as_posix() for item in path.rglob("*") if item.is_file()
        )
        for path in root.iterdir()
        if path.is_dir()
    }


def test_resolves_the_selected_tasks_with_their_pins(setup, profile):
    cache, uri, sha = setup
    tasks = resolve_tasks(make_tier(profile), cache_dir=cache)
    assert len(tasks) == 3
    assert [task.id for task in tasks] == sorted(task.id for task in tasks)
    for task in tasks:
        assert task.source == GitSource(uri, sha, f"datasets/ds-a/{task.name}", "ds-a")
        assert task.unsupported == ()


def test_without_a_filter_only_the_selected_dirs_are_downloaded(setup, profile):
    cache, uri, sha = setup
    tasks = resolve_tasks(make_tier(profile), cache_dir=cache)
    downloaded = dirs_in_cache(cache, uri, sha)
    assert sorted(downloaded) == sorted(task.name for task in tasks)
    for files in downloaded.values():
        assert "tests/test.sh" in files


def test_with_a_filter_only_task_toml_of_the_others_is_downloaded(setup, profile):
    cache, uri, sha = setup
    tier = make_tier(profile, count=2, filters={"difficulty": ("easy",)})
    tasks = resolve_tasks(tier, cache_dir=cache)
    assert len(tasks) == 2
    # 选中的都是 easy，并且被完整取下来
    for task in tasks:
        assert DIFFICULTIES[task.name] == "easy"
        assert "tests/test.sh" in dirs_in_cache(cache, uri, sha)[task.name]
    # 其余题目只取了 task.toml，用来读 metadata
    for name, files in dirs_in_cache(cache, uri, sha).items():
        if name not in {task.name for task in tasks}:
            assert files == ["task.toml"]


def test_selection_equals_select_names_on_the_registry_names(setup, profile):
    cache, _, _ = setup
    tier = make_tier(profile, count=4)
    expected = sorted(f"ds-a/{name}" for name in select_names(NAMES, tier.select))
    assert [task.id for task in resolve_tasks(tier, cache_dir=cache)] == expected


def test_second_resolve_touches_neither_the_network_nor_fetch(setup, profile, monkeypatch):
    cache, _, _ = setup
    tier = make_tier(profile)
    first = [task.id for task in resolve_tasks(tier, cache_dir=cache)]

    commands: list[list[str]] = []
    real_run = subprocess.run

    def spy(*args, **kwargs):
        commands.append(args[0])
        return real_run(*args, **kwargs)

    def no_network(*args, **kwargs):
        raise AssertionError("有缓存时不应该联网")

    monkeypatch.setattr(subprocess, "run", spy)
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    assert [task.id for task in resolve_tasks(tier, cache_dir=cache)] == first
    assert commands
    assert all("fetch" not in command for command in commands)


def test_find_task_fetches_a_single_task(setup, profile):
    cache, uri, sha = setup
    tier = make_tier(profile, count=3)
    task = find_task(tier, "ds-a/t6", cache_dir=cache)
    assert task.id == "ds-a/t6"
    assert task.source == GitSource(uri, sha, "datasets/ds-a/t6", "ds-a")
    assert "tests/test.sh" in dirs_in_cache(cache, uri, sha)["t6"]


def test_find_task_with_another_dataset_is_an_error(setup, profile):
    cache, _, _ = setup
    with pytest.raises(SourceError, match="other"):
        find_task(make_tier(profile), "other/t1", cache_dir=cache)


def test_find_task_with_an_unknown_task_is_an_error(setup, profile):
    cache, _, _ = setup
    with pytest.raises(SourceError, match="nope"):
        find_task(make_tier(profile), "ds-a/nope", cache_dir=cache)


def test_count_above_available_is_an_error(setup, profile):
    cache, _, _ = setup
    with pytest.raises(TierError, match="只有 6 道"):
        resolve_tasks(make_tier(profile, count=7), cache_dir=cache)
