"""Plateformes scrapées. `make_source` choisit celle du processus (`VSCAN_PLATFORM`)."""

from __future__ import annotations

from vscan.config import Settings
from vscan.sources.base import Source


def make_source(settings: Settings) -> Source:
    from vscan.sources.vinted import VintedSource

    return VintedSource(settings)
