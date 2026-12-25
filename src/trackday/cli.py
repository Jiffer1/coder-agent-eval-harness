"""trackday 的命令行入口。

这里只负责组装：每个模块在自己的 ``cli.py`` 里提供 ``register(subparsers)``，
把子命令挂到这里的解析器上。顶层入口不含任何业务逻辑。
"""

import argparse
import sys
from collections.abc import Sequence
from importlib import metadata

from trackday.commands import register as register_evaluation
from trackday.output import flush_output
from trackday.tasks.cli import register as register_tasks
from trackday.tasks.model import TrackdayError


def _version() -> str:
    """已安装包的版本号；包没装时（例如直接从源码目录运行）退回占位值。"""
    try:
        return metadata.version("trackday")
    except metadata.PackageNotFoundError:
        return "0.0.0"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trackday",
        description="把 coding agent 放到公开赛道上计时：用公开题集评测你的 agent。",
    )
    parser.add_argument("--version", action="version", version=f"trackday {_version()}")
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")
    register_tasks(subparsers)
    register_evaluation(subparsers)
    parser.set_defaults(func=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    # 输出到管道或文件时用的是系统编码（例如中文 Windows 的 GBK），而题目说明里
    # 可能有它表示不了的字符。用转义代替崩溃。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    try:
        parser = build_parser()
        args = parser.parse_args(argv)
        if args.func is None:
            # 只敲了 `trackday`：打印用法并按「用法错误」退出，而不是静默返回 0。
            parser.print_usage(sys.stderr)
            return 2
        try:
            return args.func(args)
        except (TrackdayError, OSError) as exc:
            print(f"错误: {exc}", file=sys.stderr)
            return 1
    finally:
        # --help 和 --version 是 argparse 自己写的标准输出。在这里统一刷出，
        # 免得留到解释器退出时才撞上已经关闭的管道（`trackday --help | head`）。
        flush_output()
