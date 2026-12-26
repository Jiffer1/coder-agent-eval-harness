"""一次独立尝试的生命周期及其可恢复的结构化记录。"""

import json
import time
from dataclasses import asdict
from pathlib import Path

from trackday.agent import CommandAgent, run_agent
from trackday.agent.summary import summarize
from trackday.environment import EnvironmentError, EnvPath, open_local
from trackday.errors import TrackdayError
from trackday.tasks import LocalProfile, Task
from trackday.verify import VerifierError, verify


def save_json(path: Path, value: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    temp.replace(path)


def trial(
    task: Task,
    profile: LocalProfile,
    agent: CommandAgent | str,
    directory: Path,
    *,
    sample: int = 1,
    seconds: float | None = None,
) -> dict:
    directory = directory.resolve()
    if directory.is_relative_to(task.path.resolve()):
        raise TrackdayError("试验目录不能放在题目内", path=directory)
    directory.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    env = None
    record = dict(
        task=task.id,
        agent=agent.name if isinstance(agent, CommandAgent) else agent,
        sample=sample,
        passed=False,
        reward=None,
        tokens=None,
        failure=None,
    )

    def timeout(default):
        if seconds is None:
            return default
        remaining = seconds - (time.monotonic() - start)
        if remaining <= 0:
            raise TimeoutError
        return min(remaining, default)

    try:
        if task.unsupported:
            raise TrackdayError("；".join(task.unsupported))
        env = open_local(directory / "env", profile)
        env.start()
        record["environment"] = asdict(env.info)
        workspace = EnvPath(profile.workspace_path)
        env.upload_dir(task.path / profile.workspace_from, workspace)
        out, err = directory / "stdout.log", directory / "stderr.log"
        result = run_agent(
            agent,
            env,
            workspace=workspace,
            instruction=task.instruction,
            solution=task.solution_script,
            timeout=timeout(task.agent_timeout_sec or 600),
            stdout=out,
            stderr=err,
        )
        summary = summarize(
            agent.parser if isinstance(agent, CommandAgent) else "baseline", result, out, err
        )
        record.update(
            tokens=summary.tokens,
            failure=summary.failure,
            returncode=result.returncode,
            agent_sec=result.duration_sec,
        )
        if not summary.failure:
            verdict = verify(
                env,
                task,
                profile,
                verifier_dir=directory / "verifier",
                timeout_sec=timeout(task.verifier_timeout_sec or 600),
            )
            record.update(
                verdict=asdict(verdict),
                passed=verdict.passed,
                reward=verdict.reward,
                failure=verdict.failure.value if verdict.failure else None,
            )
        if seconds is not None and time.monotonic() - start >= seconds:
            record.update(failure="budget_exhausted", passed=False)
    except TimeoutError:
        record["failure"] = "budget_exhausted"
    except (TrackdayError, OSError) as exc:
        category = "configuration_error"
        if isinstance(exc, (EnvironmentError, OSError)):
            category = "environment_error"
        elif isinstance(exc, VerifierError):
            category = "verifier_error"
        record.update(failure=category, reason=str(exc))
    finally:
        if env is not None:
            try:
                env.stop()
            except (EnvironmentError, OSError) as exc:
                record.update(failure="environment_error", reason=str(exc), passed=False)
    record["duration_sec"] = time.monotonic() - start
    save_json(directory / "result.json", record)
    return record
