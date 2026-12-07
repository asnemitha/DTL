"""Backend configuration loaded from environment variables.

API keys are read only from `.env` / environment and never logged or returned.
"""

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

# Load `.env` from repository root if present
ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    app_name: str = "Circular Simplifier API"
    phase: int = 6

    @property
    def active_llm_model(self) -> str:
        return self.groq_model if self.llm_provider == "groq" else self.gemini_model
    llm_provider: str = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    allowed_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    )

    @property
    def llm_key_configured(self) -> bool:
        if self.llm_provider == "groq":
            return bool(os.getenv("GROQ_API_KEY", "").strip())
        return bool(os.getenv("GEMINI_API_KEY", "").strip())


def get_settings() -> Settings:
    return Settings()
