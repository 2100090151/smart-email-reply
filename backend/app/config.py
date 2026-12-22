"""All settings come from environment variables or the .env file in the project root."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")  # the AI libraries read their keys from the environment


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    public_url: str = "http://localhost:8000"
    data_dir: Path = ROOT / "data"
    database_url: str = ""  # empty = SQLite file in data_dir
    secret_key: str = ""  # empty = generated once and stored in data_dir
    demo_mode: bool = False
    contact_email: str = ""  # shown on the public privacy page

    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_tenant: str = "common"

    llm_model: str = ""  # "provider:model"; empty = rule-based demo writer
    embedding_model: str = ""  # "provider:model"; empty = keyword search only

    ai_only_for: str = ""  # comma-separated sign-in emails that get the AI model; empty = everyone
    ai_effort: str = "low"  # Claude only: low | medium | high. Higher thinks longer and costs more
    daily_drafts_per_user: int = 50  # protects your AI bill; 0 = no limit

    run_worker: bool = True
    poll_seconds: int = 60
    lookback_days: int = 2
    max_emails_per_sync: int = 25
    worker_threads: int = 3

    def prepare(self) -> "Settings":
        if self.ai_only_for.strip():
            self.embedding_model = ""  # embeddings would send every user's documents to the provider
        if "localhost" in self.public_url:  # Render tells the app its own address
            self.public_url = os.environ.get("RENDER_EXTERNAL_URL") or self.public_url
        self.public_url = self.public_url.rstrip("/")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.database_url:
            self.database_url = f"sqlite:///{self.data_dir / 'app.db'}"
        if self.database_url.startswith("postgresql://"):
            self.database_url = self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        if not self.secret_key:
            key_file = self.data_dir / "secret.key"
            if not key_file.exists():
                key_file.touch(mode=0o600)
                key_file.write_text(secrets.token_urlsafe(48))
            self.secret_key = key_file.read_text().strip()
        return self

    def ai_allowed(self, email: str) -> bool:
        """Whether this user's emails may be sent to the AI provider."""
        allowed = {e.strip().lower() for e in self.ai_only_for.split(",") if e.strip()}
        return bool(self.llm_model) and (not allowed or email.lower() in allowed)

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


settings = Settings().prepare()
