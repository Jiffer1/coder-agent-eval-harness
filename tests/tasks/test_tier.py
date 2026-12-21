"""档位文件的加载、校验与选题。"""

from pathlib import Path

import pytest

from trackday.tasks import (
    LocalDataset,
    LocalProfile,
    RegistryDataset,
    Selection,
    TierError,
    load_tier,
)
from trackday.tasks.tier import BUILTIN_TIERS, passes_filter, select_names

NAMES_100 = [f"python-{i}" for i in range(100)]
# 2026-12-21 独立算出的基准值
GOLDEN_SEED_0 = [
    "python-13",
    "python-39",
    "python-43",
    "python-53",
    "python-55",
    "python-57",
    "python-64",
    "python-65",
    "python-68",
    "python-97",
]
GOLDEN_SEED_1 = [
    "python-16",
    "python-22",
    "python-24",
    "python-38",
    "python-60",
    "python-63",
    "python-66",
    "python-74",
    "python-84",
    "python-97",
]

QUICK_PROFILE = LocalProfile(
    runtime="python",
    python="3.12",
    deps=("pytest", "numpy"),
    workspace_from="environment/workspace",
    workspace_path="/workspace",
    tests_path="/tests",
    verifier_logs_path="/logs/verifier",
)

LOCAL_BLOCK = """
[local]
runtime = "python"
python = "3.12"
deps = ["pytest"]
workspace_from = "environment/workspace"
workspace_path = "/workspace"
tests_path = "/tests"
verifier_logs_path = "/logs/verifier"
"""


def tier_text(
    source: str = 'registry = "ds@1.0"', *, count: int = 3, runtime: str = "python"
) -> str:
    return f"""
name = "mine"
description = "测试用"

[source]
{source}

[select]
count = {count}
seed = 0

[local]
runtime = "{runtime}"
python = "3.12"
deps = ["pytest"]
workspace_from = "environment/workspace"
workspace_path = "/workspace"
tests_path = "/tests"
verifier_logs_path = "/logs/verifier"
"""


def write_tier(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "tier.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_builtin_tiers_are_read_from_the_package():
    assert BUILTIN_TIERS == ("quick",)
    tier = load_tier("quick")
    assert tier.name == "quick"
    assert tier.source == RegistryDataset("humanevalfix", "1.0")
    assert tier.select == Selection(count=30, seed=0, filters={})
    assert tier.local == QUICK_PROFILE


@pytest.mark.parametrize(
    ("seed", "expected"),
    [(0, GOLDEN_SEED_0), (1, GOLDEN_SEED_1)],
)
def test_selection_matches_the_golden_values(seed, expected):
    assert select_names(NAMES_100, Selection(count=10, seed=seed, filters={})) == expected


def test_selection_two_of_five():
    assert select_names(list("abcde"), Selection(count=2, seed=0, filters={})) == ["d", "e"]


def test_selection_ignores_input_order_and_duplicates():
    shuffled = NAMES_100[::-1] + NAMES_100[:5]
    assert select_names(shuffled, Selection(count=10, seed=0, filters={})) == GOLDEN_SEED_0


def test_count_above_available_is_an_error():
    with pytest.raises(TierError, match="只有 5 道"):
        select_names(list("abcde"), Selection(count=6, seed=0, filters={}))


def test_custom_local_tier_loads_and_resolves_path_next_to_the_file(tmp_path):
    path = write_tier(tmp_path, tier_text('local = "./dataset"'))
    tier = load_tier(path)
    assert tier.source == LocalDataset(path=tmp_path / "dataset")
    assert tier.description == "测试用"
    assert tier.select == Selection(count=3, seed=0, filters={})


def test_seed_defaults_to_zero_and_filter_is_read(tmp_path):
    path = write_tier(tmp_path, tier_text(count=3) + '\n[select.filter]\ndifficulty = ["easy"]\n')
    tier = load_tier(path)
    assert tier.select == Selection(count=3, seed=0, filters={"difficulty": ("easy",)})


@pytest.mark.parametrize(
    ("text", "field"),
    [
        (tier_text('registry = "ds@1.0"\nlocal = "./x"', count=1), "source"),
        (tier_text(count=0), "count"),
        (tier_text(runtime="node"), "runtime"),
        (tier_text('registry = "no-at-sign"'), "registry"),
        ('name = "x"\n[source]\nregistry = "ds@1.0"\n[select]\ncount = 1\n', "local"),
        ('name = "x"\n[source]\nlocal = "./x"\n[local]\nruntime = "python"\n', "count"),
    ],
)
def test_invalid_tier_files_name_the_file_and_the_field(tmp_path, text, field):
    path = write_tier(tmp_path, text)
    with pytest.raises(TierError) as excinfo:
        load_tier(path)
    assert str(path) in str(excinfo.value)
    assert field in str(excinfo.value)


def test_unknown_tier_name_lists_the_builtin_tiers():
    with pytest.raises(TierError, match="quick"):
        load_tier("no-such-tier")


def test_filter_on_scalar_matches_only_listed_values():
    filters = {"difficulty": ("easy",)}
    assert passes_filter({"difficulty": "easy"}, filters)
    assert not passes_filter({"difficulty": "hard"}, filters)
    assert not passes_filter({}, filters)


def test_filter_on_list_matches_when_they_intersect():
    filters = {"tags": ("x",)}
    assert passes_filter({"tags": ["x", "y"]}, filters)
    assert not passes_filter({"tags": ["y", "z"]}, filters)


def test_filter_with_two_keys_requires_both():
    filters = {"difficulty": ("easy",), "category": ("debugging",)}
    assert passes_filter({"difficulty": "easy", "category": "debugging"}, filters)
    assert not passes_filter({"difficulty": "easy", "category": "other"}, filters)


def test_no_filter_passes_everything():
    assert passes_filter({}, {})
    assert passes_filter({"difficulty": "hard"}, {})
