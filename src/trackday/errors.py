"""全项目共用的异常基类。"""

from pathlib import Path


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
