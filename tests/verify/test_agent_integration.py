from pathlib import Path

import pytest

from trackday.agent import CommandAgent, run_agent
from trackday.environment import EnvPath
from trackday.errors import TrackdayError
from trackday.tasks import parse_task
from trackday.verify import verify

TASK = Path(__file__).resolve().parents[1] / "fixtures" / "local-task"


@pytest.mark.parametrize(
    "spec",
    ['name = "oracle"\nargv = ["sh"]', 'name = "x"\nargv = []', 'name = "x"\nargv = "sh"'],
)
def test_invalid_command_spec_reports_path(tmp_path, spec):
    path = tmp_path / "agent.toml"
    path.write_text(spec, encoding="utf-8")
    with pytest.raises(TrackdayError) as caught:
        CommandAgent.load(path)
    assert caught.value.path == path


@pytest.mark.parametrize(("agent", "expected"), [("empty", 0), ("oracle", 1)])
def test_baseline_agent_score(local_env, tmp_path, agent, expected):
    env, profile = local_env.env, local_env.profile
    task = parse_task(TASK, profile=profile)
    workspace = EnvPath(profile.workspace_path)
    env.upload_dir(task.path / profile.workspace_from, workspace)
    result = run_agent(
        agent,
        env,
        workspace=workspace,
        instruction=task.instruction,
        solution=task.solution_script,
        timeout=10,
    )
    assert result.returncode == 0
    assert not (local_env.trial / "tests").exists()
    verdict = verify(env, task, profile, verifier_dir=tmp_path / "verifier")
    assert verdict.reward == expected


def test_command_agent_receives_localized_stdin(local_env, tmp_path):
    spec = tmp_path / "echo.toml"
    spec.write_text(
        """name = "echo"
argv = ["python", "-c", "import sys; print(sys.stdin.read())"]
""",
        encoding="utf-8",
    )
    env = local_env.env
    result = run_agent(
        CommandAgent.load(spec),
        env,
        workspace=EnvPath("/workspace"),
        instruction="读取 /workspace 下的文件",
        timeout=10,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == env.localize("读取 /workspace 下的文件")
