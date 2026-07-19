"""Model pricing, in USD per million tokens.

Cache multipliers follow the documented ratios: writes cost 1.25x base input
for the 5-minute TTL and 2x for the 1-hour TTL; reads cost 0.1x.
"""

CACHE_WRITE_5M = 1.25
CACHE_WRITE_1H = 2.0
CACHE_READ = 0.1

# (input, output) per million tokens
BASE = {
    "claude-fable-5": (10.00, 50.00),
    "claude-mythos-5": (10.00, 50.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-opus-4-6": (5.00, 25.00),
    "claude-opus-4-5": (5.00, 25.00),
    "claude-sonnet-5": (3.00, 15.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
}

# Fallbacks for model ids not in the table above (new releases, dated
# snapshots, provider-prefixed ids). Matched as substrings, longest first.
_FAMILY = [
    ("fable", (10.00, 50.00)),
    ("mythos", (10.00, 50.00)),
    ("opus", (5.00, 25.00)),
    ("sonnet", (3.00, 15.00)),
    ("haiku", (1.00, 5.00)),
]


def rates(model: str) -> tuple[float, float] | None:
    """Return (input, output) $/Mtok for a model id, or None if unrecognized."""
    if model in BASE:
        return BASE[model]
    lowered = model.lower()
    for key, value in _FAMILY:
        if key in lowered:
            return value
    return None


def cost(model: str, usage: dict) -> float | None:
    """Cost in USD for one usage record. None when the model is unpriced."""
    rate = rates(model)
    if rate is None:
        return None
    inp, out = rate
    creation = usage.get("cache_creation") or {}
    write_1h = creation.get("ephemeral_1h_input_tokens", 0)
    write_5m = creation.get("ephemeral_5m_input_tokens", 0)

    # Older records carry only the aggregate; assume the 5m default for those.
    total_write = usage.get("cache_creation_input_tokens", 0)
    if not creation and total_write:
        write_5m = total_write

    return (
        usage.get("input_tokens", 0) * inp
        + usage.get("output_tokens", 0) * out
        + write_5m * inp * CACHE_WRITE_5M
        + write_1h * inp * CACHE_WRITE_1H
        + usage.get("cache_read_input_tokens", 0) * inp * CACHE_READ
    ) / 1_000_000
