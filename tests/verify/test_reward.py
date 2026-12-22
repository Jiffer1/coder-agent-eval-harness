"""读 reward 文件：Harbor 的判定契约。不碰环境，不起进程。"""

import re
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from trackday.environment import ExecResult
from trackday.verify import Verdict, VerifierFailure
from trackday.verify.reward import read_verdict

_TIMEOUT = 600


def run(**changes) -> ExecResult:
    """一次正常结束的测试脚本的运行结果，可以改其中几个字段。"""
    fields = {"returncode": 0, "timed_out": False, "duration_sec": 0.25, "stdout": "", "stderr": ""}
    return ExecResult(**{**fields, **changes})


def verifier_dir(tmp_path: Path, **contents: bytes | str) -> Path:
    """造一个取回来的判定目录。``reward_txt="1"`` 这样的写法会换成文件名 reward.txt。"""
    directory = tmp_path / "verifier"
    directory.mkdir(parents=True)
    for name, content in contents.items():
        data = content.encode("utf-8") if isinstance(content, str) else content
        (directory / name.replace("_txt", ".txt").replace("_json", ".json")).write_bytes(data)
    return directory


def read(tmp_path: Path, **contents) -> Verdict:
    return read_verdict(verifier_dir(tmp_path, **contents), run(), timeout_sec=_TIMEOUT)


def no_reward(verdict: Verdict, failure: VerifierFailure) -> bool:
    """没有有效读数时的共同形态：原因对得上，其余字段都是「没有读数」。"""
    assert verdict.failure is failure
    assert verdict.rewards is None
    assert verdict.reward is None
    assert verdict.passed is False
    assert verdict.source == ""
    assert verdict.reason != ""
    return True


@pytest.mark.parametrize(
    ("text", "expected"), [("1\n", 1.0), ("0", 0.0), (" 1\r\n", 1.0), ("0.5", 0.5)]
)
def test_reward_txt_is_one_number(tmp_path, text, expected):
    verdict = read(tmp_path, reward_txt=text)

    assert verdict.rewards == {"reward": expected}
    assert verdict.reward == expected
    assert verdict.passed is (expected >= 1)
    assert verdict.failure is None
    assert verdict.reason == ""
    assert verdict.source == "reward.txt"
    assert verdict.returncode == 0


@pytest.mark.parametrize("text", ["", " \r\n\t"], ids=["empty", "blank"])
def test_an_empty_reward_txt_is_refused(tmp_path, text):
    verdict = read(tmp_path, reward_txt=text)

    assert no_reward(verdict, VerifierFailure.EMPTY_REWARD)
    assert "reward.txt" in verdict.reason


@pytest.mark.parametrize(
    "content",
    [b"abc", b"NaN", b"inf", b"1e400", b"\xef\xbb\xbf1"],
    ids=["not-a-number", "nan", "inf", "overflow", "bom"],
)
def test_a_bad_reward_txt_is_refused(tmp_path, content):
    verdict = read(tmp_path, reward_txt=content)

    assert no_reward(verdict, VerifierFailure.BAD_REWARD)
    assert "reward.txt" in verdict.reason


@pytest.mark.parametrize(
    ("text", "rewards", "total"),
    [
        ("1", {"reward": 1.0}, 1.0),
        ("0.5", {"reward": 0.5}, 0.5),
        ('{"reward": 1}', {"reward": 1.0}, 1.0),
        ("true", {"reward": 1.0}, 1.0),
        ('{"correctness": 1, "style": 0}', {"correctness": 1.0, "style": 0.0}, 0.5),
        ('{"style": 0, "reward": 1}', {"style": 0.0, "reward": 1.0}, 1.0),
    ],
)
def test_reward_json_keeps_every_item_and_derives_a_total(tmp_path, text, rewards, total):
    verdict = read(tmp_path, reward_json=text)

    assert verdict.rewards == rewards
    assert verdict.reward == total
    assert verdict.passed is (total >= 1)
    assert verdict.failure is None
    assert verdict.source == "reward.json"


@pytest.mark.parametrize(
    "text",
    [
        '{"reward": 1',
        '{"reward": "1"}',
        '{"a": [1]}',
        '{"a": null}',
        "[]",
        "{}",
        '{"a": NaN}',
        "Infinity",
        "1" + "0" * 400,
    ],
    ids=[
        "broken-json",
        "string-value",
        "list-value",
        "null-value",
        "list",
        "empty-object",
        "nan-value",
        "infinity",
        "huge-int",
    ],
)
def test_a_bad_reward_json_is_refused(tmp_path, text):
    verdict = read(tmp_path, reward_json=text)

    assert no_reward(verdict, VerifierFailure.BAD_REWARD)
    assert "reward.json" in verdict.reason


def test_files_that_are_not_utf8_are_refused(tmp_path):
    bad_txt = verifier_dir(tmp_path / "txt", reward_txt=b"\xff1")
    bad_json = verifier_dir(tmp_path / "json", reward_json=b"\xff")

    for directory in (bad_txt, bad_json):
        verdict = read_verdict(directory, run(), timeout_sec=_TIMEOUT)

        assert no_reward(verdict, VerifierFailure.BAD_REWARD)
        assert "reward." in verdict.reason


def test_reward_json_wins_when_both_files_exist(tmp_path):
    verdict = read(tmp_path, reward_txt="0\n", reward_json='{"reward": 1}')

    assert verdict.rewards == {"reward": 1.0}
    assert verdict.passed is True
    assert verdict.source == "reward.json"


def test_a_bad_reward_json_does_not_fall_back_to_reward_txt(tmp_path):
    verdict = read(tmp_path, reward_txt="1\n", reward_json="{}")

    assert no_reward(verdict, VerifierFailure.BAD_REWARD)


def test_no_reward_file_at_all(tmp_path):
    assert no_reward(read(tmp_path), VerifierFailure.MISSING_REWARD)
    assert no_reward(
        read_verdict(tmp_path / "not-there", run(), timeout_sec=_TIMEOUT),
        VerifierFailure.MISSING_REWARD,
    )


def test_a_timed_out_run_is_a_timeout_even_if_a_reward_was_written(tmp_path):
    directory = verifier_dir(tmp_path, reward_txt="1\n")
    late = run(returncode=None, timed_out=True, duration_sec=1.0)

    verdict = read_verdict(directory, late, timeout_sec=1)

    assert no_reward(verdict, VerifierFailure.TIMEOUT)
    assert verdict.returncode is None
    assert re.search("超过 1 秒", verdict.reason)


def test_the_details_of_the_run_are_kept(tmp_path):
    directory = verifier_dir(tmp_path, reward_txt="1\n")

    verdict = read_verdict(directory, run(returncode=3, duration_sec=0.5), timeout_sec=7)

    assert verdict.returncode == 3
    assert verdict.duration_sec == 0.5
    assert verdict.timeout_sec == 7


def test_a_verdict_cannot_be_changed(tmp_path):
    verdict = read(tmp_path, reward_txt="1\n")

    with pytest.raises(FrozenInstanceError):
        verdict.passed = False


def test_the_failure_values():
    values = [failure.value for failure in VerifierFailure]

    assert values == ["timeout", "missing_reward", "empty_reward", "bad_reward"]
