"""Qt desktop summary of Claude Code usage.

Shows consumption for the day, week, and month, plus the 5-hour rolling window
that subscription limits actually use. It deliberately shows no "remaining"
figure: limits are enforced server-side and are recorded nowhere on disk, so
there is no honest denominator to divide by. See README, "Why there is no quota
remaining".
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import limits, loader
from .loader import Record
from .qt import (
    QApplication,
    QColor,
    QFont,
    QPalette,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    Qt,
    QTimer,
    QVBoxLayout,
    QWidget,
)

SPARK = "▁▂▃▄▅▆▇█"
BASE_PT = 10
RELOAD_MS = 60_000
SPARK_HOURS = 12


def pt(delta: int = 0) -> int:
    return max(BASE_PT + delta, 6)


def scaled_font(delta: int = 0, bold: bool = False, family: str | None = None) -> QFont:
    font = QFont(family) if family else QFont()
    font.setPointSize(pt(delta))
    font.setBold(bold)
    return font


@dataclass
class Totals:
    tokens: int = 0
    cost: float = 0.0
    calls: int = 0

    def add(self, record: Record) -> None:
        self.tokens += record.total_tokens
        self.cost += record.cost or 0.0
        self.calls += 1


def human_tokens(n: int) -> str:
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if n >= limit:
            return f"{n / limit:.1f}{suffix}"
    return str(n)


def sparkline(values: list[int]) -> str:
    if not values:
        return ""
    peak = max(values)
    if peak == 0:
        return SPARK[0] * len(values)
    return "".join(SPARK[min(int(v / peak * (len(SPARK) - 1) + 0.5), 7)] for v in values)


def summarize(records: list[Record], since: datetime) -> Totals:
    totals = Totals()
    for record in records:
        if record.timestamp >= since:
            totals.add(record)
    return totals


class Block(QFrame):
    """One period: a big token count with a caption and a smaller sub-line."""

    def __init__(self, caption: str) -> None:
        super().__init__()
        self.setObjectName("block")
        self.setFrameShape(QFrame.Shape.StyledPanel)

        self._caption = QLabel(caption.upper())
        self._caption.setObjectName("caption")
        self._caption.setFont(scaled_font(-3))

        self._value = QLabel("—")
        self._value.setFont(scaled_font(+8, bold=True))

        self._sub = QLabel("")
        self._sub.setObjectName("muted")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(1)
        layout.addWidget(self._caption)
        layout.addWidget(self._value)
        layout.addWidget(self._sub)

    def set(self, totals: Totals) -> None:
        self._value.setText(human_tokens(totals.tokens))
        self._sub.setText(f"{totals.calls:,} calls · ${totals.cost:,.2f} equiv.")


def humanize(delta: timedelta) -> str:
    minutes = max(int(delta.total_seconds() // 60), 0)
    hours, minutes = divmod(minutes, 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days}d {hours}h"
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


class Gauge(QFrame):
    """Estimated share of a limit consumed, with a bar and a reset countdown.

    The percentage is inferred from a /usage snapshot, never measured, so it is
    always rendered with a '~' and an explicit error band.
    """

    def __init__(self, caption: str) -> None:
        super().__init__()
        self.setObjectName("block")
        self.setFrameShape(QFrame.Shape.StyledPanel)

        self._caption = QLabel(caption.upper())
        self._caption.setObjectName("caption")
        self._caption.setFont(scaled_font(-3))

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(6)

        self._value = QLabel("—")
        self._value.setFont(scaled_font(+4, bold=True))

        self._sub = QLabel("")
        self._sub.setObjectName("muted")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(1)
        layout.addWidget(self._caption)
        layout.addWidget(self._value)
        layout.addWidget(self._bar)
        layout.addWidget(self._sub)

    def set_unknown(self, reason: str) -> None:
        self._value.setText("—")
        self._bar.setValue(0)
        self._sub.setText(reason)

    def set(self, percent: float, band: float, resets_in: timedelta | None) -> None:
        percent = max(percent, 0.0)
        self._bar.setValue(min(int(round(percent)), 100))
        self._value.setText(f"~{percent:.0f}% used")
        margin = max(percent * band, 0.5)
        unit = "pt" if margin < 1.5 else "pts"
        detail = f"±{margin:.0f} {unit} (estimate)"
        if resets_in is not None:
            detail += f" · resets in {humanize(resets_in)}"
        self._sub.setText(detail)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Plimsoll")
        self._records: list[Record] = []

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(9)

        header = QHBoxLayout()
        title = QLabel("Claude Code usage")
        title.setFont(scaled_font(+2, bold=True))
        header.addWidget(title)
        header.addStretch(1)
        self._updated = QLabel()
        self._updated.setObjectName("muted")
        header.addWidget(self._updated)
        root.addLayout(header)

        # Limit-bearing windows first: these are the ones that can cut you off.
        gauges = QHBoxLayout()
        gauges.setSpacing(8)
        self._session_gauge = Gauge("Session limit")
        self._week_gauge = Gauge("Weekly limit")
        gauges.addWidget(self._session_gauge)
        gauges.addWidget(self._week_gauge)
        root.addLayout(gauges)

        blocks = QHBoxLayout()
        blocks.setSpacing(8)
        self._today = Block("Today")
        self._week = Block("This week")
        self._month = Block("This month")
        for block in (self._today, self._week, self._month):
            blocks.addWidget(block)
        root.addLayout(blocks)

        spark_row = QHBoxLayout()
        spark_row.setSpacing(8)
        self._spark = QLabel()
        self._spark.setFont(scaled_font(+2, family="monospace"))
        self._spark_caption = QLabel()
        self._spark_caption.setObjectName("muted")
        spark_row.addWidget(self._spark)
        spark_row.addWidget(self._spark_caption)
        spark_row.addStretch(1)
        root.addLayout(spark_row)

        self._note = QLabel()
        self._note.setObjectName("note")
        self._note.setWordWrap(True)
        root.addWidget(self._note)

        self.reload()
        self.resize(self.sizeHint())

        # Usage is appended to disk as Claude Code runs, so poll rather than
        # making the user ask for fresh numbers.
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.reload)
        self._timer.start(RELOAD_MS)

    def reload(self) -> None:
        self._records = loader.load()
        self.refresh()
        self._updated.setText(f"updated {datetime.now().strftime('%H:%M')}")

    def refresh(self) -> None:
        records = self._records
        now = datetime.now().astimezone()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

        today = date.today()
        week_start = midnight - timedelta(days=today.weekday())  # Monday
        month_start = midnight.replace(day=1)

        self._today.set(summarize(records, midnight))
        self._week.set(summarize(records, week_start))
        self._month.set(summarize(records, month_start))

        self._render_gauges(records, now)
        self._render_sparkline(records, now)

        if not records:
            self._note.setText(
                f"No usage data found in {loader.PROJECTS_DIR}. "
                "Run Claude Code once; this window refreshes every minute."
            )

    def _render_gauges(self, records: list[Record], now: datetime) -> None:
        snapshot = limits.load()
        if snapshot is None:
            for gauge in (self._session_gauge, self._week_gauge):
                gauge.set_unknown("no calibration — run: plimsoll --calibrate")
            self._note.setText(
                "Limits are enforced server-side and are never reported as a "
                "number, only as a percentage. Run /usage in Claude Code, then "
                "plimsoll --calibrate, to infer them."
            )
            return

        captured = snapshot.capture_time()
        pairs = [
            (self._session_gauge, snapshot.session, "session"),
            (self._week_gauge, snapshot.week, "week"),
        ]
        for gauge, window, label in pairs:
            reset = window.reset_time()
            if window.expired(now):
                # Past the reset the old percentage says nothing about the new
                # window, and the fresh one is unknowable without another read.
                gauge.set_unknown(f"{label} window rolled over — re-run /usage")
                continue
            since = summarize(records, captured).cost if captured else 0.0
            projected = window.project(since)
            if projected is None:
                gauge.set_unknown("cannot infer limit from 0%")
                continue
            gauge.set(
                projected,
                window.error_band(),
                (reset - now) if reset else None,
            )

        age = snapshot.age_hours(now)
        age_text = f"{humanize(timedelta(hours=age))} ago" if age is not None else "unknown"
        self._note.setText(
            f"Percentages are estimates, not measurements — inferred from a "
            f"/usage snapshot taken {age_text} and projected forward using local "
            f"token counts. They drift, because "
            f"{limits.Snapshot.caveats()[1]} and {limits.Snapshot.caveats()[2]}. "
            f"Re-run /usage in Claude Code for the authoritative figure."
        )

    def _render_sparkline(self, records: list[Record], now: datetime) -> None:
        buckets = [0] * SPARK_HOURS
        for record in records:
            age = (now - record.timestamp).total_seconds() / 3600
            if 0 <= age < SPARK_HOURS:
                buckets[SPARK_HOURS - 1 - int(age)] += record.total_tokens
        self._spark.setText(sparkline(buckets))
        if any(buckets):
            self._spark_caption.setText(
                f"tokens/hour, last {SPARK_HOURS}h — peak {human_tokens(max(buckets))}/h"
            )
        else:
            self._spark_caption.setText(f"no activity in the last {SPARK_HOURS}h")


def blend(front: QColor, back: QColor, weight: float) -> QColor:
    """Mix two colours, `weight` being the share of `front`."""
    return QColor(
        round(front.red() * weight + back.red() * (1 - weight)),
        round(front.green() * weight + back.green() * (1 - weight)),
        round(front.blue() * weight + back.blue() * (1 - weight)),
    )


def stylesheet(palette: QPalette | None = None) -> str:
    """Build the stylesheet against the live palette.

    Secondary text is derived by mixing the theme's own text and background
    colours. Qt's `palette(dark)` role must NOT be used for this: it means "a
    dark shade", which is dark-on-dark and unreadable under Breeze Dark and
    every other dark theme.
    """
    if palette is None:
        text, window, base = QColor("#000000"), QColor("#efefef"), QColor("#ffffff")
    else:
        text = palette.color(QPalette.ColorRole.WindowText)
        window = palette.color(QPalette.ColorRole.Window)
        base = palette.color(QPalette.ColorRole.Base)

    # Kept close to full contrast — these labels carry the caveats, so they
    # must stay legible rather than decorative.
    muted = blend(text, window, 0.78).name()
    caption = blend(text, base, 0.72).name()
    border = blend(text, window, 0.30).name()

    return f"""
