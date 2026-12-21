"""按固定提交从 git 仓库取出一部分目录。

一个「仓库加提交」对应缓存里的一个稀疏检出目录。题目目录是第三方数据：这里只让 git
把文件写进缓存，不执行其中任何内容。
"""

import subprocess
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path

from trackday.tasks.cache import cache_root
from trackday.tasks.model import SourceError

# 有些机器把 git 配成 autocrlf=true（中文 Windows 的常见默认值），那会把题目里的 shell
# 脚本改成 CRLF 并弄坏它们。每次调用 git 都带上这两个设置，让文件与仓库里的逐字节一致。
_LINE_ENDING_FLAGS = ("-c", "core.autocrlf=false", "-c", "core.eol=lf")

_FETCH_TIMEOUT_SEC = 600.0
_OTHER_TIMEOUT_SEC = 60.0
_ATTEMPTS = 3
_BACKOFF_SEC = (1.0, 2.0, 4.0)

GitRunner = Callable[..., subprocess.CompletedProcess[str]]


def run_git(
    args: Sequence[str],
    *,
    cwd: Path,
    stdin: str | None = None,
    timeout: float = _OTHER_TIMEOUT_SEC,
) -> subprocess.CompletedProcess[str]:
    """执行一条 git 命令。以返回码判断成败，标准错误里可能有无关紧要的警告。"""
    return subprocess.run(
        ["git", *_LINE_ENDING_FLAGS, *args],
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def cache_path_for(git_url: str, commit: str, *, cache_dir: Path | None = None) -> Path:
    """一个「仓库加提交」在缓存里的位置。"""
    host, owner, repo = _url_parts(git_url)
    return cache_root(cache_dir) / "git" / host / owner / repo / commit


def _url_parts(git_url: str) -> tuple[str, str, str]:
    """把仓库地址拆成（主机，所有者，仓库名）。

    只认 ``file://`` 地址和带主机的网址（如 ``https://github.com/owner/repo.git``）。
    """
    parsed = urllib.parse.urlparse(git_url)
    if parsed.scheme == "file":
        path = Path(urllib.request.url2pathname(parsed.path))
        return "file", path.parent.name, path.name
    segments = [segment for segment in parsed.path.split("/") if segment]
    if not parsed.netloc or len(segments) < 2:
        raise SourceError(f"无法从仓库地址 {git_url!r} 里认出所有者和仓库名", field=git_url)
    return parsed.netloc, segments[-2], segments[-1].removesuffix(".git")


def materialize(
    git_url: str,
    commit: str,
    *,
    dirs: Sequence[str] = (),
    files: Sequence[str] = (),
    cache_dir: Path | None = None,
    runner: GitRunner = run_git,
    sleep: Callable[[float], None] = time.sleep,
) -> Path:
    """确保仓库里的这些目录和文件在缓存里可用，返回缓存仓库的根目录。

    ``dirs`` 和 ``files`` 是仓库内的相对路径。同一提交再次调用时不会联网。
    ``runner`` 和 ``sleep`` 存在只是为了让测试能替换掉 git 和等待。

    Raises:
        SourceError: 找不到 git，仓库地址无法识别，或取提交失败。
    """
    try:
        return _materialize(git_url, commit, dirs, files, cache_dir, runner, sleep)
    except FileNotFoundError as exc:
        raise SourceError("找不到 git 命令，请先安装 git") from exc
    except subprocess.TimeoutExpired as exc:
        command = " ".join(exc.cmd) if exc.cmd else ""
        raise SourceError(f"git 操作超时：{command}") from exc


def _materialize(
    git_url: str,
    commit: str,
    dirs: Sequence[str],
    files: Sequence[str],
    cache_dir: Path | None,
    runner: GitRunner,
    sleep: Callable[[float], None],
) -> Path:
    root = cache_path_for(git_url, commit, cache_dir=cache_dir)
    if not (root / ".git").exists():
        root.mkdir(parents=True, exist_ok=True)
        _checked(root, ["init", "-q"], runner)
    # 提交已经在本地就不联网。稀疏仓库只会在检出时按需取文件，这里不读任何 blob。
    if runner(["cat-file", "-e", f"{commit}^{{commit}}"], cwd=root).returncode != 0:
        _fetch(root, git_url, commit, runner=runner, sleep=sleep)

    existing = _sparse_patterns(root, runner)
    wanted = (
        existing
        | {f"/{directory.strip('/')}/" for directory in dirs}
        | {f"/{file.strip('/')}" for file in files}
    )
    head = runner(["rev-parse", "HEAD"], cwd=root)
    up_to_date = wanted == existing and head.returncode == 0 and head.stdout.strip() == commit
    if wanted and not up_to_date:
        # 模式经 stdin 传入：命令行上以 / 开头的参数会被 Git Bash 改写成 Windows 路径，
        # 题目很多时还会超出命令行长度上限。
        patterns = "".join(f"{pattern}\n" for pattern in sorted(wanted))
        _checked(root, ["sparse-checkout", "set", "--no-cone", "--stdin"], runner, stdin=patterns)
        _checked(root, ["checkout", "-q", commit], runner)
    return root


def _sparse_patterns(root: Path, runner: GitRunner) -> set[str]:
    result = runner(["sparse-checkout", "list"], cwd=root)
    # 还没启用稀疏检出时这条命令会失败，视为没有任何模式。
    return set(result.stdout.split()) if result.returncode == 0 else set()


def _checked(
    root: Path, args: Sequence[str], runner: GitRunner, *, stdin: str | None = None
) -> None:
    result = runner(args, cwd=root, stdin=stdin)
    if result.returncode != 0:
        raise SourceError(f"git {' '.join(args)} 失败：{_tail(result.stderr)}", path=root)


def _tail(text: str) -> str:
    """标准错误的最后几行，整段输出常常又长又没用。"""
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return " / ".join(lines[-5:]) if lines else "（没有错误输出）"


def _fetch(
    root: Path,
    git_url: str,
    commit: str,
    *,
    runner: GitRunner,
    sleep: Callable[[float], None],
) -> None:
    error = ""
    for attempt in range(_ATTEMPTS):
        result = runner(
            ["fetch", "--depth", "1", "--filter=blob:none", "-q", git_url, commit],
            cwd=root,
            timeout=_FETCH_TIMEOUT_SEC,
        )
        if result.returncode == 0:
            return
        error = _tail(result.stderr)
        if attempt < _ATTEMPTS - 1:
            sleep(_BACKOFF_SEC[attempt])
    raise SourceError(f"从 {git_url} 取提交 {commit[:12]} 失败：{error}", path=root)
