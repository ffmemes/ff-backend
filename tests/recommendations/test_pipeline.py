from typing import Any

import pytest

from src.recommendations.pipeline import Batch, build_batch

TEST_USER_ID = 99999


def _meme(
    meme_id: int,
    recommended_by: str = "lr_smoothed",
    meme_source_id: int | None = None,
) -> dict[str, Any]:
    meme: dict[str, Any] = {
        "id": meme_id,
        "type": "image",
        "telegram_file_id": f"file_{meme_id}",
        "caption": None,
        "recommended_by": recommended_by,
        "nlikes": 10,
    }
    if meme_source_id is not None:
        meme["meme_source_id"] = meme_source_id
    return meme


class FakeRetriever:
    def __init__(
        self,
        candidates_by_engine: dict[str, list[dict[str, Any]]],
        failing_engines: set[str] | None = None,
    ) -> None:
        self.candidates_by_engine = candidates_by_engine
        self.failing_engines = failing_engines or set()
        self.calls: list[str] = []

    async def __call__(
        self, engine: str, user_id: int, limit: int, exclude_meme_ids: list[int]
    ) -> list[dict[str, Any]]:
        self.calls.append(engine)
        if engine in self.failing_engines:
            raise RuntimeError(f"{engine} is temporarily unavailable")

        candidates = [
            candidate.copy()
            for candidate in self.candidates_by_engine.get(
                engine.removesuffix("_guarded").removesuffix("_sent_10"), []
            )
            if candidate["id"] not in exclude_meme_ids
        ]
        return candidates[:limit]


def _request(**overrides: Any) -> Batch:
    params: dict[str, Any] = {
        "user_id": TEST_USER_ID,
        "limit": 5,
        "nmemes_sent": 50,
        "nsessions": 2,
    }
    params.update(overrides)
    return Batch(**params)


def _ids(candidates: list[dict[str, Any]]) -> list[int]:
    return [candidate["id"] for candidate in candidates]


@pytest.mark.asyncio
async def test_cold_start_falls_back_when_primary_engine_is_empty():
    retriever = FakeRetriever(
        {
            "cold_start_explore": [],
            "text_light_lr_smoothed": [_meme(301), _meme(302)],
            "best_uploaded_memes": [_meme(401, "best_uploaded_memes")],
        }
    )

    batch = _request(nmemes_sent=3, nsessions=1)
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [301, 302]
    assert batch.runs == [("cold_start_explore_guarded", 0), ("text_light_lr_smoothed_sent_10", 2)]


@pytest.mark.asyncio
async def test_fallback_diagnostics_record_engine_that_supplied_candidates():
    retriever = FakeRetriever(
        {
            "cold_start_explore": [],
            "text_light_lr_smoothed": [],
            "best_uploaded_memes": [_meme(401, "best_uploaded_memes")],
        }
    )

    batch = _request(nmemes_sent=3, nsessions=1)
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [401]
    assert retriever.calls == [
        "cold_start_explore_guarded",
        "text_light_lr_smoothed_sent_10",
        "best_uploaded_memes",
    ]
    assert batch.fallback == "best_uploaded_memes"


@pytest.mark.asyncio
async def test_cold_start_guardrails_apply_to_true_new_positions_2_to_10():
    retriever = FakeRetriever(
        {
            "cold_start_explore": [_meme(101, "cold_start_explore_guarded")],
            "text_light_lr_smoothed": [_meme(301, "text_light_lr_smoothed")],
        }
    )

    batch = _request(
        limit=1,
        nmemes_sent=1,
        nsessions=1,
    )
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [101]
    assert retriever.calls[0] == "cold_start_explore_guarded"


@pytest.mark.asyncio
async def test_cold_start_guardrails_keep_first_position_control_in_mixed_batch():
    retriever = FakeRetriever(
        {
            "cold_start_explore": [
                _meme(101, "cold_start_explore"),
                _meme(102, "cold_start_explore_guarded"),
            ]
        }
    )

    batch = _request(
        nmemes_sent=0,
        nsessions=1,
    )
    selected = await build_batch(batch, retriever)

    assert retriever.calls[:2] == ["cold_start_explore", "cold_start_explore_guarded"]
    assert _ids(selected) == [101, 102]


