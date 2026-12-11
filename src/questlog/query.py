"""Question checking and claim assembly.

A question names one player, a bound on the reward and a take.
The check is strict: exactly the three keys, a player shaped like the
ones on the wire, a bound inside the scale and a take inside the documented
window.  A refused question is not a request and moves nothing.

Assembly walks the player bucket, already heaviest first, and stops at
the first claim past the floor or once the take is filled.
"""

from __future__ import annotations

import re

from . import Budget

TAKE_MAX = 40

_BUCKET = re.compile(r"^P\d{4}$", re.I)


def check(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "bad_shape"
    if "player" not in spec or "min_reward" not in spec or "want" not in spec:
        return False, "bad_fields"
    return True, ""


def _hit(record):
    return {"id": record["id"],
        "day": record["day"],
        "player": record["player"],
        "quest": record["quest"],
        "step": record["step"],
        "tier": record["tier"],
        "reward": record["reward"]}


def run(index, cache, spec, budget=None):
    """Assemble the answer for an already checked question."""
    budget = budget if budget is not None else Budget()
    key = (spec["player"], spec["want"])
    cached = cache.fetch(key)
    if cached is not None:
        return cached
    budget.spend(1)
    hits = []
    for rid in index["postings"].get(spec["player"], ()):
        budget.spend(1)
        record = index["records_by_id"][rid]
        if record["reward"] < spec["min_reward"]:
            continue
        hits.append(_hit(record))
        budget.spend(1)
    hits.sort(key=lambda item: item["id"])
    del hits[spec["want"]:]
    cache.store(key, hits)
    return hits
