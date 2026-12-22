"""Harbor 任务目录的解析。"""

import re
import shutil
from pathlib import Path

import pytest

from trackday.tasks import LocalProfile, LocalSource, TaskFormatError, parse_task

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "dataset-a"


def make_profile() -> LocalProfile:
    return LocalProfile(
        runtime="python",
        python="3.12",
        deps=(),
        workspace_from="environment/workspace",
        workspace_path="/workspace",
        tests_path="/tests",
        verifier_logs_path="/logs/verifier",
    )


def test_valid_task_with_legacy_fields():
    task = parse_task(FIXTURES / "add-one")
    assert task.id == "local/add-one"
    assert task.name == "add-one"
    assert task.dataset == "local"
    expected = (FIXTURES / "add-one" / "instruction.md").read_text(encoding="utf-8")
    assert task.instruction == expected
    assert task.agent_timeout_sec == 600.0
    assert task.verifier_timeout_sec == 600.0
    # Harbor 的换算：1G 记 1024M，所以 5G 是 5120
    assert task.memory_mb == 2048
    assert task.storage_mb == 5120
    assert task.cpus == 1
    assert task.solution_script is not None
    assert task.solution_script.as_posix().endswith("solution/solve.sh")
    assert task.tests_dir == FIXTURES / "add-one" / "tests"
    # 顶层的未知字段和未知的表被忽略，不影响解析
    assert task.unsupported == ()
    # metadata 是自由字典，里面的键原样保留，当作数据
    assert task.metadata == {
        "difficulty": "easy",
        "category": "debugging",
        "tags": ["fixture", "synthetic"],
        "custom_key": "metadata 里的键原样保留，当作数据",
    }


def test_schema_version_spelling_is_accepted_and_missing_solution_is_none():
    task = parse_task(FIXTURES / "schema-new")
    assert task.solution_script is None
    assert task.agent_timeout_sec == 120.0
    # verifier 没写超时，取 Harbor 的默认值
    assert task.verifier_timeout_sec == 600.0


def test_source_decides_dataset_and_id():
    source = LocalSource(path=FIXTURES / "schema-new", dataset="ds-a")
    task = parse_task(FIXTURES / "schema-new", source=source)
    assert task.id == "ds-a/schema-new"
    assert task.source is source


def test_timeouts_absent_and_sizes_in_mb():
    task = parse_task(Path(__file__).resolve().parents[1] / "fixtures" / "single" / "no-timeouts")
    assert task.agent_timeout_sec is None
    assert task.memory_mb == 512
    assert task.storage_mb == 256
    assert task.cpus is None


@pytest.mark.parametrize("name", ["missing-test", "empty-instruction", "not-a-task"])
def test_missing_required_content_is_an_error(name):
    with pytest.raises(TaskFormatError) as excinfo:
        parse_task(FIXTURES / name)
    assert str(FIXTURES / name) in str(excinfo.value)


def test_broken_toml_reports_file_and_line():
    with pytest.raises(TaskFormatError) as excinfo:
        parse_task(FIXTURES / "bad-toml")
    text = str(excinfo.value)
    assert "task.toml" in text
    assert re.search(r"line \d+", text)


def test_missing_profile_workspace_is_unsupported():
    task = parse_task(FIXTURES / "noworkspace", profile=make_profile())
    assert len(task.unsupported) == 1
    assert "environment/workspace" in task.unsupported[0]
    # 不带档位时这道题本身是合法的
    assert parse_task(FIXTURES / "noworkspace").unsupported == ()


def test_verifier_env_is_unsupported():
    task = parse_task(FIXTURES / "verifier-env")
    assert len(task.unsupported) == 1
    assert "[verifier.env]" in task.unsupported[0]


def test_an_empty_verifier_env_is_fine(tmp_path):
    task_dir = tmp_path / "task"
    shutil.copytree(FIXTURES / "add-one", task_dir)
    (task_dir / "task.toml").write_text(
        'version = "1.0"\n\n[verifier.env]\n', encoding="utf-8", newline="\n"
    )
    assert parse_task(task_dir, profile=make_profile()).unsupported == ()


def test_workspace_symlink_escaping_the_task_is_rejected(tmp_path):
    task_dir = tmp_path / "task"
    shutil.copytree(FIXTURES / "schema-new", task_dir)
    (task_dir / "instruction.md").unlink()
    outside = tmp_path / "outside.md"
    outside.write_text("x", encoding="utf-8")
    try:
        (task_dir / "instruction.md").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("本机没有创建符号链接的权限")
    with pytest.raises(TaskFormatError):
        parse_task(task_dir)
