# Plimsoll

A ship's plimsoll line marks how deep it may safely sit in the water. This is the
same idea for Claude Code: a small Qt desktop app for KDE showing where you sit
against your usage limits, plus token counts and API-equivalent cost.

It is entirely read-only and offline — it parses `~/.claude/projects/**/*.jsonl`
and never contacts any network service.

> **Not affiliated with Anthropic.** The limit gauges are *inferred* from a
> `/usage` snapshot, not reported by any API, and the cost figures are list-price
> equivalents rather than amounts billed. `/usage` inside Claude Code is the
> authoritative source for both.

![Plimsoll showing session and weekly limit gauges above daily, weekly and monthly token totals](docs/screenshot.png)

## Run

```sh
./bin/plimsoll
./bin/plimsoll --font-size 8    # more compact
./bin/plimsoll --font-size 12   # larger
```

The whole layout — fonts, table rows, padding, window size — is derived from one
base font size, which defaults to 10pt. The app sets this explicitly rather than
inheriting the desktop font, because KDE's default (12pt here) makes a dense
table view unwieldy. Raise it with `--font-size` if the text is too small.

To make a size permanent, edit `Exec=` in
`~/.local/share/applications/plimsoll.desktop`, or change `BASE_PT` in
`plimsoll/app.py` and re-run `./install.sh`.

## Add to the KDE application menu

```sh
./install.sh
```

Writes a `.desktop` entry to `~/.local/share/applications/` — no sudo required.

## Requirements

Python 3 plus a Qt binding. The app prefers PySide6 (Qt6, matching Plasma 6) and
falls back to PyQt5, which is already installed on most KDE systems.

For the Qt6 look, install the widget modules:

```sh
sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtgui
```

## How costs are calculated

Each assistant turn in the transcripts records a `usage` block. Cost is the sum
of four separately-priced token classes:

| Class | Rate |
| --- | --- |
| Input | base |
| Output | base output rate |
| Cache write, 5-minute TTL | 1.25 × base input |
| Cache write, 1-hour TTL | 2 × base input |
| Cache read | 0.1 × base input |

The two cache-write tiers are priced separately using the `cache_creation`
breakdown in each record, rather than collapsing them into one rate.

Base rates per million tokens (`plimsoll/pricing.py`):

| Model | Input | Output |
| --- | --- | --- |
| Opus 4.8 / 4.7 / 4.6 | $5 | $25 |
| Sonnet 5 / 4.6 | $3 | $15 |
| Haiku 4.5 | $1 | $5 |
| Fable 5 | $10 | $50 |

Unrecognized model ids fall back to their family rate; anything still unmatched
is excluded from the cost total and reported in the status bar.

**These are list-price equivalents, not amounts billed.** On a Pro or Max
subscription you pay a flat fee, so the figures show what the same usage would
have cost on the API — useful for comparing projects against each other, not for
reconciling a bill. They also exclude any discount, promotional rate, or batch
pricing on your account.

## Limit gauges, and why they are estimates

`/usage` reports a percentage and a reset time — never the quota itself. So the
allowance can only be *inferred*: if $7.97 of consumption reads as 18%, the full
session allowance is about $44. Run:

```sh
./bin/plimsoll --calibrate
```

Enter the percentages and reset times `/usage` printed. The app measures your own
consumption over the same windows, derives the implied allowance, and stores it in
`~/.config/plimsoll/snapshot.json`. The gauges then project forward from that
snapshot using local token counts.

The gauges always show `~` and an error band, because these are inferences:

- The percentage is rounded to a whole number, so 18% means 17.5–18.5% — about
  ±3% relative. At 8% the band is ±6%.
- Local transcripts miss usage from claude.ai and from other machines, so the
  estimate runs low if you use either.
- Anthropic may weight models by something other than API list price. Consumption
  is measured in API-equivalent dollars rather than raw tokens precisely because a
  token of Opus and a token of Haiku cannot draw equally on a limit — but that is
  a guess at their weighting, not knowledge of it.
- The +50% weekly promo running through Aug 19 shifts the denominator, and will
  shift it back.

Re-calibrate whenever the numbers drift from what `/usage` reports. **`/usage` is
authoritative; this app is a convenience.** After a window rolls over, the gauge
shows "window rolled over" rather than a stale figure, since the old percentage
says nothing about the new window.

A calibration caveat worth knowing: the `Session` header block in `/usage` reports
your *conversation* total, which can span more than one limit window. Calibrating
on that number instead of the window's own usage overstates the allowance —
by 3× in the first run here. `--calibrate` measures the window itself.

## Why there is no "quota remaining" without calibration

Subscription rate limits are enforced server-side. Nothing in `~/.claude` records
a limit, a remaining balance, or a reset time — not the transcripts, and not
`stats-cache.json`, which holds message and token counts only. Any percentage
this app displayed would require inventing a denominator, so it displays none.

**For your actual remaining quota, run `/usage` inside an interactive Claude Code
session.** That queries the server, which is the only thing that knows.

What the app does show is the consumption side, in the **Rolling windows** panel:
tokens and value in the trailing 5-hour, 24-hour, 7-day, and 30-day windows, plus
an hourly sparkline along the bottom. Those windows are measured backwards from
the current moment rather than by calendar day, mirroring how rolling limits
behave.

## License

MIT — see [LICENSE](LICENSE).

## Theming

Secondary text colours are computed at startup by mixing the active palette's
own text and background colours, so the app adapts to light and dark themes.

Do not replace these with Qt's `palette(dark)` role. Despite the name it does not
mean "a colour suited to dark themes" — it means "a dark shade", which lands
dark-on-dark under Breeze Dark and scores about 1.5:1 contrast, effectively
invisible. The computed colours hold above 8:1 in both Breeze Light and Breeze
Dark, comfortably past the 4.5:1 WCAG AA threshold.

Worth knowing when testing: Qt's `offscreen` platform ignores the desktop theme
and reports a light palette, so screenshots taken that way will not reveal a
dark-theme contrast problem.

## Layout

One screen, no dropdowns or tabs — every figure is visible without a click. Four
headline cards sit above four panels: rolling windows, recent days, projects, and
models. Each panel is intentionally narrow (name, tokens, value); the per-class
token breakdown that earlier versions showed is dropped in favour of fitting
everything at once.

Click any column header to re-sort a panel. The rolling-windows panel is not
sortable, because its row order (shortest window first) carries meaning that an
alphabetical sort would destroy.

## Notes on accuracy

- **Deduplication.** One API response can appear in several transcripts when a
  session is resumed or forked. Records are deduplicated on
  `requestId` + `message.id` so they are not double counted.
- **Project paths.** Claude Code encodes `/home/you/my-project` as
  `-home-you-my-project`, which is ambiguous — a directory whose name contains
  hyphens looks identical to nested directories. Paths are resolved against the
  filesystem to recover the real name, falling back to the naive split for
  projects that have since been deleted.
- **Synthetic turns.** Harness-injected placeholder messages carry a `<...>`
  model id and no tokens; they are skipped.
