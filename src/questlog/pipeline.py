"""End to end wiring for one run.

``build`` turns a batch of raw lines into the state every later call works
against; ``search`` answers one question; ``restore`` rebuilds a state from
serialised index bytes; ``summarize`` and ``text`` expose the run footer.

A refused question is rejected at the door: it never reaches the query stage,
so it spends no units, does not touch the cache and cannot move a counter,
the footer text or the payload bytes.
"""

from __future__ import annotations

from . import Budget
from .cache import Cache
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 6


def _empty_stats(accepted=0, rejected=0, reasons=None, seen=0):
    return {
        "seen": seen,
        "accepted": accepted,
        "rejected": rejected,
        "reject_reasons": dict(reasons or {}),
        "requests": 0,
        "hits": 0,
    }


def build(lines, capacity=DEFAULT_CAPACITY, budget=None):
    """Build the state for a batch of raw lines."""
    build_budget = Budget() if budget is None else budget
    records, reasons = ingest_mod.parse(lines, build_budget)
    index_obj = index_mod.build(records, build_budget)
    cap = max(0, int(capacity))
    return {
        "capacity": cap,
        "records": records,
        "index": index_obj,
        "cache": Cache(cap),
        # Query accounting is a separate ledger from intake accounting: the
        # budget a caller hands to build measures收账+立账 only.
        "budget": Budget(),
        "stats": _empty_stats(
            accepted=len(records),
            rejected=sum(reasons.values()),
            reasons=reasons,
            seen=len(lines),
        ),
    }


def restore(data, capacity=DEFAULT_CAPACITY):
    """Rebuild a full queryable state from :func:`questlog.index.serialize` bytes."""
    cap = max(0, int(capacity))
    index_obj = index_mod.deserialize(data)
    return {
        "capacity": cap,
        "records": index_obj["records"],
        "index": index_obj,
        "cache": Cache(cap),
        "budget": Budget(),
        "stats": _empty_stats(accepted=len(index_obj["records"])),
    }


def search(state, spec):
    """Answer one question; ``{"ok": bool, "reason": str, "hits": [...]}``.

    Malformed questions get a refusal envelope and leave the state exactly as
    they found it.
    """
    ok, reason = query_mod.check(spec)
    if not ok:
        return {"ok": False, "reason": reason, "hits": []}

    stats = state.setdefault("stats", _empty_stats())
    hits = query_mod.run(state["index"], state["cache"], spec, state["budget"])
    stats["requests"] = int(stats.get("requests", 0)) + 1
    stats["hits"] = int(stats.get("hits", 0)) + len(hits)
    return {"ok": True, "reason": "", "hits": hits}


def summarize(state):
    """Return the eleven-column run footer for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run footer as deterministic JSON text."""
    return report_mod.render(report_mod.build(state))
