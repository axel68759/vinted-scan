"""Plateformes scrapées. `make_source` choisit celle du processus (`VSCAN_PLATFORM`)."""

from __future__ import annotations

from vscan.config import Settings
from vscan.sources.base import Source


def make_source(settings: Settings) -> Source:
    if settings.platform == "vinted":
        from vscan.sources.vinted import VintedSource

        return VintedSource(settings)
    from vscan.sources.leboncoin import LeboncoinSource

    return LeboncoinSource(settings)
