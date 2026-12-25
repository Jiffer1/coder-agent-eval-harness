"""从命令的结构化输出提取本次运行的 token 和终态。"""

import json
from dataclasses import dataclass
from pathlib import Path

from trackday.environment import ExecResult


@dataclass(frozen=True)
class AgentSummary:
    tokens: int | None
    failure: str | None


def _tokens(usage, keys):
    if not isinstance(usage, dict) or not {"input_tokens", "output_tokens"} <= usage.keys():
        return None
    counts = [usage.get(key, 0) for key in keys]
    if any(type(n) is not int or n < 0 for n in counts):
        return None
    return sum(counts)


def summarize(parser: str, result: ExecResult, stdout: Path, stderr: Path) -> AgentSummary:
    tokens = 0 if parser == "baseline" else None
    terminal = parser in {"baseline", "text"}
    incomplete_usage = False
    error = ""
    if parser in {"claude", "codex"}:
        with stdout.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                kind = event.get("type")
                if parser == "claude" and kind == "result":
                    terminal = True
                    tokens = _tokens(
                        event.get("usage"),
                        (
                            "input_tokens",
                            "output_tokens",
                            "cache_creation_input_tokens",
                            "cache_read_input_tokens",
                        ),
                    )
                    if event.get("is_error") or event.get("subtype") != "success":
                        error = str(event.get("errors") or event.get("result") or "agent failed")
                if parser == "codex" and kind == "turn.completed":
                    terminal = True
                    count = _tokens(event.get("usage"), ("input_tokens", "output_tokens"))
                    incomplete_usage |= count is None
                    tokens = (tokens or 0) + count if count is not None else None
                if kind == "turn.failed":
                    error = str(event.get("error") or "agent failed")
    if incomplete_usage:
        tokens = None
    if result.timed_out:
        return AgentSummary(tokens, "agent_timeout")
    if result.returncode or error or not terminal:
        with stderr.open("rb") as stream:
            stream.seek(max(0, stderr.stat().st_size - 8192))
            detail = (error + stream.read().decode(errors="replace")).lower()
        if any(key in detail for key in ("rate limit", "rate_limit", "429")):
            return AgentSummary(tokens, "rate_limit")
        if any(key in detail for key in ("api_error", "overloaded", "503", "502")):
            return AgentSummary(tokens, "api_error")
        return AgentSummary(tokens, "agent_error")
    return AgentSummary(tokens, None)
