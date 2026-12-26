import json
from pathlib import Path

import pytest

from trackday.agent.summary import summarize
from trackday.cli import main
from trackday.commands import report
from trackday.environment import ExecResult
from trackday.run import _schedule
from trackday.trial import save_json

TASK = Path(__file__).parent / "fixtures" / "local-task"


@pytest.mark.network
def test_run_real_humanevalfix_baselines(tmp_path, real_venv, monkeypatch):
    from trackday.run import run
    from trackday.tasks import load_tier
    from trackday.tasks.source import find_task

    monkeypatch.setenv("TRACKDAY_CACHE_DIR", str(real_venv.cache))
    tier = load_tier("quick")
    task = find_task(tier, "humanevalfix/python-107")
    folder = tmp_path / "verified"
    state = run(folder, tier, [task], ["oracle", "empty"], workers=2)
    assert state["completed"] == 2
    stats = report(folder)
    assert [stats[name]["pass_rate"] for name in ("oracle", "empty")] == [1, 0]
    assert all(not entry["failures"] for entry in stats.values())


@pytest.mark.parametrize(
    ("parser", "events", "expected"),
    [
        (
            "claude",
            [
                {"type": "assistant", "usage": {"input_tokens": 100}},
                {
                    "type": "result",
                    "subtype": "success",
                    "usage": {
                        "input_tokens": 5,
                        "output_tokens": 3,
                        "cache_creation_input_tokens": 4,
                        "cache_read_input_tokens": 1,
                    },
                },
            ],
            (13, None),
        ),
        (
            "codex",
            [
                {
                    "type": "turn.completed",
                    "usage": {"input_tokens": 5, "cached_input_tokens": 4, "output_tokens": 3},
                }
            ]
            * 2,
            (16, None),
        ),
        (
            "claude",
            [{"type": "result", "is_error": True, "errors": ["rate limit"]}],
            (None, "rate_limit"),
        ),
        ("codex", [{"type": "turn.failed", "error": {"message": "503"}}], (None, "api_error")),
        ("claude", [], (None, "agent_error")),
        ("text", [], (None, None)),
    ],
)
def test_adapter_summary(tmp_path, parser, events, expected):
    out, err = tmp_path / "out", tmp_path / "err"
    out.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
    err.touch()
    summary = summarize(parser, ExecResult(0, False, 1, "", ""), out, err)
    assert (summary.tokens, summary.failure) == expected


def test_cli_run_resume_and_compare(tmp_path, monkeypatch, bare_venv, capsys):
    monkeypatch.setenv("TRACKDAY_CACHE_DIR", str(bare_venv.cache))
    monkeypatch.chdir(tmp_path)
    tier = tmp_path / "tier.toml"
    tier.write_text(
        f"""name="demo"
[source]
local={json.dumps(TASK.resolve().as_posix())}
[select]
count=1
[local]
runtime="python"
python="3.12"
deps=[]
workspace_from="environment/workspace"
workspace_path="/workspace"
tests_path="/tests"
verifier_logs_path="/logs/verifier"
""",
        encoding="utf-8",
    )
    args = [
        "run",
        "--tier-file",
        str(tier),
        "--agent",
        "oracle",
        "--agent",
        "empty",
        "--out",
        "results",
        "--samples",
        "2",
        "--workers",
        "2",
    ]
    assert main(args) == 0
    index = tmp_path / "results/results.jsonl"
    rows = [json.loads(line) for line in index.read_text().splitlines()]
    assert [r["reward"] for r in rows] == [1, 1, 0, 0]
    assert all(r["failure"] is None for r in rows)
    assert main([*args, "--resume"]) == 0
    assert len(list(tmp_path.glob("results/trials/*/*/result.json"))) == 4
    capsys.readouterr()
    assert main(["report", "results", "--compare", "results"]) == 0
    assert json.loads(capsys.readouterr().out)["pass_rate_delta"] == {"oracle": 0, "empty": 0}
    assert (
        main(["tasks", "validate", str(TASK), "--tier-file", str(tier), "--baselines", "baselines"])
        == 0
    )


def test_scheduler_retries_and_resumes_budget(tmp_path, monkeypatch):
    calls = []

    def fake_trial(task, profile, agent, path, *, sample, seconds):
        path.mkdir(parents=True)
        calls.append(sample)
        row = dict(
            sample=sample,
            failure="rate_limit" if len(calls) == 1 else None,
            tokens=2,
            duration_sec=1,
        )
        save_json(path / "result.json", row)
        return row

    monkeypatch.setattr("trackday.run.trial", fake_trial)
    jobs = [(None, "custom", i) for i in range(3)]
    state = _schedule(tmp_path, jobs, None, 3, 4, None, 2, 0)
    assert calls == [0, 0]
    assert (state["status"], state["completed"]) == ("budget_exhausted", 1)
    state = _schedule(tmp_path, jobs, None, 3, 10, None, 2, 0)
    assert calls == [0, 0, 1, 2]
    assert (state["status"], state["known_tokens"]) == ("complete", 8)


