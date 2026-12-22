"""读 reward 文件：Harbor 的判定契约。

测试脚本把分数写进 ``reward.txt`` 或 ``reward.json``。这里只接收文本和宿主机上的一个目录，
不起进程、不碰环境。
"""

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from trackday.environment.contract import ExecResult

REWARD_TEXT_NAME = "reward.txt"
REWARD_JSON_NAME = "reward.json"
REWARD_KEY = "reward"
PASS_REWARD = 1.0


class VerifierFailure(StrEnum):
    """没有有效读数的原因。"""

    TIMEOUT = "timeout"
    MISSING_REWARD = "missing_reward"
    EMPTY_REWARD = "empty_reward"
    BAD_REWARD = "bad_reward"


@dataclass(frozen=True)
class Verdict:
    """一次判定的结果。

    ``rewards`` 是各项读数，没有有效读数时为 ``None``，此时 ``failure`` 和 ``reason``
    说明原因。测试脚本的退出码只是记录下来，不参与判定。
    """

    rewards: dict[str, float] | None
    failure: VerifierFailure | None
    reason: str
    source: str
    returncode: int | None
    duration_sec: float
    timeout_sec: float

    @property
    def reward(self) -> float | None:
        """总分，见 ``total_reward``。没有有效读数时为 ``None``。"""
        if self.rewards is None:
            return None
        return total_reward(self.rewards)

    @property
    def passed(self) -> bool:
        """总分不低于 1 就算通过。"""
        reward = self.reward
        return reward is not None and reward >= PASS_REWARD


def total_reward(rewards: Mapping[str, float]) -> float:
    """总分：只有一项就是它；有名为 ``reward`` 的项就取它；否则取各项的平均值。"""
    if len(rewards) == 1:
        return next(iter(rewards.values()))
    if REWARD_KEY in rewards:
        return rewards[REWARD_KEY]
    return sum(rewards.values()) / len(rewards)


def read_verdict(verifier_dir: Path, run: ExecResult, *, timeout_sec: float) -> Verdict:
    """从一次测试脚本的运行和取回的判定目录得出结论。

    ``run`` 是测试脚本那次运行的 ``ExecResult``。超时的脚本没跑完，写了半个的读数不算数，
    所以不读文件。否则 ``reward.json`` 优先于 ``reward.txt``；两个都没有、文件是空的、
    解析不出有限的数值，都算没有有效读数。
    """
    rewards: dict[str, float] | None = None
    failure: VerifierFailure | None = None
    reason = ""
    source = ""
    if run.timed_out:
        failure = VerifierFailure.TIMEOUT
        reason = f"测试脚本运行超过 {timeout_sec:g} 秒，已终止"
    else:
        try:
            directory = Path(verifier_dir)
            json_path = directory / REWARD_JSON_NAME
            text_path = directory / REWARD_TEXT_NAME
            if json_path.is_file():
                rewards, source = _json_rewards(json_path), REWARD_JSON_NAME
            elif text_path.is_file():
                rewards, source = _text_reward(text_path), REWARD_TEXT_NAME
            else:
                failure = VerifierFailure.MISSING_REWARD
                reason = f"测试脚本结束了，但没有写 {REWARD_TEXT_NAME} 或 {REWARD_JSON_NAME}"
        except _Rejected as rejected:
            rewards, failure, reason = None, rejected.failure, rejected.reason
    return Verdict(
        rewards=rewards,
        failure=failure,
        reason=reason,
        source=source,
        returncode=run.returncode,
        duration_sec=run.duration_sec,
        timeout_sec=timeout_sec,
    )


class _Rejected(Exception):
    """reward 文件给不出有效读数。"""

    def __init__(self, failure: VerifierFailure, reason: str) -> None:
        super().__init__(reason)
        self.failure = failure
        self.reason = reason


def _text_reward(path: Path) -> dict[str, float]:
    text = _read_text(path).strip()
    if not text:
        raise _Rejected(VerifierFailure.EMPTY_REWARD, f"{path.name} 是空文件")
    try:
        value = float(text)
    except ValueError:
        raise _Rejected(
            VerifierFailure.BAD_REWARD, f"{path.name} 的内容不是数值：{text[:40]!r}"
        ) from None
    if not math.isfinite(value):
        raise _Rejected(VerifierFailure.BAD_REWARD, f"{path.name} 的内容不是有限数：{text[:40]!r}")
    return {REWARD_KEY: value}


def _json_rewards(path: Path) -> dict[str, float]:
    text = _read_text(path)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise _Rejected(VerifierFailure.BAD_REWARD, f"{path.name} 不是合法的 JSON：{exc}") from None
    if isinstance(data, dict):
        if not data:
            raise _Rejected(VerifierFailure.BAD_REWARD, f"{path.name} 是空对象，没有任何读数")
        return {key: _finite(value, path.name, key) for key, value in data.items()}
    return {REWARD_KEY: _finite(data, path.name, None)}


def _finite(value: object, name: str, key: str | None) -> float:
    """reward 文件里的一个值。JSON 的 true 和 false 按 Harbor 的规则算作 1 和 0。"""
    where = f"{name} 的内容" if key is None else f"{name} 里键 {key!r} 的值"
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except OverflowError:
            number = math.inf  # 大到超出 float 范围的整数
        if math.isfinite(number):
            return number
        raise _Rejected(VerifierFailure.BAD_REWARD, f"{where}不是有限数：{_shown(value)}")
    raise _Rejected(VerifierFailure.BAD_REWARD, f"{where}不是数值：{_shown(value)}")


def _shown(value: object) -> str:
    """写进报错信息里的值，太长的截短。"""
    text = repr(value)
    return text if len(text) <= 40 else f"{text[:37]}..."


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise _Rejected(VerifierFailure.BAD_REWARD, f"{path.name} 不是 UTF-8 编码") from None
