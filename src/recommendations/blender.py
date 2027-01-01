import random
from collections import deque
from collections.abc import Mapping, Sequence

from src.redis import QueuedMeme

EPS = 1e-6
SOURCE_GAP = 3


def blend(
    candidates_dict: Mapping[str, Sequence[QueuedMeme]],
    weights_dict: Mapping[str, float],
    fixed_pos: Mapping[int, str] | None = None,
    limit: int = 0,
    random_seed: int | None = None,
) -> list[QueuedMeme]:
    """Take the next meme of a random engine, by weight; `fixed_pos` names the engine instead.

    A limit of 0 takes everything.
    """
    rng = random.Random(random_seed)
    queues = {engine: deque(candidates) for engine, candidates in candidates_dict.items()}
    seen: set[int] = set()
    result: list[QueuedMeme] = []
    for position in range(limit or sum(map(len, queues.values()))):
        for queue in queues.values():
            while queue and queue[0]["id"] in seen:
                queue.popleft()
        engines = [engine for engine, queue in queues.items() if queue]
        if not engines:
            break
        engine = (fixed_pos or {}).get(position)
        if engine not in engines:
            engine = rng.choices(engines, [weights_dict[name] + EPS for name in engines])[0]
        result.append(queues[engine].popleft())
        seen.add(result[-1]["id"])
    return result


def space_by_source(
    candidates: Sequence[QueuedMeme], tail_sources: Sequence[int | None], limit: int
) -> list[QueuedMeme]:
    """Take the first `limit` candidates, skipping sources of the previous SOURCE_GAP memes.

    When only recent sources are left, the one shown longest ago wins: the batch is never shorter.
    """
    pool = list(candidates)
    sources = list(tail_sources)
    result: list[QueuedMeme] = []
    while pool and len(result) < limit:
        recent = {source: i for i, source in enumerate(sources[-SOURCE_GAP:])}
        recent.pop(None, None)
        next_up = min(pool, key=lambda meme: recent.get(meme.get("meme_source_id"), -1))
        pool.remove(next_up)
        result.append(next_up)
        sources.append(next_up.get("meme_source_id"))
    return result
