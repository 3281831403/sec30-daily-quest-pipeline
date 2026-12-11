"""Daily quest chain claims.

Targets:
  accuracy      overlap against an independent reading, positions exact
  latency       question units, warm re-asks nearly free, tenfold scale
  payload       serialized bytes, round trip, stability
  intake        units for the base batch, no work for refused lines
  consistency   store, index and the reference agree at every capacity;
                a returned list belongs to its caller
  robustness    broken lines and malformed questions refused, no trace
  determinism   two runs over one batch render identical bytes and text
  observability the summary carries every documented column
"""

from __future__ import annotations

import json
import random
import re

from questlog import pipeline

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



def test_batch_reports_clean_and_broken_lines():
    lines = make_lines(11, 46) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 46
    assert report["rejected"] == BAD
    assert report["entries"] == 46
    assert sum(report["reject_reasons"].values()) == BAD


def test_hit_shape_and_ranking():
    lines = make_lines(12, 120)
    reference = parse_reference(lines)
    state = pipeline.build(lines)
    spec = spec_at(BUCKETS[0], FLOORS[0], 5)
    answer = pipeline.search(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    want = reference_hits(reference, spec)
    assert isinstance(hits, list)
    assert hits
    assert len(hits) <= 5
    for hit in hits:
        assert set(hit) == set(FIELDS)
        assert isinstance(hit["id"], int) and not isinstance(hit["id"], bool)
        assert hit["player"] == BUCKETS[0]
    assert [sort_key(hit) for hit in hits] == [sort_key(hit) for hit in want]


def test_bound_narrows_the_bucket():
    lines = make_lines(13, 160)
    reference = parse_reference(lines)
    state = pipeline.build(lines)
    spec = spec_at(BUCKETS[1], FLOORS[2], 8)
    got = [hit["id"] for hit in pipeline.search(state, spec)["hits"]]
    want = [hit["id"] for hit in reference_hits(reference, spec)]
    assert got == want
    assert all(hit["reward"] >= FLOORS[2]
               for hit in pipeline.search(state, spec)["hits"])


def test_broken_lines_stay_out_of_the_payload():
    good = make_lines(14, 24)
    lines = good[:12] + bad_lines() + good[12:]
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 24
    assert report["rejected"] == BAD
    assert report["entries"] == 24


def test_summary_column_set():
    lines = make_lines(15, 40)
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "1"
    assert report["accepted"] == 40
    assert isinstance(report["top_tiers"], list)
    assert len(report["top_tiers"]) <= 3
    rendered = pipeline.text(state)
    assert json.loads(rendered)["accepted"] == 40
