"""题目的来源：本地目录，或 Harbor registry 加 git。

``resolve_tasks`` 把一个档位变成一组确定的题目，是其余模块拿题的唯一入口。
"""

from collections.abc import Iterable
from pathlib import Path

from trackday.tasks.git_checkout import materialize
from trackday.tasks.harbor_task import parse_task, read_metadata
from trackday.tasks.model import (
    GitSource,
    LocalDataset,
    LocalProfile,
    LocalSource,
    RegistryDataset,
    SourceError,
    Task,
    TaskFormatError,
    TaskSource,
    Tier,
)
from trackday.tasks.registry import RegistryTask, find_dataset, load_registry
from trackday.tasks.tier import passes_filter, select_names
from trackday.tasks.validate import find_task_dirs


def resolve_tasks(tier: Tier, *, cache_dir: Path | None = None, select: bool = True) -> list[Task]:
    """把档位变成一组确定的题目，按 id 排序。

    ``select=False`` 时跳过筛选和抽样，返回来源里的全部题目。

    Raises:
        TierError: 档位要抽的题数多于可用的题数。
        SourceError: 找不到题目，取题目失败，或其中有不合法的题目。
    """
    source = tier.source
    if isinstance(source, LocalDataset):
        return _resolve_local(source, tier, select=select)
    return _resolve_registry(source, tier, cache_dir=cache_dir, select=select)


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
    return _find_registry_task(source, tier, dataset=dataset, name=name, cache_dir=cache_dir)


def _load_task(task_dir: Path, source: TaskSource, profile: LocalProfile) -> Task:
    try:
        return parse_task(task_dir, profile=profile, source=source)
    except TaskFormatError as exc:
        raise SourceError(f"题目不合法：{exc}", path=task_dir) from exc


# ---- 本地目录 ----


def _local_dataset_name(source: LocalDataset) -> str:
    """传入的路径本身是题目时，没有数据集目录可命名，记为 local。"""
    return "local" if (source.path / "task.toml").is_file() else source.path.name


def _resolve_local(source: LocalDataset, tier: Tier, *, select: bool) -> list[Task]:
    task_dirs = find_task_dirs(source.path)
    if not task_dirs:
        raise SourceError("没有找到题目目录", path=source.path)

    dataset = _local_dataset_name(source)
    tasks = {
        task_dir.name: _load_task(task_dir, LocalSource(path=task_dir, dataset=dataset), tier.local)
        for task_dir in task_dirs
    }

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
    return _load_task(task_dir, LocalSource(path=task_dir, dataset=dataset), tier.local)


# ---- Harbor registry 加 git ----


def _resolve_registry(
    source: RegistryDataset, tier: Tier, *, cache_dir: Path | None, select: bool
) -> list[Task]:
    entry = find_dataset(load_registry(cache_dir), source.dataset, source.version)
    tasks = list(entry.tasks)
    if select:
        names = _select_registry_names(tasks, tier, cache_dir=cache_dir)
        tasks = [task for task in tasks if task.name in names]
    return _load_git_tasks(tasks, tier, dataset=source.dataset, cache_dir=cache_dir)


def _find_registry_task(
    source: RegistryDataset,
    tier: Tier,
    *,
    dataset: str,
    name: str,
    cache_dir: Path | None,
) -> Task:
    if dataset != source.dataset:
        raise SourceError(f"档位的数据集是 {source.dataset}，不是 {dataset}", field="id")
    entry = find_dataset(load_registry(cache_dir), source.dataset, source.version)
    matches = [task for task in entry.tasks if task.name == name]
    if not matches:
        raise SourceError(f"数据集 {dataset} 里没有题目 {name}", field=name)
    return _load_git_tasks(matches, tier, dataset=dataset, cache_dir=cache_dir)[0]


def _select_registry_names(
    tasks: list[RegistryTask], tier: Tier, *, cache_dir: Path | None
) -> set[str]:
    """选题。没有筛选条件时，题名全部来自 registry，不需要先下载任何东西。"""
    if not tier.select.filters:
        return set(select_names((task.name for task in tasks), tier.select))

    # 有筛选条件要先读每道题的 metadata，所以先只取各题的 task.toml。
    metadata: dict[str, dict[str, object]] = {}
    for git_url, commit, group in _grouped_by_pin(tasks):
        root = materialize(
            git_url,
            commit,
            files=[f"{task.path}/task.toml" for task in group],
            cache_dir=cache_dir,
        )
        for task in group:
            task_dir = _within(root, task.path)
            try:
                metadata[task.name] = read_metadata(task_dir)
            except TaskFormatError as exc:
                raise SourceError(f"题目不合法：{exc}", path=task_dir) from exc
    candidates = [
        name for name, data in metadata.items() if passes_filter(data, tier.select.filters)
    ]
    return set(select_names(candidates, tier.select))


def _load_git_tasks(
    tasks: list[RegistryTask], tier: Tier, *, dataset: str, cache_dir: Path | None
) -> list[Task]:
    """把这些题目所在的目录取进缓存并解析。"""
    loaded: list[Task] = []
    for git_url, commit, group in _grouped_by_pin(tasks):
        root = materialize(git_url, commit, dirs=[task.path for task in group], cache_dir=cache_dir)
        for task in group:
            task_dir = _within(root, task.path)
            origin = GitSource(git_url=git_url, commit=commit, path=task.path, dataset=dataset)
            parsed = _load_task(task_dir, origin, tier.local)
            if parsed.name != task.name:
                raise SourceError(
                    f"registry 里的题名是 {task.name!r}，但它的目录名是 {parsed.name!r}",
                    path=task_dir,
                )
            loaded.append(parsed)
    return sorted(loaded, key=lambda task: task.id)


def _grouped_by_pin(tasks: Iterable[RegistryTask]) -> list[tuple[str, str, list[RegistryTask]]]:
    """按「仓库加提交」分组，每组对应缓存里的一个检出目录。顺序固定。"""
    groups: dict[tuple[str, str], list[RegistryTask]] = {}
    for task in tasks:
        groups.setdefault((task.git_url, task.commit), []).append(task)
    return [(git_url, commit, group) for (git_url, commit), group in sorted(groups.items())]


def _within(root: Path, relative: str) -> Path:
    """把仓库内的相对路径拼到缓存目录下，并确认没有跑到目录之外。

    registry 是第三方数据，路径不能想当然。
    """
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()):
        raise SourceError(f"registry 里的路径 {relative!r} 跑到了仓库之外", path=root)
    return path
