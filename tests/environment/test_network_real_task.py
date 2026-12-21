"""真题联调：对三道 HumanEvalFix 题目各走一遍「原始文件判定、套用标准答案、再判定」。

需要联网，默认不跑。显式指定才执行：

    python -m pytest -q -m network tests/environment/test_network_real_task.py

只执行人工逐行看过的三道题的脚本：python-107、python-0、python-163。
题目的缓存和 venv 的缓存都用临时目录，不碰用户真实的缓存。
只用 trackday 自己的代码，不用探针。
"""

import pytest
from pytest import MonkeyPatch

from trackday.environment import open_local
from trackday.tasks import Task, load_tier
from trackday.tasks.source import find_task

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
def test_a_real_task_goes_from_zero_to_one(name, fetch, real_venv, tmp_path, reward_of):
    task = fetch(name)
    environment = open_local(tmp_path / "trial", real_venv.profile, cache_dir=real_venv.cache)
    environment.start()
    try:
        environment.upload_dir(task.path / "environment" / "workspace", "/workspace")
        environment.upload_dir(task.tests_dir, "/tests")

        first = environment.run_script("/tests/test.sh", timeout=600)
        zero = reward_of(environment, tmp_path)

        environment.upload_dir(task.path / "solution", "/solution")
        applied = environment.run_script("/solution/solve.sh", timeout=60)
        again = environment.run_script("/tests/test.sh", timeout=600)
        one = reward_of(environment, tmp_path)
    finally:
        environment.stop()

    print(
        f"\n{name}: test.sh {first.duration_sec:.2f}s -> reward {zero};"
        f" solve.sh {applied.duration_sec:.2f}s;"
        f" test.sh {again.duration_sec:.2f}s -> reward {one}"
    )
    assert first.returncode == 0, first.stderr
    assert zero == "0", first.stdout
    assert applied.returncode == 0, applied.stderr
    assert again.returncode == 0, again.stderr
    assert one == "1", again.stdout
    assert first.duration_sec < 5
    assert again.duration_sec < 5
