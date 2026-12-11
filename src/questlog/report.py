"""Run summary (the settlement footer).

The footer is a fixed eleven-column document -- one key each for intake
totals, the refusal ledger, the catalogue size, the player count, question
and row counters, the warm-cache counters and the three busiest tiers -- plus
the format version.  It is rendered as sorted-key JSON with no timestamp or
other varying field, so two runs over the same batch render identical text
and refusing a malformed question leaves the footer untouched.
"""

from __future__ import annotations

import json

from . import __version__

FOOTER_KEYS = (
    "accepted",
    "rejected",
    "reject_reasons",
    "entries",
    "players",
    "lookups",
    "shown",
    "warm_hits",
    "warm_misses",
    "top_tiers",
    "version",
)


def _top_tiers(records, limit=3):
    """The busiest tiers by claim count, ties broken by tier number."""
    counts = {}
    for record in records:
        tier = record["tier"]
        counts[tier] = counts.get(tier, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [tier for tier, _count in ranked[:limit]]


def build(state):
    """Collect the eleven footer columns for a run."""
    stats = state.get("stats") or {}
    index_obj = state.get("index") or {}
    cache = state.get("cache")
    records = index_obj.get("records") or state.get("records") or []
    reasons = dict(stats.get("reject_reasons") or {})

    accepted = int(stats.get("accepted", len(records)))
    rejected = int(stats.get("rejected", sum(reasons.values())))
    players = index_obj.get("vocab")
    if players is None:
        players = sorted({record["player"] for record in records})

    return {
        "accepted": accepted,
        "rejected": rejected,
        "reject_reasons": reasons,
        "entries": len(records),
        "players": len(players),
        "lookups": int(stats.get("requests", 0)),
        "shown": int(stats.get("hits", 0)),
        "warm_hits": int(getattr(cache, "hits", 0)),
        "warm_misses": int(getattr(cache, "misses", 0)),
        "top_tiers": _top_tiers(records),
        "version": str(__version__),
    }


def render(report):
    """Render the footer as deterministic sorted-key JSON text."""
    return json.dumps(report, indent=1, sort_keys=True)