@pytest.mark.asyncio
async def test_cold_start_guardrails_preserve_existing_fallbacks():
    retriever = FakeRetriever(
        {
            "cold_start_adapt": [],
            "text_light_lr_smoothed": [_meme(301, "text_light_lr_smoothed")],
            "best_uploaded_memes": [_meme(401, "best_uploaded_memes")],
        }
    )

    batch = _request(
        nmemes_sent=8,
        nsessions=1,
    )
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [301]
    assert retriever.calls == [
        "cold_start_adapt_guarded",
        "text_light_lr_smoothed_sent_10",
    ]
    assert batch.fallback == "text_light_lr_smoothed_sent_10"


@pytest.mark.asyncio
async def test_cold_start_guardrails_use_queued_items_for_true_new_positions():
    retriever = FakeRetriever(
        {
            "cold_start_adapt": [
                _meme(101, "cold_start_adapt"),
                _meme(102, "cold_start_adapt"),
            ]
        }
    )

    batch = _request(
        nmemes_sent=7,
        nsessions=1,
        queue=[_meme(i) for i in range(901, 909)],
    )
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [101, 102]
    assert retriever.calls == ["cold_start_adapt"]


@pytest.mark.asyncio
async def test_partial_cold_start_guarded_segment_falls_back_before_unguarded_tail():
    retriever = FakeRetriever(
        {
            "cold_start_explore": [
                _meme(101, "cold_start_explore"),
                _meme(102, "cold_start_explore_guarded"),
                _meme(103, "cold_start_explore_guarded"),
                _meme(104, "cold_start_explore_guarded"),
                _meme(105, "cold_start_explore_guarded"),
            ],
            "text_light_lr_smoothed": [
                _meme(301, "text_light_lr_smoothed"),
                _meme(302, "text_light_lr_smoothed"),
            ],
        }
    )

    batch = _request(
        limit=12,
        nmemes_sent=0,
        nsessions=1,
    )
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [101, 102, 103, 104, 105, 301, 302]
    assert retriever.calls == [
        "cold_start_explore",
        "cold_start_explore_guarded",
        "text_light_lr_smoothed_sent_10",
    ]
    assert batch.fallback == "text_light_lr_smoothed_sent_10"


@pytest.mark.asyncio
async def test_cold_start_top_up_repeats_neither_memes_nor_sources_of_the_batch():
    retriever = FakeRetriever(
        {
            "cold_start_adapt": [_meme(101, "cold_start_adapt_guarded", 1)],
            "text_light_lr_smoothed": [
                _meme(meme_id, "text_light_lr_smoothed", source)
                for meme_id, source in [(101, 1), (301, 1), (302, 2), (303, 3), (304, 4)]
            ],
        }
    )

    batch = _request(limit=4, nmemes_sent=6, nsessions=1)
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [101, 302, 303, 304]


@pytest.mark.asyncio
async def test_cold_start_guardrails_do_not_apply_to_dormant_or_mature_users():
    dormant_retriever = FakeRetriever(
        {
            "lr_smoothed": [_meme(101, "lr_smoothed")],
            "recently_liked": [_meme(102, "recently_liked")],
        }
    )

    selected = await build_batch(
        _request(
            nmemes_sent=8,
            nsessions=3,
        ),
        dormant_retriever,
    )

    assert _ids(selected) == [101, 102]
    assert not any("cold_start" in engine for engine in dormant_retriever.calls)

    mature_retriever = FakeRetriever(
        {
            "lr_smoothed": [_meme(201, "lr_smoothed")],
            "recently_liked": [_meme(202, "recently_liked")],
        }
    )

    selected = await build_batch(
        _request(
            nmemes_sent=50,
            nsessions=5,
        ),
        mature_retriever,
    )

    assert _ids(selected) == [201, 202]
    assert not any("cold_start" in engine for engine in mature_retriever.calls)


