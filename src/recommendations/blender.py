import random
from collections import deque
from collections.abc import Mapping, Sequence

from src.redis import QueuedMeme

EPS = 1e-6
SOURCE_GAP = 3


def blend(
    candidates: Mapping[str, Sequence[QueuedMeme]],
    weights: Mapping[str, float],
    first: str | None,
    limit: int,
) -> list[QueuedMeme]:
    """Take the next meme of a random engine, by weight; the first one comes from `first`."""
    queues = {engine: deque(found) for engine, found in candidates.items()}
    seen: set[int] = set()
    result: list[QueuedMeme] = []
    while len(result) < limit:
        for queue in queues.values():
            while queue and queue[0]["id"] in seen:
                queue.popleft()
        engines = [engine for engine, queue in queues.items() if queue]
        if not engines:
            break
        engine = first
        if result or engine not in engines:
            [engine] = random.choices(engines, [weights[name] + EPS for name in engines])
        result.append(queues[engine].popleft())
        seen.add(result[-1]["id"])
    return result


def space_by_source(
    candidates: Sequence[QueuedMeme], ahead: Sequence[QueuedMeme], limit: int
) -> list[QueuedMeme]:
    """Take the first `limit` candidates, skipping sources of the previous SOURCE_GAP memes.

    When only recent sources are left, the one shown longest ago wins: the batch is never shorter.
    """
    pool = list(candidates)
    sources = [meme.get("meme_source_id") for meme in ahead]
    result: list[QueuedMeme] = []
    while pool and len(result) < limit:
        recent = {source: i for i, source in enumerate(sources[-SOURCE_GAP:])}
        recent.pop(None, None)
        next_up = min(pool, key=lambda meme: recent.get(meme.get("meme_source_id"), -1))
        pool.remove(next_up)
        result.append(next_up)
        sources.append(next_up.get("meme_source_id"))
    return result
