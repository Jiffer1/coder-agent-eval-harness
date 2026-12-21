"""执行环境的契约。这里只有类型，测的是形状和导入路径。"""

import dataclasses

import pytest

from trackday.environment import (
    Environment,
    EnvironmentError,
    EnvironmentInfo,
    EnvPath,
    ExecResult,
)
from trackday.errors import TrackdayError


def test_base_error_lives_at_the_top_level_and_old_imports_still_work():
    from trackday.tasks import TrackdayError as exported_by_tasks
    from trackday.tasks import model

    assert model.TrackdayError is TrackdayError
    assert exported_by_tasks is TrackdayError


def test_environment_error_reports_path_and_field(tmp_path):
    path = tmp_path / "trial dir"
    error = EnvironmentError("试验目录含空格", path=path, field="trial_dir")
    assert isinstance(error, TrackdayError)
    text = str(error)
    assert text.startswith("试验目录含空格（")
    assert str(path) in text
    assert "trial_dir" in text


@pytest.mark.parametrize(
    "value",
    [
        ExecResult(0, False, 0.5, "", ""),
        EnvironmentInfo("local", "bash", "3.13.7", "python", "venv", {}),
    ],
    ids=["exec_result", "environment_info"],
)
def test_result_objects_are_frozen(value):
    first_field = dataclasses.fields(value)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(value, first_field, "x")


def test_exec_result_has_the_fields_the_callers_read():
    assert [field.name for field in dataclasses.fields(ExecResult)] == [
        "returncode",
        "timed_out",
        "duration_sec",
        "stdout",
        "stderr",
    ]
    assert [field.name for field in dataclasses.fields(EnvironmentInfo)] == [
        "mode",
        "shell",
        "python",
        "python_path",
        "venv_path",
        "packages",
    ]


def test_env_path_is_just_a_string_with_a_name():
    assert EnvPath("/workspace") == "/workspace"


class _Full:
    """把契约的操作都实现全。方法体不重要，只看形状。"""

    info = EnvironmentInfo("local", "bash", "3.13.7", "python", "venv", {})

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def exec(
        self, argv, *, cwd, timeout, env=None, stdin=None, stdout=None, stderr=None
    ) -> ExecResult:
        return ExecResult(0, False, 0.0, "", "")

    def run_script(self, script, *, timeout, env=None, stdout=None, stderr=None) -> ExecResult:
        return ExecResult(0, False, 0.0, "", "")

    def upload_dir(self, host_dir, env_path) -> None: ...

    def download_dir(self, env_path, host_dir) -> None: ...

    def localize(self, text) -> str:
        return text


def test_a_class_with_every_operation_satisfies_the_contract():
    assert isinstance(_Full(), Environment)


def test_missing_localize_is_not_an_environment():
    members = {name: value for name, value in vars(_Full).items() if name != "localize"}
    missing = type("Missing", (), members)
    assert not isinstance(missing(), Environment)