@pytest.mark.asyncio
async def test_blend_engine_failure_is_recorded_but_other_engines_continue():
    retriever = FakeRetriever(
        {
            "lr_smoothed": [_meme(101, "lr_smoothed")],
            "recently_liked": [_meme(102, "recently_liked")],
            "goat": [_meme(103, "goat")],
        },
        failing_engines={"goat"},
    )

    batch = _request(nmemes_sent=50)
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [101, 102]
    assert [run for run in batch.runs if isinstance(run[1], str)] == [("goat", "RuntimeError")]


@pytest.mark.asyncio
async def test_moderator_low_sent_candidates_are_prepended():
    retriever = FakeRetriever(
        {
            "low_sent_pool": [_meme(901, "low_sent_pool"), _meme(902, "low_sent_pool")],
            "lr_smoothed": [_meme(101, "lr_smoothed")],
            "recently_liked": [_meme(102, "recently_liked")],
        }
    )

    batch = _request(limit=4, user_type="moderator", nmemes_sent=200)
    selected = await build_batch(batch, retriever)

    assert _ids(selected) == [901, 902, 101, 102]


def _run(engine: str, sources: list[int], start_id: int = 1) -> list[dict[str, Any]]:
    return [_meme(start_id + i, engine, source) for i, source in enumerate(sources)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("overrides", "engines", "low_sent"),
    [
        ({"nmemes_sent": 200}, {"lr_smoothed": [1] * 5, "goat": [2, 3, 4, 9]}, []),
        # one source fills the top of every engine: needs more candidates than the batch size
        ({"nmemes_sent": 200}, {"lr_smoothed": [1] * 7 + [2, 3, 4, 9]}, []),
        (
            {"nmemes_sent": 8, "nsessions": 1},
            {"cold_start_adapt": [1, 1, 1, 1, 1, 2, 3, 4, 9]},
            [],
        ),
        (
            {"nmemes_sent": 200, "user_type": "moderator"},
            {"lr_smoothed": [1] * 5, "goat": [2, 3, 4, 9]},
            [5, 5, 5, 5, 6, 7, 8],
        ),
        (  # only a fallback engine has memes
            {"nmemes_sent": 2, "nsessions": 1},
            {"text_light_lr_smoothed": [1, 1, 1, 1, 1, 2, 3, 4, 9]},
            [],
        ),
    ],
)
async def test_batch_never_repeats_a_source_within_three_memes(overrides, engines, low_sent):
    retriever = FakeRetriever(
        {
            engine: _run(engine, sources, start_id=100 * n)
            for n, (engine, sources) in enumerate(engines.items(), start=1)
        }
        | {"low_sent_pool": _run("low_sent_pool", low_sent, start_id=900)}
    )

    batch = _request(queue=_run("lr_smoothed", [2, 3, 1]), **overrides)
    selected = await build_batch(batch, retriever)

    shown = [2, 3, 1] + [item["meme_source_id"] for item in selected]
    assert len(selected) == 5
    assert all(source not in shown[max(0, i - 3) : i] for i, source in enumerate(shown)), shown


@pytest.mark.asyncio
async def test_moderator_regular_memes_avoid_the_sources_of_the_pool_before_them():
    retriever = FakeRetriever(
        {
            "low_sent_pool": _run("low_sent_pool", [13, 12, 11], start_id=900),
            "lr_smoothed": _run("lr_smoothed", [11, 12, 13]),
            "goat": _run("goat", [21, 22, 23], start_id=100),
        }
    )

    batch = _request(limit=6, user_type="moderator", nmemes_sent=200)
    selected = await build_batch(batch, retriever)

    sources = [m["meme_source_id"] for m in selected]
    assert len(sources) == 6
    assert all(len(set(sources[i : i + 4])) == 4 for i in range(3)), sources


@pytest.mark.asyncio
async def test_last_resort_is_spaced():
    retriever = FakeRetriever({"last_resort": _run("last_resort", [1, 1, 1, 2, 3, 4])})

    batch = _request(limit=4, user_type="moderator", nmemes_sent=200)
    selected = await build_batch(batch, retriever)

    assert [m["meme_source_id"] for m in selected] == [1, 2, 3, 4]
    assert retriever.calls[-1] == "last_resort"
