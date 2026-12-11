"""Bounded store for assembled claim lists.

Keys are the full question triple ``(player, min_reward, want)`` -- the bound
is part of the question, so two questions that share a player and a take but
differ in the reward floor never share a cached answer.  When a new key arrives
at a full store the least recently used resident leaves.

A stored list is never handed out by reference and the store never keeps a
list the caller still owns: both :meth:`store` and :meth:`fetch` move deep
copies.  Every fetch therefore returns fresh dicts and a caller that clears,
appends to or edits its result cannot poison the next answer for the same
question or any other one.
"""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy


class Cache:
    """A small key/value store with a resident cap (``0`` keeps nothing)."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    def fetch(self, key):
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return deepcopy(self._data[key])
        self.misses += 1
        return None

    def store(self, key, hits):
        if self.capacity <= 0:
            return
        if key in self._data:
            self._data[key] = deepcopy(hits)
            self._data.move_to_end(key)
            return
        while len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = deepcopy(hits)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data)
