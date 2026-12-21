"""tasks 模块对外的数据对象与异常。

全部是不可变的 dataclass。题目、档位这些数据要在模块之间传来传去，
任何一方都不应该悄悄改动它们。
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Severity = Literal["error", "warning"]


class TrackdayError(Exception):
    """所有可预期错误的基类，命令行顶层统一捕获。"""

    def __init__(self, message: str, *, path: Path | None = None, field: str | None = None) -> None:
        super().__init__(message)
        self.path = path
        self.field = field

    def __str__(self) -> str:
        details = [str(part) for part in (self.path, self.field) if part is not None]
        text = super().__str__()
        return f"{text}（{'，'.join(details)}）" if details else text


class TaskFormatError(TrackdayError):
    """题目目录不合法：缺必需文件，或 task.toml 无法解析。"""


class TierError(TrackdayError):
    """档位文件不合法。"""


class SourceError(TrackdayError):
    """下载或定位题目失败。"""


@dataclass(frozen=True)
class Problem:
    """校验发现的一个问题。"""

    severity: Severity
    message: str
    path: Path


@dataclass(frozen=True)
class LocalSource:
    """题目来自本地目录。"""

    path: Path
    dataset: str


@dataclass(frozen=True)
class GitSource:
    """题目从某个仓库的固定提交里取出来。"""

    git_url: str
    commit: str
    path: str
    dataset: str


TaskSource = LocalSource | GitSource


@dataclass(frozen=True)
class LocalProfile:
    """来自档位，描述在本机上跑这类题需要什么。

    `workspace_from` 是任务目录下的相对路径；其余几个 `*_path` 是环境内的路径。
    """

    runtime: str
    python: str
    deps: tuple[str, ...]
    workspace_from: str
    workspace_path: str
    tests_path: str
    verifier_logs_path: str


@dataclass(frozen=True)
class Selection:
    """档位的选题规则。`filters` 是「metadata 的键到允许值列表」。"""

    count: int
    seed: int
    filters: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class LocalDataset:
    """档位的题目来自本地目录。"""

    path: Path


@dataclass(frozen=True)
class RegistryDataset:
    """档位的题目来自 Harbor registry 里的某个数据集。"""

    dataset: str
    version: str


TierSource = LocalDataset | RegistryDataset


@dataclass(frozen=True)
class Tier:
    """一个档位：跑哪些题，以及在本机怎么跑。"""

    name: str
    description: str
    source: TierSource
    select: Selection
    local: LocalProfile


def _source_to_dict(source: TaskSource) -> dict[str, object]:
    if isinstance(source, LocalSource):
        return {"kind": "local", "path": str(source.path), "dataset": source.dataset}
    return {
        "kind": "git",
        "git_url": source.git_url,
        "commit": source.commit,
        "path": source.path,
        "dataset": source.dataset,
    }


@dataclass(frozen=True)
class Task:
    """一道题。`path` 是宿主机上的任务目录；`unsupported` 非空表示本机模式跑不了。"""

    id: str
    name: str
    dataset: str
    path: Path
    instruction: str
    agent_timeout_sec: float | None
    verifier_timeout_sec: float | None
    tests_dir: Path
    solution_script: Path | None
    metadata: dict[str, object]
    source: TaskSource
    unsupported: tuple[str, ...]
    cpus: float | None
    memory_mb: int | None
    storage_mb: int | None

    def to_dict(self) -> dict[str, object]:
        """转成能用 json.dumps 直接序列化的字典，路径转成字符串。"""
        return {
            "id": self.id,
            "name": self.name,
            "dataset": self.dataset,
            "path": str(self.path),
            "instruction": self.instruction,
            "agent_timeout_sec": self.agent_timeout_sec,
            "verifier_timeout_sec": self.verifier_timeout_sec,
            "tests_dir": str(self.tests_dir),
            "solution_script": (
                None if self.solution_script is None else str(self.solution_script)
            ),
            "metadata": self.metadata,
            "source": _source_to_dict(self.source),
            "unsupported": list(self.unsupported),
            "cpus": self.cpus,
            "memory_mb": self.memory_mb,
            "storage_mb": self.storage_mb,
        }
