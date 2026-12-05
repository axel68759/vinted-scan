"""Nettoyage du texte venu de l'extérieur avant Postgres (`text` et `jsonb`)."""

from __future__ import annotations


def clean_text(text: str) -> str:
    """Sans caractère nul ni surrogate isolé : Postgres refuserait la valeur et tout son lot."""
    return text.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")
