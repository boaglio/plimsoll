"""Calibration against a /usage snapshot.

`/usage` reports percentages, never the underlying quota, so a limit can only be
inferred: if $25.80 of consumption reads as 18%, the full allowance is roughly
$143. Everything here is built on that inference and inherits its weaknesses —
see `Snapshot.caveats()`.

Consumption is measured in API-equivalent dollars rather than raw tokens,
because a token of Opus and a token of Haiku plainly do not draw equally against
a subscription limit; cost is the closest locally-computable weighting.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

CONFIG = Path.home() / ".config" / "plimsoll" / "snapshot.json"

# Percentages print as whole numbers, so a reading of N% is really N ± 0.5.
ROUNDING = 0.5


@dataclass
class Window:
    percent: float          # as reported by /usage at capture time
    resets_at: str          # ISO 8601
    cost_at_capture: float  # API-equivalent dollars consumed when captured

    def implied_limit(self) -> float | None:
        """Total allowance in API-equivalent dollars, or None if unknowable."""
        if self.percent <= 0:
            return None  # 0% gives no information about the denominator
        return self.cost_at_capture / (self.percent / 100)

    def error_band(self) -> float:
        """Relative error from percentage rounding alone, as a fraction."""
        if self.percent <= 0:
            return 1.0
        return ROUNDING / self.percent

    def reset_time(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.resets_at)
        except (TypeError, ValueError):
            return None

    def expired(self, now: datetime) -> bool:
        reset = self.reset_time()
        return reset is not None and now >= reset

    def project(self, cost_since_capture: float) -> float | None:
        """Estimated percent used now. None when it cannot be inferred."""
        limit = self.implied_limit()
        if limit is None or limit <= 0:
            return None
        return self.percent + (cost_since_capture / limit) * 100


@dataclass
class Snapshot:
    captured_at: str
    session: Window
    week: Window

    def capture_time(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.captured_at)
        except (TypeError, ValueError):
            return None

    def age_hours(self, now: datetime) -> float | None:
        captured = self.capture_time()
        if captured is None:
            return None
        return (now - captured).total_seconds() / 3600

    @staticmethod
    def caveats() -> list[str]:
        return [
            "the limit is inferred from a rounded percentage, not reported",
            "local transcripts miss usage from claude.ai and other machines",
            "Anthropic may weight models differently than by API list price",
            "the +50% weekly promo shifts the denominator until Aug 19",
        ]


def load(path: Path | None = None) -> Snapshot | None:
    target = path or CONFIG
    try:
        raw = json.loads(target.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    try:
        return Snapshot(
            captured_at=raw["captured_at"],
            session=Window(**raw["session"]),
            week=Window(**raw["week"]),
        )
    except (KeyError, TypeError):
        return None


def save(snapshot: Snapshot, path: Path | None = None) -> Path:
    target = path or CONFIG
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(asdict(snapshot), indent=2) + "\n")
    return target
