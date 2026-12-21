"""档位：跑哪些题，以及在本机怎么跑。

档位是一个 TOML 文件。内置档位随包发布，也可以用 ``--tier-file`` 指定自己的。
选题是确定的：同样的题名集合加同样的规则，在任何机器上得到同一个列表。
"""

import random
import tomllib
from collections.abc import Iterable, Mapping
from importlib import resources
from pathlib import Path

from trackday.tasks.model import (
    LocalDataset,
    LocalProfile,
    RegistryDataset,
    Selection,
    Tier,
    TierError,
    TierSource,
)

BUILTIN_TIERS = ("quick",)

# MVP 只会在本机上准备 Python 环境。
_ONLY_RUNTIME = "python"
_PROFILE_STRINGS = (
    "python",
    "workspace_from",
    "workspace_path",
    "tests_path",
    "verifier_logs_path",
)


def _fail(message: str, origin: Path | None, field: str | None) -> TierError:
    return TierError(message, path=origin, field=field)


def _table(data: dict[str, object], key: str, *, origin: Path | None) -> dict[str, object]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise _fail(f"[{key}] 必须是一个表", origin, key)
    return value


def _string(table: dict[str, object], key: str, *, origin: Path | None, section: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise _fail(f"[{section}] 缺少 {key}，或它不是非空字符串", origin, key)
    return value


def _parse_source(table: dict[str, object], *, origin: Path | None) -> TierSource:
    has_registry = "registry" in table
    has_local = "local" in table
    if has_registry == has_local:
        raise _fail("[source] 里 registry 和 local 必须恰好写一个", origin, "source")
    if has_registry:
        dataset, at, version = str(table["registry"]).partition("@")
        if not at or not dataset or not version:
            raise _fail(
                'registry 必须写成 "数据集名@版本"，例如 humanevalfix@1.0', origin, "registry"
            )
        return RegistryDataset(dataset=dataset, version=version)
    value = _string(table, "local", origin=origin, section="source")
    path = Path(value)
    # 相对路径按档位文件所在的目录解释，这样档位可以连同题目目录一起搬走。
    if not path.is_absolute() and origin is not None:
        path = origin.parent / path
    return LocalDataset(path=path)


def _parse_filters(value: object, *, origin: Path | None) -> dict[str, tuple[str, ...]]:
    if not isinstance(value, dict):
        raise _fail("[select.filter] 必须是一个表", origin, "filter")
    filters: dict[str, tuple[str, ...]] = {}
    for key, allowed in value.items():
        if isinstance(allowed, str):
            allowed = [allowed]
        if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
            raise _fail(f"[select.filter] 的 {key} 必须是字符串或字符串列表", origin, "filter")
        filters[key] = tuple(allowed)
    return filters


def _parse_local(table: dict[str, object], *, origin: Path | None) -> LocalProfile:
    strings = {key: _string(table, key, origin=origin, section="local") for key in _PROFILE_STRINGS}
    runtime = _string(table, "runtime", origin=origin, section="local")
    if runtime != _ONLY_RUNTIME:
        raise _fail(f"runtime 是 {runtime!r}，目前只支持 {_ONLY_RUNTIME}", origin, "runtime")
    deps = table.get("deps")
    if not isinstance(deps, list) or not all(isinstance(item, str) for item in deps):
        raise _fail("[local] 的 deps 必须是字符串列表", origin, "deps")
    return LocalProfile(runtime=runtime, deps=tuple(deps), **strings)


def _parse_tier(text: str, *, origin: Path | None) -> Tier:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise _fail(f"档位文件无法解析：{exc}", origin, None) from None

    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise _fail("缺少 name", origin, "name")
    description = data.get("description", "")
    if not isinstance(description, str):
        raise _fail("description 必须是字符串", origin, "description")

    source = _parse_source(_table(data, "source", origin=origin), origin=origin)

    select = data.get("select", {})
    if not isinstance(select, dict):
        raise _fail("[select] 必须是一个表", origin, "select")
    count = select.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise _fail("count 必须是不小于 1 的整数", origin, "count")
    seed = select.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise _fail("seed 必须是整数", origin, "seed")
    filters = _parse_filters(select.get("filter", {}), origin=origin)

    local = _parse_local(_table(data, "local", origin=origin), origin=origin)
    return Tier(
        name=name,
        description=description,
        source=source,
        select=Selection(count=count, seed=seed, filters=filters),
        local=local,
    )


def load_tier(spec: str | Path) -> Tier:
    """加载一个档位：内置档位的名字，或档位文件的路径。

    Raises:
        TierError: 档位不存在，或档位文件不合法。
    """
    if not isinstance(spec, Path) and spec in BUILTIN_TIERS:
        resource = resources.files("trackday.tasks") / "tiers" / f"{spec}.toml"
        return _parse_tier(resource.read_text(encoding="utf-8"), origin=None)

    path = Path(spec)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise TierError(
            f"找不到档位 {spec}：既不是内置档位（{', '.join(BUILTIN_TIERS)}），"
            "也不是存在的档位文件",
            path=path,
        ) from None
    except OSError as exc:
        raise TierError(f"无法读取档位文件：{exc}", path=path) from None
    return _parse_tier(text, origin=path)


def select_names(names: Iterable[str], selection: Selection) -> list[str]:
    """按档位的规则从题名里选题，返回排好序的列表。

    Raises:
        TierError: 要抽的题数多于现有的题数。
    """
    ordered = sorted(set(names))
    if selection.count > len(ordered):
        raise TierError(f"要抽 {selection.count} 道题，但只有 {len(ordered)} 道")
    return sorted(random.Random(selection.seed).sample(ordered, selection.count))


def passes_filter(metadata: Mapping[str, object], filters: Mapping[str, tuple[str, ...]]) -> bool:
    """一道题是否满足全部筛选条件：每个键都要匹配。

    值是列表时（例如 tags）有交集即可，否则要求相等。没有筛选条件时全部通过。
    """
    for key, allowed in filters.items():
        value = metadata.get(key)
        if isinstance(value, list):
            if not any(str(item) in allowed for item in value):
                return False
        elif str(value) not in allowed:
            return False
    return True
