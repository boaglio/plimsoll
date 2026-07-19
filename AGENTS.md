# AGENTS.md

Working notes for AI agents contributing to Plimsoll. Everything below was
learned by getting it wrong first — please don't re-derive it.

## What this is

A read-only Qt desktop app (KDE) that parses local Claude Code transcripts from
`~/.claude/projects/**/*.jsonl` and reports token usage, API-equivalent cost, and
inferred limit gauges. It makes no network calls, and must not start making any.

## Commands

```sh
./bin/plimsoll                  # run
./bin/plimsoll --font-size 8    # run compact
./bin/plimsoll --calibrate      # refresh limit inference from /usage
./install.sh                    # KDE menu entry (per-user, no sudo)
```

No test suite yet. Verify changes by rendering offscreen and inspecting state:

```sh
QT_QPA_PLATFORM=offscreen python3 -c "
from plimsoll import app as A
from plimsoll.qt import QApplication
q = QApplication([]); q.setStyleSheet(A.stylesheet(q.palette()))
w = A.MainWindow(); w.show(); q.processEvents()
w.grab().save('/tmp/shot.png')
"
```

## Layout

| Path | Role |
| --- | --- |
| `plimsoll/loader.py` | Parses JSONL into `Record`s. Dedup and path decoding live here. |
| `plimsoll/pricing.py` | Rate table and cost model. The only place rates belong. |
| `plimsoll/limits.py` | `/usage` snapshot storage and limit inference. |
| `plimsoll/app.py` | All UI. Widgets, layout, stylesheet, CLI entry. |
| `plimsoll/qt.py` | Binding shim: PySide6 preferred, PyQt5 fallback. |
| `bin/plimsoll` | Launcher. Lives in `bin/` because a script and the package cannot share a name in one directory. |

## Non-negotiable: never invent a limit

The app's whole reason to exist is telling the user where they stand, which makes
a confidently wrong number worse than no number.

- Claude subscription limits are **enforced server-side and recorded nowhere on
  disk.** Do not add a "remaining quota" readout sourced from local files.
- `/usage` reports a **percentage and a reset time, never the quota.** The
  allowance in `limits.py` is *inferred* by dividing measured consumption by that
  percentage. It is an estimate and must always render with `~` and an error band.
- Underestimating is the dangerous direction — it tells someone they have room
  when they don't. When in doubt, widen the band or show nothing.
- After a window's reset time passes, show "rolled over", **not** a stale figure.
  The old percentage says nothing about the new window.
- Pro has **no daily or monthly quota.** The real limits are the ~5-hour session
  block and the weekly cap. Today/week/month blocks are consumption only; never
  attach a gauge to them.

Known reasons the inference drifts, all documented in `Snapshot.caveats()`:
rounded percentages, local transcripts missing claude.ai and other machines,
unknown per-model weighting, and the promo that shifts the weekly denominator.

## Traps that have already caused bugs

**`palette(dark)` is not "a dark-theme colour."** It means *a dark shade*. Used
for text on Breeze Dark it scored 1.49:1 contrast — invisible. Secondary text
colours are computed in `stylesheet()` by blending the live palette's text and
background. Keep them above 4.5:1 in both light and dark.

**The offscreen renderer lies about theming.** `QT_QPA_PLATFORM=offscreen`
ignores the desktop theme and reports a *light* palette, so screenshots will not
reveal a dark-theme contrast bug. To check dark, construct a `QPalette` with
Breeze Dark's colours (`#141618` window, `#202326` base, `#fcfcfc` text) and pass
it to `stylesheet()`.

**Calibrate against the window, not the conversation.** The `Session` header in
`/usage` reports the *conversation* total, which can span several limit windows.
Using it once implied a $143 session allowance where the true figure was $44 — a
3× overestimate in the dangerous direction. `--calibrate` measures the window
itself; keep it that way.

**One API response can appear in several transcripts** when a session is resumed
or forked. `loader.py` dedupes on `requestId` + `message.id`. Removing that
inflates every figure.

**Project directory names are lossy.** `/home/x/a-b-c` and `/home/x/a/b/c` encode
identically. `loader._resolve` disambiguates against the filesystem, longest
segment first, and falls back to the naive split for deleted projects.

**Cache writes have two tiers.** 5-minute is 1.25× base input, 1-hour is 2×, and
reads are 0.1×. Records carry `cache_creation.ephemeral_{5m,1h}_input_tokens`
separately — price them separately. This usage is ~97% cache, so collapsing the
tiers visibly skews totals.

**Re-enabling table sorting re-sorts on column 0.** If a table's row order is
meaningful, either leave sorting off or explicitly re-apply the intended sort
after filling. This silently alphabetised the rolling-window rows once.

**Skip synthetic turns.** Harness-injected messages carry a `<...>` model id and
no tokens; `loader.py` drops them so they don't count as unpriced calls.

## Qt binding shim

`qt.py` prefers PySide6 and falls back to PyQt5, because KDE systems commonly
ship only `python3-pyside6.qtcore` — without QtWidgets, so the Qt6 import fails.
Every symbol re-exported there must exist with **identical spelling in both
bindings**, scoped enums included (`Qt.AlignmentFlag.AlignRight`,
`QTableWidget.EditTrigger.NoEditTriggers`). Verify before adding one:

```sh
python3 -c "from PyQt5.QtWidgets import QProgressBar; print('ok')"
```

Import Qt symbols from `plimsoll.qt`, never from `PySide6`/`PyQt5` directly.

## Conventions

- Sizes derive from `BASE_PT` in `app.py`; don't hardcode point sizes or pixel
  paddings that should scale with it.
- Cost is measured in API-equivalent dollars, not raw tokens, since a token of
  Opus and a token of Haiku do not draw equally on a limit. Label it as
  equivalent value, never as an amount billed — users are on flat-rate plans.
- Pricing changes go in `pricing.py` only, and belong in the README table too.
- The UI is deliberately one screen with no tabs or dropdowns. Prefer removing
  detail over adding navigation.
