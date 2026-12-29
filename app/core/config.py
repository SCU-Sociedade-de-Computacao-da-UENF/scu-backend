from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    content_repository: str = "SCU-Sociedade-de-Computacao-da-UENF/scu-content"
    content_branch: str = "main"
    # When set, content is read from this directory instead of GitHub.
    content_local_path: Path | None = None
    # How often (in seconds) an instance checks GitHub for content it was not notified about.
    content_refresh_seconds: int = 300

    # Optional for public repositories, but raises GitHub's rate limit.
    github_token: SecretStr | None = None
    # Required for the webhook endpoint to accept requests.
    github_webhook_secret: SecretStr | None = None

    # Placeholders: {repository}, {sha}.
    asset_url_template: str = "https://raw.githubusercontent.com/{repository}/{sha}"

    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
