"""Read usage records out of ~/.claude/projects/**/*.jsonl."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import pricing

PROJECTS_DIR = Path.home() / ".claude" / "projects"


@dataclass(frozen=True)
class Record:
    timestamp: datetime
    project: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_write_5m: int
    cache_write_1h: int
    cache_read: int
    cost: float | None

    @property
    def total_tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_write_5m
            + self.cache_write_1h
            + self.cache_read
        )


def _resolve(segments: list[str], base: Path) -> Path | None:
    """Rebuild a real path from hyphen-split segments.

    Claude Code encodes '/home/fb/claude/foo' as '-home-fb-claude-foo', which is
    lossy: a directory literally named 'boteco-das-ias' encodes the same way as
    'boteco/das/ias'. Longest-first matching against the filesystem recovers the
    true path when the directory still exists.
    """
    if not segments:
        return base
    for count in range(len(segments), 0, -1):
        candidate = base / "-".join(segments[:count])
        if candidate.is_dir():
            resolved = _resolve(segments[count:], candidate)
            if resolved is not None:
                return resolved
    return None


def _project_name(jsonl_path: Path) -> str:
    """Turn the encoded directory name back into a readable path."""
    raw = jsonl_path.parent.name
    if not raw.startswith("-"):
        return raw

    segments = [s for s in raw[1:].split("-") if s]
    resolved = _resolve(segments, Path("/"))
    # Fall back to the naive decoding for projects that have since been deleted.
    path = str(resolved) if resolved else "/" + "/".join(segments)

    home = str(Path.home())
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home) :]
    return path


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def load(projects_dir: Path | None = None) -> list[Record]:
    """Load every priced assistant turn, newest last.

    A single API response can be written into more than one transcript (resumed
    or forked sessions), so requestId + message id dedupe the double counting.
    """
    root = projects_dir or PROJECTS_DIR
    if not root.is_dir():
        return []

    seen: set[tuple[str, str]] = set()
    records: list[Record] = []

    for path in sorted(root.glob("*/*.jsonl")):
        project = _project_name(path)
        try:
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("type") != "assistant":
                    continue
                message = entry.get("message") or {}
                usage = message.get("usage")
                if not usage:
                    continue

                key = (entry.get("requestId") or "", message.get("id") or "")
                if key != ("", "") and key in seen:
                    continue
                seen.add(key)

                timestamp = _parse_ts(entry.get("timestamp"))
                if timestamp is None:
                    continue

                model = message.get("model") or "unknown"
                # Harness-injected placeholder turns, not billable API calls.
                if model.startswith("<"):
                    continue
                creation = usage.get("cache_creation") or {}
                write_1h = creation.get("ephemeral_1h_input_tokens", 0)
                write_5m = creation.get("ephemeral_5m_input_tokens", 0)
                if not creation:
                    write_5m = usage.get("cache_creation_input_tokens", 0)

                records.append(
                    Record(
                        timestamp=timestamp,
                        project=project,
                        model=model,
                        input_tokens=usage.get("input_tokens", 0),
                        output_tokens=usage.get("output_tokens", 0),
                        cache_write_5m=write_5m,
                        cache_write_1h=write_1h,
                        cache_read=usage.get("cache_read_input_tokens", 0),
                        cost=pricing.cost(model, usage),
                    )
                )

    records.sort(key=lambda r: r.timestamp)
    return records