def test_cli_structured_agent_budget_and_resume(tmp_path, monkeypatch, bare_venv):
    monkeypatch.setenv("TRACKDAY_CACHE_DIR", str(bare_venv.cache))
    monkeypatch.setenv("TRACKDAY_DEMO_SECRET", "private-test-value")
    script = tmp_path / "demo.py"
    script.write_text(
        "import json, os, sys\n"
        "assert sys.stdin.read().strip()\n"
        "assert os.environ['DEMO_KEY'] == 'private-test-value'\n"
        "print(json.dumps(dict(type='result', subtype='success', "
        "usage=dict(input_tokens=6, output_tokens=2))))\n",
        encoding="utf-8",
    )
    spec = tmp_path / "agent.toml"
    spec.write_text(
        f'name="demo"\nargv=["python",{json.dumps(script.as_posix())}]\n'
        'parser="claude"\ntimeout_sec=20\n[env_refs]\nDEMO_KEY="TRACKDAY_DEMO_SECRET"\n',
        encoding="utf-8",
    )
    root = tmp_path / "batch"
    args = [
        "run",
        "--tier-file",
        str(TASK.parents[2] / "examples/smoke.toml"),
        "--agent",
        str(spec),
        "--out",
        str(root),
        "--samples",
        "2",
    ]
    assert main([*args, "--tokens", "5"]) == 1
    assert main([*args, "--resume"]) == 1
    assert len(list(root.glob("trials/*/*/result.json"))) == 1
    assert main([*args, "--resume", "--tokens", "16"]) == 0
    status = json.loads((root / "status.json").read_text())
    assert status["known_tokens"] == 16
    assert report(root)["demo"]["pass_rate"] == 0
    for p in [root / "manifest.json", root / "results.jsonl", root / "status.json"]:
        assert "private-test-value" not in p.read_text()


def test_timeout_budget_and_resume(tmp_path, monkeypatch):
    calls = []

    def fake_trial(task, profile, agent, path, *, sample, seconds):
        path.mkdir(parents=True)
        calls.append(seconds)
        row = dict(
            tokens=0,
            duration_sec=min(seconds, 2),
            failure="budget_exhausted" if seconds < 2 else None,
        )
        save_json(path / "result.json", row)
        return row

    monkeypatch.setattr("trackday.run.trial", fake_trial)
    jobs = [(None, "empty", 1)]
    first = _schedule(tmp_path, jobs, None, 1, None, 1, 0, 0)
    assert first["status"] == "budget_exhausted"
    second = _schedule(tmp_path, jobs, None, 1, None, 4, 0, 0)
    assert calls == [1, 3]
    assert second["status"] == "complete"


def test_interrupted_attempt_preserves_budget_and_can_resume(tmp_path, monkeypatch):
    def interrupted(task, profile, agent, path, *, sample, seconds):
        path.mkdir(parents=True)
        raise KeyboardInterrupt

    jobs = [(None, "agent", 1)]
    monkeypatch.setattr("trackday.run.trial", interrupted)
    with pytest.raises(KeyboardInterrupt):
        _schedule(tmp_path, jobs, None, 2, 10, 20, 1, 0)
    stopped = _schedule(tmp_path, jobs, None, 2, 10, 20, 1, 0)
    assert stopped["status"] == "budget_exhausted"
    assert stopped["reserved_tokens_without_usage"] == 10
    assert stopped["reserved_seconds_without_usage"] == 20

    def finish(task, profile, agent, path, *, sample, seconds):
        assert seconds == 5
        path.mkdir(parents=True)
        row = dict(tokens=2, duration_sec=1, failure=None)
        save_json(path / "result.json", row)
        return row

    monkeypatch.setattr("trackday.run.trial", finish)
    state = _schedule(tmp_path, jobs, None, 2, 15, 25, 1, 0)
    assert state["completed"] == 1
    assert state["known_tokens"] == 2
    assert state["usage_incomplete"] is True


def test_report_excludes_verifier_errors_from_scored(tmp_path):
    rows = []
    rows.append(dict(agent="a", passed=True, failure=None, tokens=10, duration_sec=1))
    rows.append(
        dict(agent="a", passed=False, failure="verifier_error", tokens=None, duration_sec=2)
    )
    rows.append(dict(agent="a", passed=False, failure=None, tokens=0, duration_sec=3))
    (tmp_path / "results.jsonl").write_text(
        "\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8"
    )
    stats = report(tmp_path)["a"]
    assert stats["total"] == 3
    assert stats["scored"] == 2
    assert stats["pass_rate"] == 0.5
    assert stats["failures"]["verifier_error"] == 1


def test_report_does_not_count_infrastructure_pass(tmp_path):
    row = dict(agent="a", passed=True, failure="environment_error", tokens=None, duration_sec=1)
    (tmp_path / "results.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    stats = report(tmp_path)["a"]
    assert stats["total"] == 1
    assert stats["passed"] == stats["scored"] == 0
    assert stats["pass_rate"] is None


def test_invalid_reward_counts_as_failed_in_current_and_legacy_records(tmp_path):
    rows = [
        dict(agent="a", passed=False, tokens=0, duration_sec=1, failure="missing_reward"),
        dict(
            agent="a",
            passed=False,
            tokens=0,
            duration_sec=1,
            failure="verifier_error",
            verdict={"failure": "bad_reward"},
        ),
        dict(agent="a", passed=False, tokens=0, duration_sec=1, failure=None, reward=0),
    ]
    (tmp_path / "results.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
    stats = report(tmp_path)["a"]
    assert stats["scored"] == 3
    assert stats["failures"] == {"missing_reward": 1, "bad_reward": 1}
