"""`trackday tasks` 子命令的行为。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from trackday.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
DATASET_B = FIXTURES / "dataset-b"

TIER_TEMPLATE = """
name = "b"
description = "指向 dataset-b 的测试档位"

[source]
local = "{dataset}"

[select]
count = 2
seed = 0

[local]
runtime = "python"
python = "3.12"
deps = ["pytest"]
workspace_from = "environment/workspace"
workspace_path = "/workspace"
tests_path = "/tests"
verifier_logs_path = "/logs/verifier"
"""


def write_tier(tmp_path: Path, dataset: Path) -> Path:
    path = tmp_path / "tier.toml"
    path.write_text(TIER_TEMPLATE.format(dataset=dataset.as_posix()), encoding="utf-8")
    return path


@pytest.fixture
def tier_file(tmp_path: Path) -> Path:
    return write_tier(tmp_path, DATASET_B)


def lines(capsys) -> list[str]:
    return [line for line in capsys.readouterr().out.splitlines() if line.strip()]


def test_tiers_lists_builtin_tiers(capsys):
    assert main(["tasks", "tiers"]) == 0
    assert any(line.startswith("quick") for line in lines(capsys))


def test_list_prints_one_line_per_selected_task(tier_file, capsys):
    assert main(["tasks", "list", "--tier-file", str(tier_file)]) == 0
    assert lines(capsys) == ["dataset-b/epsilon", "dataset-b/gamma"]


def test_list_all_ignores_the_selection(tier_file, capsys):
    code = main(["tasks", "list", "--tier-file", str(tier_file), "--all"])
    assert code == 0
    assert lines(capsys) == [
        f"dataset-b/{name}" for name in ["alpha", "beta", "delta", "epsilon", "gamma"]
    ]


def test_list_json_is_parseable_and_has_required_keys(tier_file, capsys):
    capsys.readouterr()
    assert main(["tasks", "list", "--tier-file", str(tier_file), "--json"]) == 0
    # 纯 ASCII 的 JSON，任何编码下都能读
    raw = capsys.readouterr().out
    assert raw.isascii()
    data = json.loads(raw)
    assert [item["id"] for item in data] == ["dataset-b/epsilon", "dataset-b/gamma"]
    for item in data:
        for key in ("id", "path", "agent_timeout_sec", "verifier_timeout_sec", "unsupported"):
            assert key in item


def test_list_marks_tasks_that_cannot_run_locally(tmp_path, capsys):
    tier = write_tier(tmp_path, FIXTURES / "dataset-c")
    assert main(["tasks", "list", "--tier-file", str(tier), "--all"]) == 0
    assert lines(capsys) == [
        "dataset-c/plain",
        "dataset-c/with-steps  [本机不支持] 多步任务（[[steps]]）本机模式不支持",
    ]


def test_show_prints_instruction_timeouts_and_profile(tier_file, capsys):
    code = main(["tasks", "show", "dataset-b/alpha", "--tier-file", str(tier_file)])
    out = capsys.readouterr().out
    assert code == 0
    assert "这是合成题目 alpha" in out
    assert "60 秒" in out
    assert "python 3.12" in out


def test_show_accepts_a_task_outside_the_selection(tier_file, capsys):
    # alpha 不在选中的两道题里，但 show 按数据集取题
    assert main(["tasks", "show", "dataset-b/alpha", "--tier-file", str(tier_file)]) == 0


def test_show_unknown_task_is_an_error(tier_file, capsys):
    assert main(["tasks", "show", "dataset-b/nope", "--tier-file", str(tier_file)]) == 1
    assert capsys.readouterr().err.startswith("错误:")


def test_validate_ok(capsys):
    assert main(["tasks", "validate", str(DATASET_B / "alpha")]) == 0
    assert "ok" in capsys.readouterr().out


def test_validate_missing_test_script_exits_1_and_names_the_file(capsys):
    path = FIXTURES / "dataset-a" / "missing-test"
    assert main(["tasks", "validate", str(path)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("error ")
    assert "tests/test.sh" in out


def test_validate_with_tier_rejects_unsupported_tasks(tier_file, capsys):
    path = FIXTURES / "dataset-a" / "multi-step"
    assert main(["tasks", "validate", str(path), "--tier-file", str(tier_file)]) == 1
    assert "多步任务" in capsys.readouterr().out


def test_unknown_tier_name_is_an_error(capsys):
    assert main(["tasks", "list", "--tier", "no-such-tier"]) == 1
    assert capsys.readouterr().err.startswith("错误:")


def test_invalid_task_in_a_tier_is_an_error(tmp_path, capsys):
    tier = write_tier(tmp_path, FIXTURES / "dataset-a")
    assert main(["tasks", "list", "--tier-file", str(tier)]) == 1
    assert capsys.readouterr().err.startswith("错误:")


def test_tier_and_tier_file_together_is_a_usage_error(tier_file):
    with pytest.raises(SystemExit) as excinfo:
        main(["tasks", "list", "--tier", "quick", "--tier-file", str(tier_file)])
    assert excinfo.value.code == 2


def test_tasks_without_subcommand_is_a_usage_error():
    with pytest.raises(SystemExit) as excinfo:
        main(["tasks"])
    assert excinfo.value.code == 2


def test_entry_point_runs_in_a_subprocess():
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "trackday", "tasks", "tiers"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert result.returncode == 0
    assert "quick" in result.stdout


def test_closing_the_pipe_early_does_not_crash(tier_file):
    """`trackday tasks list --json | head` 这类用法：下游提前关掉管道，trackday 不该崩。"""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "trackday",
            "tasks",
            "list",
            "--tier-file",
            str(tier_file),
            "--json",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    # 子进程还没来得及写就关掉读端，它第一次 print 时管道已经断了
    process.stdout.close()
    process.stdout = None
    _, stderr = process.communicate(timeout=60)
    assert process.returncode == 0, stderr.decode("utf-8", "replace")
    assert b"Traceback" not in stderr
