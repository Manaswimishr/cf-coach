"""Application settings, read from environment variables or the .env file in the repo root."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432

    # The visualizer: a switch to turn it off, and the address of the program that runs the code.
    visualizer_enabled: bool = True
    runner_url: str = "http://127.0.0.1:8001"

    # The address in the browser, without a slash at the end. Google and GitHub know it too.
    app_url: str = "http://localhost:5173"
    # Empty means that this provider is not set up. SecretStr hides the value in logs and errors.
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    github_client_id: str = ""
    github_client_secret: SecretStr = SecretStr("")
    codeforces_client_id: str = ""  # only for proving a handle, not for signing in
    codeforces_client_secret: SecretStr = SecretStr("")

    def oauth_credentials(self, provider: str) -> tuple[str, str] | None:
        """Client id and secret of "google", "github" or "codeforces", or None if they are not set up."""
        client_id = getattr(self, f"{provider}_client_id")
        secret = getattr(self, f"{provider}_client_secret").get_secret_value()
        return (client_id, secret) if client_id and secret else None

    @property
    def database_url(self) -> URL:
        # URL.create escapes special characters in the password for us.
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
