import time

import pytest

from src.mimir.embeddings import embed

pytestmark = pytest.mark.integration


async def test_embed_returns_float_list():  # L-01
    result = await embed("hello")
    assert isinstance(result, list)
    assert len(result) > 0
    assert all(isinstance(x, float) for x in result)


async def test_embed_determinism():  # L-02
    v1 = await embed("hello")
    v2 = await embed("hello")
    assert len(v1) == len(v2)
    assert all(abs(a - b) < 1e-6 for a, b in zip(v1, v2))


async def test_embed_non_trivial():  # L-03
    v1 = await embed("hello")
    v2 = await embed("goodbye")
    assert v1 != v2


async def test_embed_latency():  # L-04 — first run may be slow (model weight download)
    start = time.time()
    await embed("hello")
    elapsed = time.time() - start
    assert elapsed < 5.0
