"""缓存目录的位置。"""

import os
import sys
from pathlib import Path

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
