"""All configuration comes from environment variables (see .env.example). No secrets in code."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _postgres_url() -> str:
    """Hosting services give postgres:// or postgresql:// addresses; SQLAlchemy also needs the driver's name."""
    scheme, sep, rest = os.getenv("POSTGRES_URL", "postgresql+psycopg://trace:trace@localhost:5432/trace").partition("://")
    return ("postgresql+psycopg" if scheme in ("postgres", "postgresql") else scheme) + sep + rest


@dataclass(frozen=True)
class Settings:
    postgres_url: str = _postgres_url()
    kafka_bootstrap: str = os.getenv("KAFKA_BOOTSTRAP", "localhost:19092")
    kafka_topic: str = os.getenv("KAFKA_TOPIC", "transactions")
    kafka_dlq_topic: str = os.getenv("KAFKA_DLQ_TOPIC", "transactions.dlq")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"
    jwt_secret: str = os.getenv("JWT_SECRET", "")
    # "false" on the hosted copy, which has no trainer: "Retrain now" then explains that instead of waiting forever
    trainer_enabled: bool = os.getenv("TRAINER_ENABLED", "true").lower() != "false"
    models_dir: str = os.getenv("MODELS_DIR", str(Path(__file__).resolve().parents[2] / "models"))


settings = Settings()
