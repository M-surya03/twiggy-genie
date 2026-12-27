import pytest
from fastapi.testclient import TestClient

from twiggy.settings import Settings, normalize_database_url


def test_normalize_database_url_adds_sslmode_for_remote_hosts() -> None:
    remote = "postgres://user:pass@db.render.com:5432/twiggy"
    normalized = normalize_database_url(remote)
    assert normalized.startswith("postgresql+psycopg://")
    assert "sslmode=require" in normalized

    # Preserves explicit sslmode
    explicit = "postgresql://user:pass@db.render.com:5432/twiggy?sslmode=verify-full"
    assert normalize_database_url(explicit).endswith("sslmode=verify-full")

    # Does not force SSL on localhost
    local = "postgresql+psycopg://user:pass@localhost:5432/twiggy"
    assert "sslmode=" not in normalize_database_url(local)

    loopback = "postgresql+psycopg://user:pass@127.0.0.1:5432/twiggy"
    assert "sslmode=" not in normalize_database_url(loopback)


def test_settings_reads_port_and_cors_origins_and_blocks_prod_wildcard(
    monkeypatch,
) -> None:
    monkeypatch.setenv("PORT", "9090")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com, https://admin.example.com")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@remote.db:5432/twiggy")

    cfg = Settings()
    assert cfg.port == 9090
    assert cfg.mcp_endpoint == "http://127.0.0.1:9090/mcp"
    assert cfg.cors_origins_list == [
        "https://app.example.com",
        "https://admin.example.com",
    ]
    assert "sslmode=require" in cfg.database_url

    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(ValueError, match="Wildcard CORS"):
        _ = Settings().cors_origins_list


def test_health_endpoint_checks_database(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
