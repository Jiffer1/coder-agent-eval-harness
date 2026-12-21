"""题目的来源：本地目录，或 Harbor registry 加 git。

``resolve_tasks`` 把一个档位变成一组确定的题目，是其余模块拿题的唯一入口。
"""

import os
import sys
from pathlib import Path

from trackday.tasks.harbor_task import parse_task
from trackday.tasks.model import (
    LocalDataset,
    LocalSource,
    SourceError,
    Task,
    TaskFormatError,
    Tier,
)
from trackday.tasks.tier import passes_filter, select_names
from trackday.tasks.validate import find_task_dirs

CACHE_DIR_ENV = "TRACKDAY_CACHE_DIR"
_APP_DIR_NAME = "trackday"


def cache_root(cache_dir: Path | None = None) -> Path:
    """缓存根目录。只算路径，不创建目录。

    优先级：显式传入的参数，然后是环境变量 ``TRACKDAY_CACHE_DIR``，最后是系统默认位置。
    """
    if cache_dir is not None:
        return Path(cache_dir)
    from_env = os.environ.get(CACHE_DIR_ENV)
    if from_env:
        return Path(from_env)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / _APP_DIR_NAME


def resolve_tasks(tier: Tier, *, cache_dir: Path | None = None, select: bool = True) -> list[Task]:
    """把档位变成一组确定的题目，按 id 排序。

    ``select=False`` 时跳过筛选和抽样，返回来源里的全部题目。

    Raises:
        TierError: 档位要抽的题数多于可用的题数。
        SourceError: 找不到题目，或其中有不合法的题目。
    """
    source = tier.source
    if isinstance(source, LocalDataset):
        return _resolve_local(source, tier, select=select)
    # registry 来源要到接上 registry 与 git 下载之后才实现。
    raise SourceError("从 registry 取题还没有实现", field=source.dataset)


def find_task(tier: Tier, task_id: str, *, cache_dir: Path | None = None) -> Task:
    """按 id 取档位所在数据集里的一道题，不管它在不在档位的选题里。

    Raises:
        SourceError: id 的写法不对，或数据集里没有这道题。
    """
    dataset, slash, name = task_id.partition("/")
    if not slash or not name:
        raise SourceError("题目 id 要写成 数据集/题名", field=task_id)
    source = tier.source
    if isinstance(source, LocalDataset):
        return _find_local_task(source, tier, dataset=dataset, name=name)
    raise SourceError("从 registry 取题还没有实现", field=dataset)


def _local_dataset_name(source: LocalDataset) -> str:
    """传入的路径本身是题目时，没有数据集目录可命名，记为 local。"""
    return "local" if (source.path / "task.toml").is_file() else source.path.name


def _parse_local_task(task_dir: Path, tier: Tier, dataset: str) -> Task:
    origin = LocalSource(path=task_dir, dataset=dataset)
    try:
        return parse_task(task_dir, profile=tier.local, source=origin)
    except TaskFormatError as exc:
        raise SourceError(f"题目不合法：{exc}", path=task_dir) from exc


def _resolve_local(source: LocalDataset, tier: Tier, *, select: bool) -> list[Task]:
    task_dirs = find_task_dirs(source.path)
    if not task_dirs:
        raise SourceError("没有找到题目目录", path=source.path)

    dataset = _local_dataset_name(source)
    tasks = {task_dir.name: _parse_local_task(task_dir, tier, dataset) for task_dir in task_dirs}

    if not select:
        return sorted(tasks.values(), key=lambda task: task.id)
    candidates = [
        name for name, task in tasks.items() if passes_filter(task.metadata, tier.select.filters)
    ]
    names = select_names(candidates, tier.select)
    return sorted((tasks[name] for name in names), key=lambda task: task.id)


def _find_local_task(source: LocalDataset, tier: Tier, *, dataset: str, name: str) -> Task:
    own_dataset = _local_dataset_name(source)
    if dataset != own_dataset:
        raise SourceError(f"档位的数据集是 {own_dataset}，不是 {dataset}", field="id")
    task_dir = source.path if own_dataset == "local" else source.path / name
    if not (task_dir / "task.toml").is_file():
        raise SourceError("数据集里没有这道题", path=task_dir)
    return _parse_local_task(task_dir, tier, dataset)
