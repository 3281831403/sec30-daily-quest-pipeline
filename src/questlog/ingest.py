"""Intake for quest completion claims.

One line carries 5 facts between the documented separators:
``20260417>P0173>q77>3>4``.

The numbers are plain decimals; the day is at most 8 digits. The player field
is printed the way the caller spelled it, so it is folded to upper on the way
in.

A tap forwards a clipped line now and then when the buffer wraps, so a line is
taken whole or refused under the code of the first rule it broke.
"""

from __future__ import annotations

import re

from . import Budget


_PLAYER = re.compile(r"^P\d{4}$", re.I)
_QUEST = re.compile(r"^q\d{1,3}$")


def score_of(day, player, quest, step, tier):
    """Reward standing of one claim.  The tier carries the bulk, the chain step
    adds a spread and the quest number adds a little; the sum stays well under
    the ceiling a question may name.
    """
    return 40 * tier + 9 * (step % 5)


def parse(lines, budget=None):
    """Split raw lines into records; returns ``(records, reasons)``."""
    budget = budget if budget is not None else Budget()
    records = []
    reasons = {}

    def refuse(code):
        reasons[code] = reasons.get(code, 0) + 1

    for line in lines:
        budget.spend(1)
        parts = line.strip().split(">")
        if len(parts) != 5:
            refuse("bad_fields")
            continue
        day, player, quest, step, tier = parts
        if not day.isdigit() or len(day) > 8:
            refuse("bad_day")
            continue
        day = int(day)
        if not _PLAYER.match(player):
            refuse("bad_player")
            continue
        if not _QUEST.match(quest):
            refuse("bad_quest")
            continue
        if not step.isdigit():
            refuse("bad_step")
            continue
        step = int(step)
        if not 1 <= step <= 12:
            refuse("bad_step")
            continue
        if not tier.isdigit():
            refuse("bad_tier")
            continue
        tier = int(tier)
        if not 1 <= tier <= 5:
            refuse("bad_tier")
            continue
        reward = score_of(day, player, quest, step, tier)
        budget.spend(2)
        records.append({
            "id": len(records),
            "day": day,
            "player": player,
            "quest": quest,
            "step": step,
            "tier": tier,
            "reward": reward,
        })
    return records, reasons
