from __future__ import annotations

from urllib.parse import unquote, urlsplit

from hypothesis import given
from hypothesis import strategies as st
from pydantic import SecretStr

from vscan.config import Settings


@given(st.text(min_size=1, max_size=40).filter(lambda s: "\x00" not in s))
def test_dsn_roundtrips_any_password(pwd: str) -> None:
    s = Settings(db_host="db", db_password=SecretStr(pwd), database_url=None)
    parts = urlsplit(s.dsn())
    assert parts.hostname == "db" and parts.port == 5432
    assert unquote(parts.password or "") == pwd and parts.path == "/vscan"


def test_empty_database_url_falls_back_to_parts() -> None:
    s = Settings(database_url=SecretStr(""), db_host="db", db_password=SecretStr("x/y"))
    assert s.dsn() == "postgresql://vscan:x%2Fy@db:5432/vscan"
