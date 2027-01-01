import random

import pytest

from src.recommendations.blender import blend, space_by_source


def test_blender_few_candidates():
    candidates_dict = {
        "engine_1": [
            {"id": 1},
            {"id": 2},
        ],
        "engine_2": [
            {"id": 3},
            {"id": 4},
        ],
    }
    weights_dict = {
        "engine_1": 1,
        "engine_2": 1,
    }

    res = blend(candidates_dict, weights_dict, None, 10)
    assert len(res) == 4


def test_blender_item_intersection_and_zero_weight():
    candidates_dict = {
        "engine_1": [
            {"id": 1},
            {"id": 2},
            {"id": 3},
        ],
        "engine_2": [
            {"id": 3},
            {"id": 4},
        ],
    }
    weights_dict = {
        "engine_1": 1,
        "engine_2": 0,
    }

    res = blend(candidates_dict, weights_dict, None, 10)
    assert len(res) == 4
    assert res[0]["id"] == 1
    assert res[1]["id"] == 2
    assert res[2]["id"] == 3
    assert res[3]["id"] == 4


def test_blender_stats_test():
    candidates_dict = {
        "engine_1": [
            {"id": 1},
            {"id": 2},
        ],
        "engine_2": [
            {"id": 3},
            {"id": 4},
        ],
    }
    weights_dict = {
        "engine_1": 1,
        "engine_2": 3,
    }

    engine_1_cnt = 0
    n_iter = 10000
    for i in range(n_iter):
        random.seed(i + 10000)
        res = blend(candidates_dict, weights_dict, None, 10)
        if res[0]["id"] == 1:
            engine_1_cnt += 1
    assert abs(engine_1_cnt / n_iter - 0.25) < 0.01


def test_blender_fixed_pos():
    candidates_dict = {
        "engine_1": [
            {"id": 1},
            {"id": 2},
        ],
        "engine_2": [
            {"id": 3},
            {"id": 4},
        ],
    }
    weights_dict = {
        "engine_1": 0,
        "engine_2": 1,
    }

    res = blend(candidates_dict, weights_dict, first="engine_1", limit=10)
    assert res[0]["id"] == 1


def test_blender_limit():
    candidates_dict = {
        "engine_1": [
            {"id": 1},
            {"id": 2},
        ],
        "engine_2": [
            {"id": 3},
            {"id": 4},
        ],
    }
    weights_dict = {
        "engine_1": 1,
        "engine_2": 1,
    }

    res = blend(candidates_dict, weights_dict, None, limit=2)
    assert len(res) == 2


def test_blender_skips_duplicate_heads_without_mutating_inputs():
    candidates_dict = {
        "engine_1": [
            {"id": 1},
            {"id": 2},
        ],
        "engine_2": [
            {"id": 1},
            {"id": 3},
        ],
    }
    weights_dict = {
        "engine_1": 0,
        "engine_2": 1,
    }

    res = blend(
        candidates_dict,
        weights_dict,
        first="engine_1",
        limit=10,
    )

    assert [item["id"] for item in res] == [1, 3, 2]
    assert [item["id"] for item in candidates_dict["engine_2"]] == [1, 3]


def _sources(sources, tail=(), limit=None):
    candidates = [{"id": i, "meme_source_id": source} for i, source in enumerate(sources)]
    ahead = [{"meme_source_id": source} for source in tail]
    spaced = space_by_source(candidates, ahead, len(candidates) if limit is None else limit)
    return [item["meme_source_id"] for item in spaced], [item["id"] for item in spaced]


@pytest.mark.parametrize(
    ("sources", "tail", "limit", "expected"),
    [
        # nothing to fix: the order stays
        ([1, 2, 3, 4], (), None, [1, 2, 3, 4]),
        # a repeat waits for three other sources, then goes first
        ([1, 1, 2, 3, 4, 5], (), None, [1, 2, 3, 4, 1, 5]),
        # memes already in the queue count
        ([7, 8, 1, 2], (8, 9, 7), None, [1, 8, 2, 7]),
        # one source only: same length, same order
        ([1, 1, 1], (1,), None, [1, 1, 1]),
        # two sources alternate
        ([1, 1, 1, 2, 2], (), None, [1, 2, 1, 2, 1]),
        # unknown source never waits
        ([None, None, 1, 1], (None,), None, [None, None, 1, 1]),
        # spare candidates are used only to replace repeats
        ([1, 1, 1, 2, 3], (), 3, [1, 2, 3]),
    ],
)
def test_space_by_source(sources, tail, limit, expected):
    spaced, ids = _sources(sources, tail, limit)
    assert spaced == expected
    assert len(set(ids)) == len(ids)
