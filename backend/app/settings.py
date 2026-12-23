"""All configuration comes from environment variables (see .env.example). No secrets in code."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


@dataclass(frozen=True)
class Settings:
    postgres_url: str = os.getenv("POSTGRES_URL", "postgresql+psycopg://trace:trace@localhost:5432/trace")
    kafka_bootstrap: str = os.getenv("KAFKA_BOOTSTRAP", "localhost:19092")
    kafka_topic: str = os.getenv("KAFKA_TOPIC", "transactions")
    kafka_dlq_topic: str = os.getenv("KAFKA_DLQ_TOPIC", "transactions.dlq")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"
    jwt_secret: str = os.getenv("JWT_SECRET", "")
    models_dir: str = os.getenv("MODELS_DIR", str(Path(__file__).resolve().parents[2] / "models"))


settings = Settings()
