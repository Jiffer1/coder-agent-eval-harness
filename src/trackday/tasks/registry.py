"""Harbor registry：公开题集的索引。

``registry.json`` 为每个数据集的每道题记录了 git 地址、commit 和路径。这里把它按固定的
提交下载一次并缓存，之后按「名字@版本」查找。不调用 GitHub API。
"""

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from trackday.tasks.cache import cache_root
from trackday.tasks.model import SourceError

# 固定到一个提交，保证同一版本的 trackday 看到同一份 registry。
REGISTRY_COMMIT = "36742e1723f8266add9a302756ebaa9bfff97a02"
REGISTRY_URL_ENV = "TRACKDAY_REGISTRY_URL"
_DEFAULT_URL = (
    f"https://raw.githubusercontent.com/harbor-framework/harbor/{REGISTRY_COMMIT}/registry.json"
)

_DOWNLOAD_TIMEOUT_SEC = 60
_ATTEMPTS = 3
_BACKOFF_SEC = (1.0, 2.0, 4.0)
_SHA1 = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class RegistryTask:
    """registry 里的一道题：它在哪个仓库的哪个提交的哪个路径。"""

    name: str
    git_url: str
    commit: str
    path: str


@dataclass(frozen=True)
class DatasetEntry:
    """registry 里的一个数据集（名字加版本）。"""

    name: str
    version: str
    tasks: tuple[RegistryTask, ...]


def registry_url() -> str:
    return os.environ.get(REGISTRY_URL_ENV) or _DEFAULT_URL


def registry_cache_path(cache_dir: Path | None = None) -> Path:
    """registry 在缓存里的位置。

    默认地址按提交号命名，一眼能看出是哪个版本；自定义地址按地址的哈希命名。
    """
    url = registry_url()
    if url == _DEFAULT_URL:
        name = REGISTRY_COMMIT
    else:
        name = hashlib.sha256(url.encode()).hexdigest()[:16]
    return cache_root(cache_dir) / "registry" / f"{name}.json"


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=_DOWNLOAD_TIMEOUT_SEC) as response:
        return response.read()


def _parse(data: bytes, *, origin: Path | None) -> list[dict[str, object]]:
    try:
        registry = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceError(f"registry 不是合法的 JSON：{exc}", path=origin) from None
    if not isinstance(registry, list) or not all(isinstance(item, dict) for item in registry):
        raise SourceError("registry 的内容必须是一个 JSON 列表", path=origin)
    return registry


def load_registry(
    cache_dir: Path | None = None,
    *,
    downloader: Callable[[str], bytes] = _download,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict[str, object]]:
    """读取 Harbor registry，没有缓存时下载。

    ``downloader`` 和 ``sleep`` 存在只是为了让测试能替换掉网络和等待。

    Raises:
        SourceError: 下载失败，或内容不是预期的结构。
    """
    url = registry_url()
    path = registry_cache_path(cache_dir)
    if path.is_file():
        try:
            return _parse(path.read_bytes(), origin=path)
        except SourceError:
            # 缓存坏了就重新下载，不让一次中断留下的问题一直存在。
            pass

    error: Exception | None = None
    for attempt in range(_ATTEMPTS):
        try:
            data = downloader(url)
        except OSError as exc:  # URLError 和超时都是 OSError 的子类
            error = exc
        else:
            registry = _parse(data, origin=None)
            path.parent.mkdir(parents=True, exist_ok=True)
            # 先写临时文件再替换，中断不会留下半个缓存。
            partial = path.with_name(path.name + ".partial")
            partial.write_bytes(data)
            partial.replace(path)
            return registry
        if attempt < _ATTEMPTS - 1:
            sleep(_BACKOFF_SEC[attempt])
    raise SourceError(f"下载 Harbor registry 失败，请检查网络后重试：{error}", field=url)


def find_dataset(registry: list[dict[str, object]], name: str, version: str) -> DatasetEntry:
    """按「名字@版本」取出一个数据集。

    Raises:
        SourceError: 没有这个数据集或版本，或它的题目没有固定 commit。
    """
    found: dict[str, object] | None = None
    versions: list[str] = []
    for item in registry:
        if item.get("name") != name:
            continue
        versions.append(str(item.get("version")))
        if str(item.get("version")) == version:
            found = item

    if found is None:
        known = "、".join(sorted(versions)) if versions else "这个名字没有任何版本"
        raise SourceError(f"registry 里没有 {name}@{version}；已有的版本：{known}", field=name)

    tasks: list[RegistryTask] = []
    raw_tasks = found.get("tasks", [])
    if not isinstance(raw_tasks, list):
        raw_tasks = []
    for raw in raw_tasks:
        if not isinstance(raw, dict):
            continue
        commit = str(raw.get("git_commit_id") or "")
        # commit 写成 HEAD 之类的题目无法复现，宁可拒绝也不给出不确定的结果。
        if not _SHA1.fullmatch(commit):
            raise SourceError(
                f"数据集 {name}@{version} 的题目 {raw.get('name')!r} 没有固定 commit"
                f"（写的是 {commit!r}），无法保证结果可复现",
                field=name,
            )
        tasks.append(
            RegistryTask(
                name=str(raw.get("name")),
                git_url=str(raw.get("git_url")),
                commit=commit,
                path=str(raw.get("path")),
            )
        )
    return DatasetEntry(name=name, version=version, tasks=tuple(tasks))
