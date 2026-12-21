"""全部测试共用的夹具。"""

import pytest

from trackday.tasks import LocalProfile


@pytest.fixture
def profile() -> LocalProfile:
    """与内置 quick 档一致的本机运行信息。"""
    return LocalProfile(
        runtime="python",
        python="3.12",
        deps=("pytest", "numpy"),
        workspace_from="environment/workspace",
        workspace_path="/workspace",
        tests_path="/tests",
        verifier_logs_path="/logs/verifier",
    )
