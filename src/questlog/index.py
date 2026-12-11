"""Player postings over accepted records.

A question names one player, so every claim is filed under the player it
names.  Each bucket is ordered heaviest first by the settlement rank key
``(-reward, day, id)`` -- reward standing, then the day, then the intake id --
which is exactly the order the independent reference ranks in.  A reader can
therefore walk the bucket from the front, stop once the take is filled or the
reward floor is crossed, and trust that a smaller take is a prefix of a larger
one.

The payload is one compact, deterministic JSON document: rows are positional
arrays and the player table is the only map.  There is deliberately no
collection timestamp or other varying field, so writing the same batch twice
yields byte-identical bytes and decoding followed by encoding reproduces the
document byte for byte.
"""

from __future__ import annotations

import json

from . import Budget

_MAGIC = "QL1"
_FORMAT_VERSION = 1
_FIELDS = ('id', 'day', 'player', 'quest', 'step', 'tier', 'reward')


def bucket_of(record):
    """The player one record belongs to (already folded to upper at intake)."""
    return record["player"]


def rank_key(record):
    """Ordering key of one record: reward standing first, then day, then id."""
    return (-record["reward"], record["day"], record["id"])


def build(records, budget=None):
    """File every claim under its player; one unit per record and per filing.

    Every bucket is sorted into settlement rank order so query assembly is a
    single front-to-back walk.
    """
    budget = budget if budget is not None else Budget()
    postings = {}
    for record in records:
        budget.spend(1)
        bucket = bucket_of(record)
        budget.spend(1)
        postings.setdefault(bucket, []).append(record["id"])
    by_id = {record["id"]: record for record in records}
    for ids in postings.values():
        ids.sort(key=lambda rid: rank_key(by_id[rid]))
    return {
        "records": records,
        "records_by_id": by_id,
        "postings": postings,
        "vocab": sorted(postings),
    }


def _row(record):
    return [record[name] for name in _FIELDS]


def serialize(index):
    """Write the index out as compact, deterministic bytes."""
    payload = {
        "m": _MAGIC,
        "v": _FORMAT_VERSION,
        "f": list(_FIELDS),
        "r": [_row(record) for record in index["records"]],
        "p": {bucket: list(ids) for bucket, ids in index["postings"].items()},
    }
    return json.dumps(payload, separators=(",", ":"), sort_keys=False).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output.

    The positional rows are zipped back into record dicts and every bucket is
    re-sorted through the rank key, so a restored index answers exactly like
    the one that was serialised.
    """
    payload = json.loads(data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data)
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown index payload")
    names = tuple(payload.get("f") or _FIELDS)
    records = [dict(zip(names, row)) for row in payload["r"]]
    by_id = {record["id"]: record for record in records}
    postings = {bucket: list(ids) for bucket, ids in payload["p"].items()}
    for ids in postings.values():
        ids.sort(key=lambda rid: rank_key(by_id[rid]))
    return {
        "records": records,
        "records_by_id": by_id,
        "postings": postings,
        "vocab": sorted(postings),
    }
