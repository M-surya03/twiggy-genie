from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def normalize_database_url(url: str) -> str:
    """Normalize Postgres URLs and add sslmode=require for non-local hosts."""
    trimmed = url.strip()
    if not trimmed:
        return trimmed
    if trimmed.startswith("postgres://"):
        trimmed = "postgresql+psycopg://" + trimmed[len("postgres://") :]
    elif trimmed.startswith("postgresql://"):
        trimmed = "postgresql+psycopg://" + trimmed[len("postgresql://") :]

    parts = urlsplit(trimmed)
    if not parts.scheme.startswith("postgresql"):
        return trimmed
    host = (parts.hostname or "").casefold()
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    has_sslmode = any(key.casefold() == "sslmode" for key, _ in query_pairs)
    if host and host not in _LOCAL_HOSTS and not has_sslmode:
        query_pairs.append(("sslmode", "require"))
        return urlunsplit(parts._replace(query=urlencode(query_pairs)))
    return trimmed


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    port: int = 8000
    app_env: str = "development"
    groq_api_key: SecretStr | None = None
    mcp_endpoint: str = ""
    enable_eval_endpoint: bool = False
    cors_allowed_origins: str = Field(
        default=(
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:4173,http://127.0.0.1:4173"
        ),
        validation_alias=AliasChoices("CORS_ORIGINS", "CORS_ALLOWED_ORIGINS"),
    )

    @field_validator("database_url")
    @classmethod
    def _ensure_ssl_for_remote_db(cls, value: str) -> str:
        return normalize_database_url(value)

    def model_post_init(self, __context: object) -> None:
        if not self.mcp_endpoint.strip():
            self.mcp_endpoint = f"http://127.0.0.1:{self.port}/mcp"

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [
            origin.strip().rstrip("/")
            for origin in self.cors_allowed_origins.split(",")
            if origin.strip()
        ]
        if self.app_env.casefold() == "production" and any("*" in o for o in origins):
            raise ValueError("Wildcard CORS origins are not allowed in production.")
        return origins


settings = Settings()
