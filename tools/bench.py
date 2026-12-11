"""Print the current value of every counted target next to its threshold.

Run from the repository root::

    python tools/bench.py

The batch is generated here, so the numbers move only when the implementation
moves.  Every line is one target: current value, comparison, threshold, verdict.
The last line repeats the readings in machine readable form.
"""

from __future__ import annotations

import gc
import json
import random
import re
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from questlog import Budget, index, pipeline  # noqa: E402

NAME = "sec30-daily-quest-pipeline"
CORPUS = 400
BAD = 16
QUERIES = 34
CAPACITY = 8

LARGE_CORPUS = 4000
LARGE_BAD = 160
LARGE_QUERIES = 340

ACC_MIN = 0.95
QOPS_MAX = 285
QOPS_ONE_MAX = 95
WARM_RATIO_MAX = 0.05
BYTES_MAX = 16414
BUILD_MAX = 2033
LARGE_QOPS_MAX = 3061
LARGE_MEM_MAX = 2028436
ACCEPTED = 384
LARGE_ACCEPTED = 3840

CAPACITIES = (0, 2, 4, 6)

PLAYERS = ('P0107', 'P0121', 'P0134', 'P0152', 'P0208', 'P0219', 'P0233', 'P0246')
BUCKETS = PLAYERS  # the buckets a question may name
FLOORS = (0, 70, 140, 210)
TAKE_MAX = 40
QUESTS = ("q7", "q18", "q23", "q41", "q56", "q77", "q91")
STEPS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)
TIERS = (1, 2, 3, 4, 5)



BAD_LINES = [
    'no-arrows-here',
    '20260417>P0107>q7>3',
    '20260417>P0107>q7>3>4>extra',
    '2026041>P0107>q7>3>4',
    '20261340>P0107>q7>3>4',
    '20260x17>P0107>q7>3>4',
    '20260417>P010>q7>3>4',
    '20260417>P0107X>q7>3>4',
    '20260417>P0107>22>3>4',
    '20260417>P0107>q7>0>4',
    '20260417>P0107>q7>13>4',
    '20260417>P0107>q7>3>9',
    '20260417>P0107>q7>3>0',
    '20260417>P0107>q7>three>4',
    '20260417>P0107>q7>3>',
    '20260417>P0107>q7>-1>4',
]

MALFORMED = BAD_LINES * 2

_PLAYER = re.compile(r"^P\d{4}$", re.I)
_QUEST = re.compile(r"^q\d{1,3}$")

FIELDS = ('id', 'day', 'player', 'quest', 'step', 'tier', 'reward')

EXPECTED_FIELDS = {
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
}

CODES = ('bad_fields', 'bad_day', 'bad_player', 'bad_quest', 'bad_step', 'bad_tier')


def make_lines(seed, n):
    """Deterministic batch of well formed 日常任务链 records."""
    rng = random.Random(seed)

    def vary(text, lower=True):
        if rng.random() < 0.10:
            return text.lower() if lower else text.upper()
        return text

    day = 20260101
    out = []
    for _ in range(n):
        day = 20260101 + (day - 20260101 + rng.randint(1, 3)) % 800
        out.append("%s>%s>%s>%s>%s" % (str(day), vary(rng.choice(PLAYERS), True), rng.choice(QUESTS), str(rng.randint(1, 12)), str(rng.randint(1, 5))))
    return out


def bad_lines():
    """Broken lines spread over the six refusal codes."""
    return list(BAD_LINES)


