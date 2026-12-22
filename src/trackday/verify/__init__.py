"""verify 模块：这道题做对了没有。

对外只导出 ``__all__`` 里的名字。
"""

from trackday.verify.reward import Verdict, VerifierFailure

__all__ = [
    "Verdict",
    "VerifierFailure",
]
