"""批量试验调度。每次尝试独立落盘，重启时从完成的记录重建索引。"""

import hashlib
import json
import math
import os
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from trackday.agent import CommandAgent
from trackday.errors import TrackdayError
from trackday.tasks import LocalSource, Task, Tier
from trackday.trial import save_json, trial

RETRYABLE = {"rate_limit", "api_error", "environment_error"}


@contextmanager
def _lock(directory):
    with (directory / ".lock").open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise TrackdayError("运行目录正被使用", path=directory) from exc
        yield


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise TrackdayError("不能读取运行记录", path=path) from exc


def _task_snapshot(task):
    snapshot = task.to_dict()
    if isinstance(task.source, LocalSource):
        # 本地题没有固定提交；防止同一路径下的测试或答案被更换后混入旧成绩。
        files = {}
        for path in sorted(task.path.rglob("*")):
            if path.is_file() and path.resolve().is_relative_to(task.path.resolve()):
                with path.open("rb") as stream:
                    files[path.relative_to(task.path).as_posix()] = hashlib.file_digest(
                        stream, "sha256"
                    ).hexdigest()
        snapshot["files"] = files
    return snapshot


def run(
    directory: Path,
    tier: Tier,
    tasks: list[Task],
    agents: list,
    *,
    samples=1,
    workers=1,
    tokens=None,
    seconds=None,
    resume=False,
    retries=2,
    backoff=5,
):
    if min(samples, workers) < 1 or retries < 0 or backoff < 0:
        raise TrackdayError("采样数和并发数必须为正，重试次数和等待时间不能为负")
    if (
        tokens is not None
        and tokens <= 0
        or seconds is not None
        and (not math.isfinite(seconds) or seconds <= 0)
    ):
        raise TrackdayError("预算必须是有限正数")
    names = [a.name if isinstance(a, CommandAgent) else a for a in agents]
    if not names or len(set(names)) != len(names):
        raise TrackdayError("需要至少一个 agent，各 agent 名称必须唯一")
    if tokens is not None and any(
        isinstance(a, CommandAgent) and a.parser == "text" for a in agents
    ):
        raise TrackdayError("token 预算需要结构化用量")
    manifest = dict(
        version=1,
        tier=tier.name,
        profile=asdict(tier.local),
        tasks=[_task_snapshot(t) for t in tasks],
        agents=[asdict(a) if isinstance(a, CommandAgent) else a for a in agents],
        samples=samples,
    )
    jobs = [(t, a, s) for t in tasks for a in agents for s in range(1, samples + 1)]
    directory = directory.resolve()
    if any(directory.is_relative_to(t.path.resolve()) for t in tasks):
        raise TrackdayError("运行目录不能放在题目内", path=directory)
    directory.mkdir(parents=True, exist_ok=True)
    with _lock(directory):
        path = directory / "manifest.json"
        if resume:
            previous = _read(path)
            previous_limits = previous.pop("limits")
            if previous != json.loads(json.dumps(manifest)):
                raise TrackdayError("续跑参数与 manifest 不一致", path=path)
            if tokens is None:
                tokens = previous_limits["tokens"]
            if seconds is None:
                seconds = previous_limits["seconds"]
        else:
            if any(p.name != ".lock" for p in directory.iterdir()):
                raise TrackdayError("请选择空运行目录，或使用 --resume", path=directory)
        manifest["limits"] = dict(tokens=tokens, seconds=seconds)
        save_json(path, manifest)
        return _schedule(directory, jobs, tier.local, workers, tokens, seconds, retries, backoff)


def _schedule(root, jobs, profile, workers, tokens, seconds, retries, backoff):
    done = {}
    attempts = {}
    pending = deque()
    spent = 0
    used_seconds = 0.0
    reserved_seconds = 0.0
    unknown = False
    unmetered_tokens = False
    token_debit = 0
    reservations = root / "reservations"
    reservations.mkdir(exist_ok=True)
    for index in range(len(jobs)):
        base = root / "trials" / str(index)
        previous = sorted(base.iterdir(), key=lambda p: int(p.name)) if base.exists() else []
        attempts[index] = max((int(p.name) for p in previous), default=0)
        for attempt in previous:
            allocation_path = reservations / f"{index}-{attempt.name}.json"
            allocation = _read(allocation_path) if allocation_path.exists() else {}
            if (attempt / "result.json").exists():
                row = _read(attempt / "result.json")
                spent += row["tokens"] or 0
                used_seconds += row["duration_sec"]
                unknown |= row["tokens"] is None
                if row["tokens"] is None:
                    unmetered_tokens |= allocation.get("tokens") is None
                    token_debit += allocation.get("tokens") or 0
                if row["failure"] == "budget_exhausted":
                    continue
                if row["failure"] not in RETRYABLE or int(attempt.name) > retries:
                    done[index] = row
            else:
                unknown = True
                token_debit += allocation.get("tokens") or 0
                unmetered_tokens |= allocation.get("tokens") is None
                reserved_seconds += allocation.get("seconds") or 0
                if seconds is not None and allocation.get("seconds") is None:
                    raise TrackdayError("中断的尝试缺少耗时记录，无法核算时长预算", path=attempt)
        if index not in done:
            pending.append(index)
    pause_until = 0
    status = "complete"
    # 有预算时逐次结算，至多一条在途试验可能越过 token 软上限。
    capacity = 1 if tokens is not None or seconds is not None else workers
    with ThreadPoolExecutor(max_workers=capacity) as pool:
        active = {}
        while pending or active:
            remaining = None if seconds is None else seconds - used_seconds - reserved_seconds
            exhausted = (
                tokens is not None
                and (unmetered_tokens or spent + token_debit >= tokens)
                or remaining is not None
                and remaining <= 0
            )
            while pending and len(active) < capacity and not exhausted:
                delay = pause_until - time.monotonic()
                if delay > 0:
                    if active:
                        break
                    time.sleep(delay)
                index = pending.popleft()
                task, agent, sample = jobs[index]
                attempts[index] += 1
                path = root / "trials" / str(index) / str(attempts[index])
                allowance = None if tokens is None else tokens - spent - token_debit
                save_json(
                    reservations / f"{index}-{attempts[index]}.json",
                    dict(tokens=allowance, seconds=remaining),
                )
                future = pool.submit(
                    trial, task, profile, agent, path, sample=sample, seconds=remaining
                )
                active[future] = index, allowance
            if not active:
                status = "budget_exhausted"
                break
            finished, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in finished:
                index, allowance = active.pop(future)
                row = future.result()
                spent += row["tokens"] or 0
                used_seconds += row["duration_sec"]
                unknown |= row["tokens"] is None
                if row["tokens"] is None:
                    unmetered_tokens |= allowance is None
                    token_debit += allowance or 0
                if row["failure"] in RETRYABLE and attempts[index] <= retries:
                    if row["failure"] == "rate_limit":
                        pause_until = time.monotonic() + backoff * 2 ** (attempts[index] - 1)
                    pending.appendleft(index)
                else:
                    done[index] = row
    target = root / "results.jsonl"
    tmp = target.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        for index in sorted(done):
            stream.write(json.dumps(done[index]) + "\n")
    tmp.replace(target)
    if any(row["failure"] == "budget_exhausted" for row in done.values()):
        status = "budget_exhausted"
    state = dict(
        status=status,
        completed=len(done),
        planned=len(jobs),
        known_tokens=spent,
        reserved_tokens_without_usage=token_debit,
        reserved_seconds_without_usage=reserved_seconds,
        usage_incomplete=unknown,
        duration_sec=used_seconds,
    )
    save_json(root / "status.json", state)
    return state
