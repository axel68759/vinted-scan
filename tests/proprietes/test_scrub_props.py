from __future__ import annotations

import json

from hypothesis import given
from hypothesis import strategies as st

from vscan.logs import scrub

safe = st.text(alphabet=st.characters(categories=["L", "N"]), min_size=1, max_size=12)
userinfo = st.text(
    alphabet=st.characters(
        blacklist_characters=" \t\n\r", blacklist_categories=["Cs", "Cc", "Zs", "Zl", "Zp"]
    ),
    min_size=1,
    max_size=20,
)


@given(safe, safe, safe, st.integers(1, 65535))
def test_scrub_removes_credentials(user: str, pwd: str, host: str, port: int) -> None:
    url = f"http://{user}:{pwd}@{host}.example:{port}/x"
    out = scrub({"proxy": url, "nested": [url]})
    assert f"{user}:{pwd}@" not in json.dumps(out)
    assert out["proxy"] == f"http://***@{host}.example:{port}/x"


@given(userinfo, userinfo, safe)
def test_scrub_hides_any_userinfo(user: str, pwd: str, host: str) -> None:
    url = f"http://{user}:{pwd}@{host}.example:8000"
    out = scrub(f"erreur sur {url} : timeout")
    assert out.endswith(f"http://***@{host}.example:8000 : timeout")


def test_scrub_exceptions_and_registered_secrets() -> None:
    from vscan.logs import register_secrets

    register_secrets(["tok3n-secret"])
    out = scrub({"err": ValueError("proxy http://u:p@h:1 refusé tok3n-secret"), "n": 3})
    assert out == {"err": "proxy http://***@h:1 refusé ***", "n": 3}


def test_registered_secrets_case_insensitive() -> None:
    from vscan.logs import register_secrets

    register_secrets(["Gate.Fournisseur.NET"])
    assert scrub("Could not resolve proxy: gate.fournisseur.net") == "Could not resolve proxy: ***"
