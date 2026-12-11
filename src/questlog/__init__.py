"""Daily quest chain claims.

Stages pass plain dicts.  These shapes are the frozen contract:

    Record = {"id": int, "day": int, "player": str, "quest": str, "step": int, "tier": int, "reward": int}
    Hit    = the same keys as Record
    Spec   = {"player": str, "min_reward": int, "want": int}

The reward of a record is what its bucket is ranked by, and a question
names one player, a bound on that reward and a take.

Every stage charges abstract units for the items it touches.  A caller may hand
in a :class:`Budget`; without one the stage charges a throw-away Budget, so
accounting never survives a call and two runs of the same batch read the same.
"""

from __future__ import annotations

__all__ = ["Budget", "__version__"]

__version__ = "1"


class Budget:
    """Accumulates abstract work units for the stages that touch items."""

    __slots__ = ("units",)

    def __init__(self):
        self.units = 0

    def spend(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.units += amount

    def clear(self):
        self.units = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Budget(units=%d)" % self.units
