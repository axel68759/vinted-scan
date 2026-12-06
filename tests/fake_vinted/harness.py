"""Lance le faux Vinted (thread uvicorn) et des faux proxies (boucle courante) pour les tests."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
import uvicorn

from tests.fake_vinted.proxy import handle
from tests.fake_vinted.server import Fake, create_app


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@dataclass
class Harness:
    url: str
    fake: Any  # Fake du faux Vinted ou du faux leboncoin
    proxies: dict[str, str]  # nom -> URL du proxy

    def admin(self, path: str, **body: object) -> None:
        httpx.post(self.url + path, json=body, timeout=5).raise_for_status()


@asynccontextmanager
async def fake_vinted(
    proxy_names: tuple[str, ...] = (), initial: int = 3000, rate: float = 0
) -> AsyncIterator[Harness]:
    fake = Fake(initial=initial, rate=rate)
    async with fake_server(create_app(fake), fake, proxy_names) as h:
        yield h


@asynccontextmanager
async def fake_server(
    app: Any, fake: Any, proxy_names: tuple[str, ...] = ()
) -> AsyncIterator[Harness]:
    """Un faux serveur (Vinted ou leboncoin) dans un thread, et ses faux proxies nommés."""
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("faux serveur pas démarré")
        await asyncio.sleep(0.05)
    client = httpx.AsyncClient(timeout=30)
    servers = []
    proxies: dict[str, str] = {}
    for name in proxy_names:
        pport = free_port()

        def factory(n: str = name):  # type: ignore[no-untyped-def]
            return lambda r, w: handle(n, r, w, client)

        servers.append(await asyncio.start_server(factory(), "127.0.0.1", pport))
        proxies[name] = f"http://user:pw-{name}@127.0.0.1:{pport}"
    try:
        yield Harness(url=f"http://127.0.0.1:{port}", fake=fake, proxies=proxies)
    finally:
        for s in servers:
            s.close()
        await client.aclose()
        server.should_exit = True
        thread.join(5)
