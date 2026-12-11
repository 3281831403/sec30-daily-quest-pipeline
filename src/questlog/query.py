"""Question checking and claim assembly.

A question names one player, a bound on the reward and a take.  The check is
strict: exactly the three documented keys (no missing and no extra keys), a
player shaped like the ones on the wire, an integer bound inside the scale and
an integer take inside the documented window.  Booleans are not integers here
even though ``bool`` subclasses ``int``.  A refused question never reaches the
assembly stage, so it spends no units, warms no cache and moves no counter.

Assembly walks the player bucket in its settled rank order -- heaviest first,
ties by day then id -- and stops once the take is filled or the reward floor is
crossed (rewards are non-increasing along the bucket).  Because the walk is the
same global ranking for every take, the answer for a smaller take is always the
leading prefix of the answer for a larger one.
"""

from __future__ import annotations

import re

from . import Budget

TAKE_MAX = 40
MIN_REWARD_MIN = 0
MIN_REWARD_MAX = 300

_BUCKET = re.compile(r"^P\d{4}$", re.I)

REQUIRED_KEYS = ("player", "min_reward", "want")


def check(spec):
    """Return ``(ok, reason)`` for a question.

    The rejection codes are stable strings; callers only rely on the boolean.
    """
    if not isinstance(spec, dict):
        return False, "bad_shape"
    if set(spec.keys()) != set(REQUIRED_KEYS):
        return False, "bad_fields"

    player = spec["player"]
    bound = spec["min_reward"]
    want = spec["want"]

    if isinstance(player, bool) or not isinstance(player, str) or not _BUCKET.match(player):
        return False, "bad_player"

    if isinstance(bound, bool) or not isinstance(bound, int):
        return False, "bad_min_reward"
    if not MIN_REWARD_MIN <= bound <= MIN_REWARD_MAX:
        return False, "bad_min_reward"

    if isinstance(want, bool) or not isinstance(want, int):
        return False, "bad_want"
    if not 1 <= want <= TAKE_MAX:
        return False, "bad_want"

    return True, ""


def _hit(record):
    """Build the caller-facing hit dict with exactly the seven frozen fields."""
    return {
        "id": record["id"],
        "day": record["day"],
        "player": record["player"],
        "quest": record["quest"],
        "step": record["step"],
        "tier": record["tier"],
        "reward": record["reward"],
    }


def _record(index, rid):
    by_id = index.get("records_by_id")
    if by_id is not None:
        return by_id[rid]
    return index["records"][rid]


def run(index, cache, spec, budget=None):
    """Assemble the answer for an already checked question.

    One abstract unit is charged for handling a cache-miss question and one
    per delivered row; cache hits are served from the resident copy at no
    charge, which is what makes an immediate re-ask nearly free.  The returned
    list is always owned by the caller (the cache keeps its own deep copy).
    """
    budget = budget if budget is not None else Budget()
    player = spec["player"].upper()
    bound = spec["min_reward"]
    want = spec["want"]
    key = (player, bound, want)

    cached = cache.fetch(key)
    if cached is not None:
        return cached

    budget.spend(1)
    hits = []
    for rid in index["postings"].get(player, ()):
        record = _record(index, rid)
        if record["reward"] < bound:
            # The bucket is reward-sorted descending; every later row is below
            # the floor too, so the walk can stop here.
            break
        hits.append(_hit(record))
        if len(hits) >= want:
            break

    budget.spend(len(hits))
    cache.store(key, hits)
    return hits
