"""`trackday tasks` 下的子命令。

库代码不打印任何东西，输出只发生在这里。处理函数返回退出码而不是直接 ``sys.exit``，
这样测试可以在进程内调用。
"""

import argparse
import json
from collections.abc import Iterable
from pathlib import Path

from trackday.output import write_output
from trackday.tasks import Tier, TierError, load_tier, resolve_tasks, validate_task_dir
from trackday.tasks.source import find_task
from trackday.tasks.tier import BUILTIN_TIERS


def register(subparsers: argparse._SubParsersAction) -> None:
    """把 ``tasks`` 及其子命令挂到顶层解析器上。"""
    parser = subparsers.add_parser("tasks", help="列出、查看、校验题目")
    nested = parser.add_subparsers(dest="subcommand", metavar="<subcommand>", required=True)

    nested.add_parser("tiers", help="列出内置档位").set_defaults(func=_tiers)

    list_parser = nested.add_parser("list", help="列出档位里的题目")
    _add_tier_arguments(list_parser, required=True)
    list_parser.add_argument(
        "--all", action="store_true", help="列出来源里的全部题目，不筛选也不抽样"
    )
    list_parser.add_argument("--json", action="store_true", help="输出 JSON")
    list_parser.set_defaults(func=_list)

    show_parser = nested.add_parser("show", help="打印一道题的详情")
    _add_tier_arguments(show_parser, required=True)
    show_parser.add_argument("task_id", metavar="id", help="题目 id，形如 数据集/题名")
    show_parser.set_defaults(func=_show)

    validate_parser = nested.add_parser("validate", help="校验题目目录")
    _add_tier_arguments(validate_parser, required=False)
    validate_parser.add_argument("path", type=Path, help="题目目录")
    validate_parser.add_argument(
        "--baselines",
        type=Path,
        metavar="DIR",
        help="执行标准答案和空跑，保存记录到新目录；需指定档位",
    )
    validate_parser.set_defaults(func=_validate)


def _add_tier_arguments(parser: argparse.ArgumentParser, *, required: bool) -> None:
    group = parser.add_mutually_exclusive_group(required=required)
    group.add_argument("--tier", help="内置档位的名字")
    group.add_argument("--tier-file", type=Path, help="档位文件的路径")


def _tier_from(args: argparse.Namespace) -> Tier | None:
    if args.tier_file is not None:
        return load_tier(args.tier_file)
    if args.tier is not None:
        return load_tier(args.tier)
    return None


def _required_tier(args: argparse.Namespace) -> Tier:
    """参数组必填时 argparse 已经保证有值，这里的检查只是兜底。"""
    tier = _tier_from(args)
    if tier is None:
        raise TierError("请用 --tier 或 --tier-file 指定档位")
    return tier


def _text(lines: Iterable[str]) -> str:
    return "".join(f"{line}\n" for line in lines)


def _seconds(value: float | None) -> str:
    return "未设置" if value is None else f"{value:g} 秒"


def _tiers(args: argparse.Namespace) -> int:
    write_output(_text(f"{name}  {load_tier(name).description}" for name in BUILTIN_TIERS))
    return 0


def _list(args: argparse.Namespace) -> int:
    tier = _required_tier(args)
    tasks = resolve_tasks(tier, select=not args.all)
    if args.json:
        # 纯 ASCII 的 JSON，在中文 Windows 的 GBK 控制台或管道里都不会出编码问题
        write_output(json.dumps([task.to_dict() for task in tasks], indent=2) + "\n")
        return 0
    lines = []
    for task in tasks:
        line = task.id
        if task.unsupported:
            line += "  [本机不支持] " + "；".join(task.unsupported)
        lines.append(line)
    write_output(_text(lines))
    return 0


def _show(args: argparse.Namespace) -> int:
    tier = _required_tier(args)
    task = find_task(tier, args.task_id)
    profile = tier.local
    deps = "、".join(profile.deps) if profile.deps else "无"
    solution = task.solution_script if task.solution_script is not None else "无"
    lines = [
        f"id: {task.id}",
        f"路径: {task.path}",
        f"agent 超时: {_seconds(task.agent_timeout_sec)}",
        f"判定超时: {_seconds(task.verifier_timeout_sec)}",
        f"测试目录: {task.tests_dir}",
        f"标准答案: {solution}",
        f"本机运行信息: {profile.runtime} {profile.python}，依赖 {deps}",
        f"  初始工作目录: {profile.workspace_from}（环境内 {profile.workspace_path}）",
        f"  环境内路径: 测试 {profile.tests_path}，判定日志 {profile.verifier_logs_path}",
    ]
    if task.unsupported:
        lines.append("本机不支持: " + "；".join(task.unsupported))
    lines += ["", "---- 题目说明 ----"]
    instruction = task.instruction if task.instruction.endswith("\n") else f"{task.instruction}\n"
    write_output(_text(lines) + instruction)
    return 0


def _validate(args: argparse.Namespace) -> int:
    tier = _tier_from(args)
    problems = validate_task_dir(args.path, profile=tier.local if tier is not None else None)
    if args.baselines and not any(p.severity == "error" for p in problems):
        from trackday.tasks import parse_task
        from trackday.trial import trial

        if tier is None:
            raise TierError("执行基准需要指定档位")
        task = parse_task(args.path, profile=tier.local)
        if args.baselines.resolve().is_relative_to(task.path.resolve()):
            raise TierError("基准运行目录不能放在题目内")
        args.baselines.mkdir(parents=True, exist_ok=False)
        rows = [
            trial(task, tier.local, name, args.baselines / name) for name in ("oracle", "empty")
        ]
        write_output(json.dumps(rows, indent=2) + "\n")
        return int(
            any(row["failure"] for row in rows) or not rows[0]["passed"] or rows[1]["passed"]
        )
    if not problems:
        write_output(f"{args.path}: ok\n")
        return 0
    write_output(_text(f"{p.severity} {p.path}: {p.message}" for p in problems))
    return 1 if any(problem.severity == "error" for problem in problems) else 0
