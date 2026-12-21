"""数据对象与异常的行为。"""

import dataclasses
import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from trackday.tasks import (
    GitSource,
    LocalDataset,
    LocalProfile,
    LocalSource,
    Problem,
    RegistryDataset,
    Selection,
    Task,
    TaskFormatError,
    Tier,
    TierError,
    TrackdayError,
)


def make_task(**overrides) -> Task:
    base: dict = dict(
        id="ds-a/t1",
        name="t1",
        dataset="ds-a",
        path=Path("t1"),
        instruction="修好它",
        agent_timeout_sec=600.0,
        verifier_timeout_sec=600.0,
        tests_dir=Path("t1/tests"),
        solution_script=Path("t1/solution/solve.sh"),
        metadata={"difficulty": "easy"},
        source=LocalSource(path=Path("ds-a/t1"), dataset="ds-a"),
        unsupported=(),
        cpus=1.0,
        memory_mb=2048,
        storage_mb=4096,
    )
    base.update(overrides)
    return Task(**base)


def make_profile() -> LocalProfile:
    return LocalProfile(
        runtime="python",
        python="3.12",
        deps=("pytest",),
        workspace_from="environment/workspace",
        workspace_path="/workspace",
        tests_path="/tests",
        verifier_logs_path="/logs/verifier",
    )


def test_to_dict_is_json_serializable_and_has_required_keys():
    data = json.loads(json.dumps(make_task().to_dict(), ensure_ascii=False))
    for key in (
        "id",
        "path",
        "agent_timeout_sec",
        "verifier_timeout_sec",
        "unsupported",
        "cpus",
        "memory_mb",
        "storage_mb",
    ):
        assert key in data
    # 路径转成了字符串，元组转成了列表
    assert data["path"] == "t1"
    assert data["unsupported"] == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (LocalSource(path=Path("ds-a/t1"), dataset="ds-a"), {"kind": "local"}),
        (
            GitSource("https://example.com/a/b.git", "0" * 40, "datasets/ds-a/t1", "ds-a"),
            {"kind": "git", "git_url": "https://example.com/a/b.git", "commit": "0" * 40},
        ),
    ],
)
def test_to_dict_describes_the_source(source, expected):
    data = make_task(source=source).to_dict()
    assert data["source"]["kind"] == expected["kind"]
    for key, value in expected.items():
        assert data["source"][key] == value


def test_solution_script_absent_is_null():
    assert make_task(solution_script=None).to_dict()["solution_script"] is None


def test_exception_text_contains_path_and_field():
    path = Path("some/task.toml")
    err = TaskFormatError("缺少必需文件", path=path, field="tests/test.sh")
    assert "缺少必需文件" in str(err)
    assert str(path) in str(err)
    assert "tests/test.sh" in str(err)


def test_exception_without_details_keeps_plain_text():
    assert str(TierError("档位不合法")) == "档位不合法"


def test_specific_errors_share_the_base_class():
    for cls in (TaskFormatError, TierError):
        assert issubclass(cls, TrackdayError)


def test_all_models_are_frozen():
    instances = [
        make_task(),
        make_profile(),
        Selection(count=3, seed=0, filters={"difficulty": ("easy",)}),
        Tier("quick", "d", LocalDataset(path=Path("d")), Selection(3, 0, {}), make_profile()),
        Tier("q", "d", RegistryDataset("humanevalfix", "1.0"), Selection(3, 0, {}), make_profile()),
        Problem(severity="error", message="x", path=Path("y")),
        LocalSource(path=Path("p"), dataset="ds"),
        GitSource("u", "c", "p", "ds"),
    ]
    for instance in instances:
        first_field = dataclasses.fields(type(instance))[0].name
        with pytest.raises(FrozenInstanceError):
            setattr(instance, first_field, None)
