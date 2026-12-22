"""真题联调：对三道 HumanEvalFix 题目各走一遍「判定、套用标准答案、再判定」。

需要联网，默认不跑。显式指定才执行：

    python -m pytest -q -m network tests/verify/test_network_real_task.py

只执行人工逐行看过的三道题的脚本：python-107、python-0、python-163。
题目的缓存和 venv 的缓存都用临时目录，不碰用户真实的缓存。
只用 trackday 自己的代码，不用探针。
"""

import pytest
from pytest import MonkeyPatch

from trackday.environment import open_local
from trackday.tasks import Task, load_tier
from trackday.tasks.source import find_task
from trackday.verify import verify

pytestmark = pytest.mark.network

VETTED = ("python-107", "python-0", "python-163")


@pytest.fixture(scope="module")
def fetch(tmp_path_factory):
    """联网把题目取到一个临时缓存里。"""
    cache = tmp_path_factory.mktemp("trackday-cache")

    def _fetch(name: str) -> Task:
        with MonkeyPatch.context() as patch:
            patch.delenv("TRACKDAY_REGISTRY_URL", raising=False)
            patch.delenv("TRACKDAY_CACHE_DIR", raising=False)
            return find_task(load_tier("quick"), f"humanevalfix/{name}", cache_dir=cache)

    return _fetch


@pytest.mark.parametrize("name", VETTED)
def test_a_real_task_goes_from_zero_to_one(name, fetch, real_venv, tmp_path):
    task = fetch(name)
    profile = real_venv.profile
    assert task.unsupported == ()
    environment = open_local(tmp_path / "trial", profile, cache_dir=real_venv.cache)
    environment.start()
    try:
        environment.upload_dir(task.path / profile.workspace_from, "/workspace")

        before = verify(environment, task, profile, verifier_dir=tmp_path / "before")
        environment.upload_dir(task.path / "solution", "/solution")
        applied = environment.run_script("/solution/solve.sh", timeout=60)
        after = verify(environment, task, profile, verifier_dir=tmp_path / "after")
    finally:
        environment.stop()

    print(
        f"\n{name}: verify {before.duration_sec:.2f}s -> reward {before.reward}"
        f" ({before.source}); solve.sh {applied.duration_sec:.2f}s;"
        f" verify {after.duration_sec:.2f}s -> reward {after.reward}"
    )

    assert before.rewards == {"reward": 0.0}
    assert before.failure is None
    assert before.passed is False
    assert applied.returncode == 0, applied.stderr
    assert after.rewards == {"reward": 1.0}
    assert after.passed is True
    assert before.duration_sec < 5
    assert after.duration_sec < 5
    assert "pytest" in (tmp_path / "after" / "test-stdout.txt").read_text(encoding="utf-8")
