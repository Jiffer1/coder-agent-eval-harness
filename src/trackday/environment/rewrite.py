"""环境内路径与宿主机路径的对应，以及文本改写。

本机模式下试验目录就是环境的根：环境内路径 ``/a/b`` 对应 ``<试验目录>/a/b``。
题目的脚本和测试写死了容器里的路径（例如 ``/workspace``），所以文件进入环境时要把这些
路径换成宿主机上的实际路径。题目目录本身永远不动，改写只发生在拷贝出来的副本上。
"""

import re
import shutil
import stat
import string
from collections.abc import Iterable, Mapping
from pathlib import Path, PurePosixPath

from trackday.environment.contract import EnvironmentError, EnvPath

SNIFF_BYTES = 8192
"""判断一个文件是不是二进制文件时，看开头多少字节。"""

TEXT_LIMIT = 8 * 1024 * 1024
"""超过这个大小的文件不改写，按字节拷贝。"""

_SAFE_CHARS = frozenset(string.ascii_letters + string.digits + r"/\:_-.+")
_UNSAFE_IN_NAME = '\\"*:?<>|' + "\0"


def check_trial_dir(trial_dir: Path) -> Path:
    """校验试验目录：必须是绝对路径，而且不含空白字符和 shell 的特殊字符。

    不少脚本把路径直接写在命令行里，不带引号，路径里有空格就会断成两个参数。
    """
    trial_dir = Path(trial_dir)
    if not trial_dir.is_absolute():
        raise EnvironmentError("试验目录必须是绝对路径", path=trial_dir)
    unsafe = sorted({char for char in str(trial_dir) if char not in _SAFE_CHARS})
    if unsafe:
        shown = "、".join(repr(char) for char in unsafe)
        raise EnvironmentError(
            "试验目录只能含字母、数字和 / \\ : _ - . +，不能有空白字符或特殊字符"
            f"（{shown}）。请换一个位置",
            path=trial_dir,
        )
    return trial_dir


def rewrite_text(text: str, replacements: Mapping[str, str]) -> str:
    """把文本里出现的环境内路径换成对应的写法。

    一个路径要「单独成词」才算出现：前一个字符不能是字母、数字、``_``、``.``、``/``、``-``，
    后一个字符不能是字母、数字、``_``、``.``、``-``。所以 ``/workspace/x.py`` 和 ``"/workspace"``
    会被替换，``/workspace2``、``../workspace``、``file:///workspace`` 不会。
    有前缀关系的几个路径，先替换长的。
    """
    if not replacements:
        return text
    keys = sorted(replacements, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![A-Za-z0-9_./-])(" + "|".join(re.escape(key) for key in keys) + r")(?![A-Za-z0-9_.-])"
    )
    return pattern.sub(lambda match: replacements[match.group(0)], text)


class PathMap:
    """一个试验目录里的路径换算。``declared`` 是档位声明的几个环境内路径，只有它们会被改写。"""

    def __init__(self, trial_dir: Path, declared: Iterable[str]) -> None:
        self._root = Path(trial_dir)
        declared_paths = sorted(
            {str(PurePosixPath(path)) for path in declared}, key=len, reverse=True
        )
        self._replacements = {
            path: self.host_path(EnvPath(path)).as_posix() for path in declared_paths
        }

    def host_path(self, env_path: EnvPath) -> Path:
        """环境内路径对应的宿主机路径。路径不合法或者逃出环境时报错。"""
        pure = PurePosixPath(env_path)
        if not pure.is_absolute():
            raise EnvironmentError("环境内路径必须以 / 开头", field=env_path)
        for part in pure.parts[1:]:
            if part == "..":
                raise EnvironmentError("环境内路径不能用 .. 逃出环境", field=env_path)
            if any(char in _UNSAFE_IN_NAME for char in part):
                raise EnvironmentError("环境内路径里有不能当文件名的字符", field=env_path)
        return self._root.joinpath(*pure.parts[1:])

    def rewrite(self, text: str) -> str:
        """把一段文本里的环境内路径换成宿主机路径的写法。"""
        return rewrite_text(text, self._replacements)

    def copy_tree(self, host_dir: Path, env_path: EnvPath) -> None:
        """把宿主机目录的内容拷进环境内的 ``env_path``，文本文件里的环境内路径顺带改写。

        目标不存在就创建，已存在就合并，同名文件覆盖。
        """
        source = Path(host_dir)
        if not source.is_dir():
            raise EnvironmentError("要上传的不是一个目录", path=source)
        target = self.host_path(env_path)
        target.mkdir(parents=True, exist_ok=True)
        source_root = source.resolve()
        for item in sorted(source.rglob("*")):
            destination = target / item.relative_to(source)
            if _is_link(item):
                real = item.resolve()
                if real.is_dir() or not real.is_relative_to(source_root) or not real.exists():
                    raise EnvironmentError(
                        "要上传的目录里有不能复制的符号链接：它指向目录，或者指向目录外",
                        path=item,
                    )
                item = real
            if item.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            elif item.is_file():
                _copy_file(item, destination, self._replacements)


def _is_link(path: Path) -> bool:
    """是不是符号链接，或者 Windows 上的目录连接点。

    不检查就跟着走，会把目录外的东西拷进环境。目录连接点不需要特权就能建，所以也要认。
    """
    if path.is_symlink():
        return True
    attributes = getattr(path.lstat(), "st_file_attributes", 0)
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _copy_file(source: Path, destination: Path, replacements: Mapping[str, str]) -> None:
    if source.stat().st_size > TEXT_LIMIT:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        return
    data = source.read_bytes()
    if b"\0" not in data[:SNIFF_BYTES]:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            if destination.suffix.lower() == ".sh":
                # Windows 上检出时常把行尾变成 CRLF，而 bash 会把 \r 当成命令的一部分
                text = text.replace("\r\n", "\n")
            data = rewrite_text(text, replacements).encode("utf-8")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
