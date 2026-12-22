"""不支持情况的标记、目录校验与题目目录的发现。"""

from dataclasses import replace
from pathlib import Path

import pytest

from trackday.tasks import Problem, find_task_dirs, parse_task, validate_task_dir

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "dataset-a"

# 题目目录名到它的 unsupported 原因里必须出现的关键词
UNSUPPORTED = {
    "multi-step": "多步任务",
    "separate-verifier": "独立的判定环境",
    "separate-verifier-env": "独立的判定环境",
    "verifier-env": "[verifier.env]",
    "windows-os": "Windows 容器",
    "bat-only": ".bat",
}


@pytest.mark.parametrize(("name", "keyword"), sorted(UNSUPPORTED.items()))
def test_unsupported_task_parses_with_exactly_one_reason(name, keyword):
    task = parse_task(FIXTURES / name)
    assert len(task.unsupported) == 1
    assert keyword in task.unsupported[0]


def test_the_reasons_are_distinct():
    reasons = {parse_task(FIXTURES / name).unsupported[0] for name in UNSUPPORTED}
    assert len(reasons) == 5


def test_valid_task_has_no_problems():
    assert validate_task_dir(FIXTURES / "add-one") == []


def test_missing_test_script_is_an_error():
    problems = validate_task_dir(FIXTURES / "missing-test")
    assert problems
    assert all(problem.severity == "error" for problem in problems)
    assert any("tests/test.sh" in problem.message for problem in problems)
    # 问题的路径指向具体出问题的文件，仍然在这道题的目录里
    assert all(problem.path.is_relative_to(FIXTURES / "missing-test") for problem in problems)


def test_missing_solution_is_a_warning():
    problems = validate_task_dir(FIXTURES / "schema-new")
    assert [problem.severity for problem in problems] == ["warning"]
    assert isinstance(problems[0], Problem)
    assert "solve.sh" in problems[0].message


@pytest.mark.parametrize("name", sorted(UNSUPPORTED))
def test_unsupported_task_with_profile_is_an_error(name, profile):
    problems = validate_task_dir(FIXTURES / name, profile=profile)
    errors = [problem for problem in problems if problem.severity == "error"]
    assert errors
    assert any(UNSUPPORTED[name] in problem.message for problem in errors)


def test_profile_with_another_runtime_is_an_error(profile):
    problems = validate_task_dir(FIXTURES / "add-one", profile=replace(profile, runtime="node"))
    assert [problem.severity for problem in problems] == ["error"]
    assert "node" in problems[0].message


def test_nonexistent_dir_is_an_error():
    problems = validate_task_dir(FIXTURES / "does-not-exist")
    assert [problem.severity for problem in problems] == ["error"]


def test_find_task_dirs_when_path_is_a_task():
    assert find_task_dirs(FIXTURES / "add-one") == [FIXTURES / "add-one"]


def test_find_task_dirs_lists_direct_children_sorted_by_name():
    found = find_task_dirs(FIXTURES)
    names = [path.name for path in found]
    assert names == sorted(names)
    assert "add-one" in names
    # 只看直接子目录，不递归；每个结果都含 task.toml
    assert all((path / "task.toml").is_file() for path in found)
    assert all(path.parent == FIXTURES for path in found)


@pytest.mark.parametrize("name", ["empty-dir", "add-one/tests", "does-not-exist"])
def test_find_task_dirs_returns_empty_when_no_tasks(name):
    assert find_task_dirs(FIXTURES / name) == []
