from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from vscan.api.main import create_app
from vscan.config import Settings


def test_spa_fallback_but_api_404(tmp_path: Path, db_dsn: str) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>spa</html>")
    s = Settings(web_dist=str(tmp_path), database_url=SecretStr(db_dsn))
    with TestClient(create_app(s)) as c:
        assert c.get("/healthz").json() == {"status": "ok"}
        assert "spa" in c.get("/market/whatever").text
        assert c.get("/api/does-not-exist").status_code == 404
        assert c.get("/../../etc/passwd").status_code in (200, 404)
        assert "root:" not in c.get("/..%2f..%2fetc/passwd").text