def batch_with_rejects(seed, total, broken):
    """A batch of ``total`` lines that carries ``broken`` broken ones."""
    good = make_lines(seed, total - broken)
    half = len(good) // 2
    noisy = bad_lines() * (broken // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def case_variant(seed, n):
    """The batch with the bucket field spelled the other way."""
    out = []
    for line in make_lines(seed, n):
        parts = line.split(">")
        parts[1] = parts[1].lower()
        out.append(">".join(parts))
    return out


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split(">")
        if len(parts) != 5:
            continue
        day, player, quest, step, tier = parts
        if not (day.isdigit() and len(day) <= 8):
            continue
        day = int(day)
        if not 20260101 <= day <= 20261231:
            continue
        player = player.upper()
        if not _PLAYER.match(player):
            continue
        if not _QUEST.match(quest):
            continue
        if not (step.isdigit()):
            continue
        step = int(step)
        if not 1 <= step <= 12:
            continue
        if not (tier.isdigit()):
            continue
        tier = int(tier)
        if not 1 <= tier <= 5:
            continue
        reward = 40 * tier + 9 * (step % 5) + (int(quest[1:]) % 7)
        records.append({
            "id": len(records),
            "day": day,
            "player": player,
            "quest": quest,
            "step": step,
            "tier": tier,
            "reward": reward,
        })
    return records


def sort_key(row):
    return (-row['reward'], row['day'], row['id'])


def reference_hits(records, spec):
    hits = [
        {name: row[name] for name in FIELDS}
        for row in records
        if row["player"] == spec["player"]
        and row["reward"] >= spec["min_reward"]
    ]
    hits.sort(key=sort_key)
    return hits[: spec["want"]]


def spec_at(bucket, bound, take):
    return {"player": bucket, "min_reward": bound, "want": take}


def make_specs(seed, n, take=5):
    rng = random.Random(seed)
    return [spec_at(rng.choice(BUCKETS), rng.choice(FLOORS), take)
            for _ in range(n)]


def f1(got, want):
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


BAD_SPECS = [
    "not a question",
    None,
    17,
    {},
    {"player": BUCKETS[0], "min_reward": FLOORS[1]},
    {"player": BUCKETS[0], "min_reward": FLOORS[1], "want": 5, "extra": 1},
    {"player": "", "min_reward": FLOORS[1], "want": 5},
    {"player": "nope", "min_reward": FLOORS[1], "want": 5},
    {"player": BUCKETS[0], "min_reward": FLOORS[1], "want": 0},
    {"player": BUCKETS[0], "min_reward": FLOORS[1], "want": TAKE_MAX + 1},
    {"player": BUCKETS[0], "min_reward": -1, "want": 5},
    {"player": BUCKETS[0], "min_reward": 301, "want": 5},
    {"player": BUCKETS[0], "min_reward": True, "want": 5},
    {"player": BUCKETS[0], "min_reward": FLOORS[1], "want": True},
    {"player": 7, "min_reward": FLOORS[1], "want": 5},
]



def rows():
    out = []
    lines = batch_with_rejects(21, CORPUS, BAD)
    reference = parse_reference(lines)

    budget = Budget()
    state = pipeline.build(lines, capacity=CAPACITY, budget=budget)
    out.append(("intake units", budget.units, "<=", BUILD_MAX))
    report = pipeline.summarize(state)
    out.append(("accepted lines", report.get("accepted", -1), "==", ACCEPTED))
    out.append(("payload bytes", len(index.serialize(state["index"])), "<=", BYTES_MAX))

    asked = pipeline.build(lines, capacity=CAPACITY)
    scores = []
    for spec in make_specs(31, QUERIES):
        scores.append(f1(pipeline.search(asked, spec)["hits"],
                         reference_hits(reference, spec)))
    out.append(("mean overlap", round(sum(scores) / len(scores), 4), ">=", ACC_MIN))
    out.append(("question units", asked["budget"].units, "<=", QOPS_MAX))

    tight = pipeline.build(lines, capacity=CAPACITY)
    for spec in make_specs(32, QUERIES, take=1):
        pipeline.search(tight, spec)
    out.append(("take1 units", tight["budget"].units, "<=", QOPS_ONE_MAX))

    warm = pipeline.build(lines, capacity=CAPACITY)
    specs = [spec_at(BUCKETS[i % 3], FLOORS[i % 4], 5) for i in range(8)]
    before = warm["budget"].units
    first = [pipeline.search(warm, spec)["hits"] for spec in specs]
    first_cost = warm["budget"].units - before
    before = warm["budget"].units
    second = [pipeline.search(warm, spec)["hits"] for spec in specs]
    second_cost = warm["budget"].units - before
    out.append(("warm ratio", round(0.0 if not first_cost else second_cost / first_cost, 3),
                "<=", WARM_RATIO_MAX))
    wrong = sum(1 for spec, hits in zip(specs, second)
                if ids(hits) != ids(reference_hits(reference, spec)))
    out.append(("warm mismatch", wrong + (0 if first == second else 1), "==", 0))

    large_lines = batch_with_rejects(71, LARGE_CORPUS, LARGE_BAD)
    large_reference = parse_reference(large_lines)
    large = pipeline.build(large_lines, capacity=CAPACITY)
    large_scores = []
    for spec in make_specs(201, LARGE_QUERIES):
        large_scores.append(f1(pipeline.search(large, spec)["hits"],
                               reference_hits(large_reference, spec)))
    out.append(("tenfold overlap",
                round(sum(large_scores) / len(large_scores), 4), ">=", ACC_MIN))
    out.append(("tenfold units", large["budget"].units, "<=", LARGE_QOPS_MAX))

    memory_lines = batch_with_rejects(72, LARGE_CORPUS, LARGE_BAD)
    gc.collect()
    tracemalloc.start()
    memory_state = pipeline.build(memory_lines, capacity=CAPACITY)
    for spec in make_specs(202, 100):
        pipeline.search(memory_state, spec)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out.append(("tenfold peak", peak, "<=", LARGE_MEM_MAX))

    faulty = pipeline.build(bad_lines())
    out.append(("faulty refused", pipeline.summarize(faulty).get("rejected", -1),
                "==", BAD))

    probe = pipeline.build(make_lines(22, 80), capacity=CAPACITY)
    leaked = 0
    for spec in BAD_SPECS[:12]:
        try:
            if pipeline.search(probe, spec).get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    out.append(("invalid accepted", leaked, "==", 0))

    one = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    two = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    out.append(("same payload",
                1 if index.serialize(one["index"]) == index.serialize(two["index"]) else 0,
                "==", 1))
    out.append(("same summary", 1 if pipeline.text(one) == pipeline.text(two) else 0,
                "==", 1))
    out.append(("summary keys", len(pipeline.summarize(one)), "==", 11))
    return out


def main():
    print("%-22s %14s   %-12s %s" % ("target", "value", "threshold", "verdict"))
    failures = 0
    try:
        measured = rows()
    except Exception as exc:  # pragma: no cover - the shipped build can raise
        print("measurement failed: %r" % (exc,))
        return 1
    metrics = {}
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        metrics[name] = value
        print("%-22s %14s   %-12s %s" % (name, value, op + " " + str(limit),
                                         "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    print("METRICS " + json.dumps(metrics, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
