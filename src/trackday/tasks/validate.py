"""任务目录的结构校验与发现。

与 ``parse_task`` 的区别：题目不合法时这里不抛异常，而是把所有问题收集成列表返回，
用户一次就能看全。
"""

from pathlib import Path

from trackday.tasks.harbor_task import parse_task
from trackday.tasks.model import LocalProfile, Problem, TaskFormatError

_TASK_MARKER = "task.toml"
_SOLVE_SCRIPT = "solution/solve.sh"


def find_task_dirs(path: Path) -> list[Path]:
    """发现题目目录。

    路径本身是题目目录时只有它自己；否则取直接子目录里含 ``task.toml`` 的，按名字排序。
    不递归，免得把一个目录下混放的多个数据集搅在一起。
    """
    path = Path(path)
    if (path / _TASK_MARKER).is_file():
        return [path]
    if not path.is_dir():
        return []
    return sorted(
        (child for child in path.iterdir() if (child / _TASK_MARKER).is_file()),
        key=lambda child: child.name,
    )


def validate_task_dir(task_dir: Path, *, profile: LocalProfile | None = None) -> list[Problem]:
    """校验一个题目目录。返回全部问题；空列表表示没有问题。

    带上 ``profile`` 时，同时检查档位的本机运行信息是否适用。
    """
    task_dir = Path(task_dir)
    try:
        task = parse_task(task_dir, profile=profile)
    except TaskFormatError as exc:
        message = exc.args[0] if exc.args else str(exc)
        if exc.field:
            message = f"{message}：{exc.field}"
        return [Problem(severity="error", message=message, path=exc.path or task_dir)]

    problems = [
        Problem(severity="error", message=reason, path=task_dir) for reason in task.unsupported
    ]
    if task.solution_script is None:
        problems.append(
            Problem(
                severity="warning",
                message=f"缺少标准答案 {_SOLVE_SCRIPT}，空跑基线不受影响，但 oracle 基线跑不了",
                path=task_dir / _SOLVE_SCRIPT,
            )
        )
    if profile is not None and profile.runtime != "python":
        problems.append(
            Problem(
                severity="error",
                message=f"档位的 runtime 是 {profile.runtime!r}，目前只支持 python",
                path=task_dir,
            )
        )
    return problems
