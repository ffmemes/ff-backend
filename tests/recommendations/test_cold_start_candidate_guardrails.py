import pytest

from src.recommendations.candidates import COLD_START_GUARDRAIL_SOURCE_URLS, ENGINES


@pytest.mark.parametrize("engine", ["cold_start_explore", "cold_start_adapt"])
def test_guarded_engine_leaves_out_weak_sources_under_its_own_name(engine):
    guarded, control = ENGINES[f"{engine}_guarded"], ENGINES[engine]
    assert f"'{engine}_guarded' AS recommended_by" in guarded
    assert f"'{engine}' AS recommended_by" in control
    for url in COLD_START_GUARDRAIL_SOURCE_URLS:
        assert url in guarded
        assert url not in control
