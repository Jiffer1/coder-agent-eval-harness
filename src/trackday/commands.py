"""评测、诊断和报告命令。"""

import json
import shutil
from collections import Counter
from pathlib import Path

from trackday.agent import CommandAgent
from trackday.environment import find_python, find_shell
from trackday.errors import TrackdayError
from trackday.output import write_output
from trackday.run import run
from trackday.tasks import load_tier, resolve_tasks


def _emit(value):
    write_output(json.dumps(value, indent=2) + "\n")


def agent_for(value):
    if value in {"oracle", "empty"}:
        return value
    if value == "claude":
        return CommandAgent(
            "claude",
            (
                "claude",
                "-p",
                "--verbose",
                "--output-format",
                "stream-json",
                "--allowedTools",
                "Read,Edit,Write",
            ),
            "claude",
        )
    return CommandAgent.load(Path(value))


def _agents(args):
    entries = []
    for value in args.spec or ["oracle", "empty", "claude"]:
        agent = agent_for(value)
        if isinstance(agent, CommandAgent):
            entries.append(dict(name=agent.name, parser=agent.parser, executable=agent.argv[0]))
        else:
            entries.append(dict(name=agent, parser="baseline"))
    _emit(entries)
    return 0


def _doctor(args):
    git = shutil.which("git")
    _emit(dict(git=git, bash=str(find_shell()), python=str(find_python("3.12"))))
    return 0 if git else 1


def _run(args):
    tier = load_tier(args.tier_file or args.tier or "quick")
    state = run(
        args.out,
        tier,
        resolve_tasks(tier),
        [agent_for(a) for a in args.agent],
        samples=args.samples,
        workers=args.workers,
        seconds=args.seconds,
        tokens=args.tokens,
        resume=args.resume,
    )
    _emit(state)
    return 0 if state["status"] == "complete" else 1


def report(directory):
    agents = {}
    try:
        with (directory / "results.jsonl").open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                failure = row["failure"]
                if failure == "verifier_error" and row.get("verdict"):
                    failure = row["verdict"].get("failure") or failure
                stats = agents.setdefault(
                    row["agent"],
                    dict(
                        total=0,
                        passed=0,
                        known_tokens=0,
                        missing_usage=0,
                        duration_sec=0,
                        failures=Counter(),
                        scored=0,
                    ),
                )
                stats["total"] += 1
                scored = bool(
                    failure
                    not in {
                        "api_error",
                        "rate_limit",
                        "environment_error",
                        "configuration_error",
                        "verifier_error",
                        "budget_exhausted",
                    }
                )
                stats["scored"] += int(scored)
                stats["passed"] += int(scored and row["passed"])
                stats["known_tokens"] += row["tokens"] or 0
                stats["missing_usage"] += int(row["tokens"] is None)
                stats["duration_sec"] += row["duration_sec"]
                if failure:
                    stats["failures"][failure] += 1
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TrackdayError("无法读取成绩", path=directory) from exc
    for stats in agents.values():
        stats["pass_rate"] = stats["passed"] / stats["scored"] if stats["scored"] else None
    return agents


def _report(args):
    current = report(args.directory)
    if args.compare:
        old = report(args.compare)
        _emit(
            dict(
                current=current,
                previous=old,
                pass_rate_delta={
                    name: current[name]["pass_rate"] - old[name]["pass_rate"]
                    for name in sorted(current.keys() & old.keys())
                    if current[name]["pass_rate"] is not None and old[name]["pass_rate"] is not None
                },
            )
        )
    else:
        _emit(current)
    return 0


def register(sub):
    sub.add_parser("doctor", help="检查本机运行依赖").set_defaults(func=_doctor)
    agents = sub.add_parser("agents", help="列出内置 agent 或检查 TOML 规格")
    agents.add_argument("spec", nargs="*")
    agents.set_defaults(func=_agents)
    cmd = sub.add_parser("run", help="运行或继续一批评测")
    group = cmd.add_mutually_exclusive_group()
    group.add_argument("--tier")
    group.add_argument("--tier-file", type=Path)
    cmd.add_argument("--agent", action="append", required=True)
    cmd.add_argument("--out", type=Path, required=True)
    cmd.add_argument("--samples", type=int, default=1)
    cmd.add_argument("--workers", type=int, default=1)
    cmd.add_argument("--tokens", type=int)
    cmd.add_argument("--seconds", type=float)
    cmd.add_argument("--resume", action="store_true")
    cmd.set_defaults(func=_run)
    cmd = sub.add_parser("report", help="汇总成绩或对比两次运行")
    cmd.add_argument("directory", type=Path)
    cmd.add_argument("--compare", type=Path)
    cmd.set_defaults(func=_report)
