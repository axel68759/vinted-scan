"""Faux proxies HTTP : chaque port est un « proxy » nommé qui relaie vers la cible
en ajoutant `X-Fake-Proxy: <nom>`, pour que le faux Vinted puisse bloquer un proxy précis.

Seules les requêtes en forme absolue (`GET http://hote/chemin HTTP/1.1`) sont gérées :
c'est ce que fait curl pour une cible http:// derrière un proxy HTTP.

Usage : python -m tests.fake_vinted.proxy 9001:p1 9002:p2 9003:p3
"""

from __future__ import annotations

import asyncio
import sys
from urllib.parse import urlsplit

import httpx

HOP = {"proxy-connection", "connection", "keep-alive", "transfer-encoding", "proxy-authorization"}


async def handle(
    name: str, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, client: httpx.AsyncClient
) -> None:
    try:
        while True:
            line = await reader.readline()
            if not line:
                return
            method, target, _ = line.decode("latin-1").rstrip("\r\n").split(" ", 2)
            headers: list[tuple[str, str]] = []
            length = 0
            while True:
                h = (await reader.readline()).decode("latin-1").rstrip("\r\n")
                if not h:
                    break
                k, v = h.split(":", 1)
                headers.append((k.strip(), v.strip()))
                if k.strip().lower() == "content-length":
                    length = int(v)
            body = await reader.readexactly(length) if length else b""
            if method == "CONNECT" or not urlsplit(target).scheme:
                writer.write(b"HTTP/1.1 501 Not Implemented\r\ncontent-length: 0\r\n\r\n")
                await writer.drain()
                return
            fwd = [(k, v) for k, v in headers if k.lower() not in HOP | {"host"}]
            fwd.append(("X-Fake-Proxy", name))
            try:
                resp = await client.request(method, target, headers=fwd, content=body)
                status, rbody, rheaders = resp.status_code, resp.content, resp.headers.multi_items()
            except httpx.HTTPError:
                status, rbody, rheaders = 502, b"", []
            out = [f"HTTP/1.1 {status} X\r\n".encode()]
            for k, v in rheaders:
                if k.lower() in HOP | {"content-length", "content-encoding"}:
                    continue
                out.append(f"{k}: {v}\r\n".encode("latin-1"))
            out.append(f"content-length: {len(rbody)}\r\n\r\n".encode())
            writer.write(b"".join(out) + rbody)
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError, ValueError):
        return
    finally:
        writer.close()


async def serve(specs: list[str], host: str = "0.0.0.0") -> None:
    client = httpx.AsyncClient(timeout=30)
    servers = []
    for spec in specs:
        port, name = spec.split(":")

        def factory(n: str = name):  # type: ignore[no-untyped-def]
            return lambda r, w: handle(n, r, w, client)

        servers.append(await asyncio.start_server(factory(), host, int(port)))
        print(f"faux proxy {name} sur {host}:{port}", flush=True)
    await asyncio.gather(*(s.serve_forever() for s in servers))


if __name__ == "__main__":
    asyncio.run(serve(sys.argv[1:]))