#block {{
    border: 1px solid {border};
    border-radius: 6px;
    background: palette(base);
}}
#caption {{ color: {caption}; letter-spacing: 1px; }}
#muted {{ color: {muted}; font-size: {pt(-2)}pt; }}
#note {{
    color: {muted};
    font-size: {pt(-2)}pt;
    border-left: 3px solid {border};
    padding: 6px 9px;
}}
"""


STYLESHEET = stylesheet()


def calibrate() -> int:
    """Prompt for the numbers /usage prints and infer the limits from them."""
    print("Run /usage inside Claude Code, then enter what it shows.\n")
    now = datetime.now().astimezone()
    records = loader.load()

    def ask_percent(label: str) -> float:
        while True:
            raw = input(f"  {label} — percent used (e.g. 18): ").strip().rstrip("%")
            try:
                return float(raw)
            except ValueError:
                print("    expected a number")

    def ask_reset(label: str, example: str) -> datetime:
        while True:
            raw = input(f"  {label} — resets at ({example}): ").strip()
            try:
                parsed = datetime.fromisoformat(raw)
            except ValueError:
                print("    expected ISO format, e.g. 2026-07-19T20:59")
                continue
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=now.tzinfo)

    session_pct = ask_percent("Current session")
    session_reset = ask_reset("Current session", "2026-07-19T20:59")
    week_pct = ask_percent("Current week")
    week_reset = ask_reset("Current week", "2026-07-22T06:59")

    # Measure consumption over each window as it stands right now; paired with
    # the reported percentage, that yields the implied allowance.
    session_start = session_reset - timedelta(hours=5)
    week_start = week_reset - timedelta(days=7)
    session_cost = summarize(records, session_start).cost
    week_cost = summarize(records, week_start).cost

    snapshot = limits.Snapshot(
        captured_at=now.isoformat(),
        session=limits.Window(session_pct, session_reset.isoformat(), round(session_cost, 4)),
        week=limits.Window(week_pct, week_reset.isoformat(), round(week_cost, 4)),
    )
    path = limits.save(snapshot)

    print(f"\nSaved {path}")
    for label, window in (("session", snapshot.session), ("week", snapshot.week)):
        limit = window.implied_limit()
        if limit is None:
            print(f"  {label}: 0% reported — limit cannot be inferred")
        else:
            print(
                f"  {label}: {window.percent:.0f}% of ${window.cost_at_capture:.2f}"
                f" implies a ~${limit:.0f} allowance (±{window.error_band() * 100:.0f}%)"
            )
    print("\nThese are inferences, not measurements. They drift because:")
    for caveat in limits.Snapshot.caveats():
        print(f"  · {caveat}")
    return 0


def main(argv: list[str] | None = None) -> int:
    global BASE_PT, STYLESHEET

    args = list(sys.argv if argv is None else argv)
    if "--calibrate" in args:
        return calibrate()
    if "--font-size" in args:
        index = args.index("--font-size")
        try:
            BASE_PT = max(int(args[index + 1]), 6)
        except (IndexError, ValueError):
            print("--font-size requires a number, e.g. --font-size 9", file=sys.stderr)
            return 2
        del args[index : index + 2]

    app = QApplication(args)
    app.setApplicationName("Plimsoll")
    app.setApplicationDisplayName("Plimsoll")
    app.setDesktopFileName("plimsoll")

    base = app.font()
    base.setPointSize(BASE_PT)
    app.setFont(base)

    STYLESHEET = stylesheet(app.palette())
    app.setStyleSheet(STYLESHEET)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
