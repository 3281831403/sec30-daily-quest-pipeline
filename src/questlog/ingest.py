"""Intake for quest completion claims.

One line carries 5 facts between the documented separators:
``20260417>P0173>q77>3>4``.

The numbers are plain decimals; the day is at most 8 digits and must fall
inside the 2026 calendar window used by the settlement book.  The player
field is printed the way the caller spelled it, so it is folded to upper on
the way in; every later bucket and question therefore speaks one spelling.

A tap forwards a clipped line now and then when the buffer wraps, so a line is
taken whole or refused under the code of the first rule it broke.  Refused
lines never become records, never receive an id and never enter a conclusion.
"""

from __future__ import annotations

import re

from . import Budget


_PLAYER = re.compile(r"^P\d{4}$", re.I)
_QUEST = re.compile(r"^q\d{1,3}$")

DAY_MIN = 20260101
DAY_MAX = 20261231

# Refusal codes, in the order the rules are applied.
CODE_FIELDS = "bad_fields"
CODE_DAY = "bad_day"
CODE_PLAYER = "bad_player"
CODE_QUEST = "bad_quest"
CODE_STEP = "bad_step"
CODE_TIER = "bad_tier"


def quest_number(quest):
    """The numeric part of a quest tag such as ``q77`` -> ``77``."""
    return int(quest[1:])


def score_of(day, player, quest, step, tier):
    """Reward standing of one claim.  The tier carries the bulk, the chain step
    adds a spread and the quest number adds a little; the sum stays well under
    the ceiling a question may name.

    The formula is the settlement book's own reading and must stay identical
    to the independent reference used by the checks.
    """
    return 40 * tier + 9 * (step % 5) + (quest_number(quest) % 7)


def parse(lines, budget=None):
    """Split raw lines into records; returns ``(records, reasons)``.

    ``reasons`` maps each refusal code to how many lines broke that rule.
    A line is charged one unit for being read and accepted records are
    charged two more for the fields materialised.
    """
    budget = budget if budget is not None else Budget()
    records = []
    reasons = {}

    def refuse(code):
        reasons[code] = reasons.get(code, 0) + 1

    for line in lines:
        budget.spend(1)
        parts = line.strip().split(">")
        if len(parts) != 5:
            refuse(CODE_FIELDS)
            continue
        day_text, player, quest, step_text, tier_text = parts

        if not day_text.isdigit() or len(day_text) > 8:
            refuse(CODE_DAY)
            continue
        day = int(day_text)
        if not DAY_MIN <= day <= DAY_MAX:
            refuse(CODE_DAY)
            continue

        if not _PLAYER.match(player):
            refuse(CODE_PLAYER)
            continue
        player = player.upper()

        if not _QUEST.match(quest):
            refuse(CODE_QUEST)
            continue

        if not step_text.isdigit():
            refuse(CODE_STEP)
            continue
        step = int(step_text)
        if not 1 <= step <= 12:
            refuse(CODE_STEP)
            continue

        if not tier_text.isdigit():
            refuse(CODE_TIER)
            continue
        tier = int(tier_text)
        if not 1 <= tier <= 5:
            refuse(CODE_TIER)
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
