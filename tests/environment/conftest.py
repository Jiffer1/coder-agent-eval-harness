"""environment 模块专用的夹具。通用的（venv、shell、进程计数）在 ``tests/conftest.py``。"""

import shutil
from pathlib import Path

import pytest


@pytest.fixture
def offline_pip(fake_wheel_dir, monkeypatch) -> Path:
    """让 pip 只看本地的 wheel 目录，不联网。"""
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_FIND_LINKS", str(fake_wheel_dir))
    return fake_wheel_dir


@pytest.fixture
def reward_of():
    """取回环境里的 /logs/verifier，读出 reward.txt 的内容（去掉首尾空白）。"""

    def read(environment, tmp_path) -> str:
        logs = tmp_path / "verifier-logs"
        shutil.rmtree(logs, ignore_errors=True)
        environment.download_dir("/logs/verifier", logs)
        return (logs / "reward.txt").read_text(encoding="utf-8").strip()

    return read
