"""Lance le faux leboncoin et des faux proxies pour les tests (voir tests/fake_vinted)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from tests.fake_leboncoin.server import Fake, create_app
from tests.fake_vinted.harness import Harness, fake_server


@asynccontextmanager
async def fake_leboncoin(
    proxy_names: tuple[str, ...] = (), initial: int = 3000, rate: float = 0
) -> AsyncIterator[Harness]:
    fake = Fake(initial=initial, rate=rate)
    async with fake_server(create_app(fake), fake, proxy_names) as h:
        yield h
