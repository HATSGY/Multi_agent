"""Settings from the environment or .env."""
import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///bi.db")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024

# set this from your provider's price list; 0 means cost is not shown
COST_PER_MILLION = float(os.getenv("LLM_COST_PER_MILLION_TOKENS") or 0)


def cost(tokens: int) -> float | None:
    return round(tokens * COST_PER_MILLION / 1_000_000, 6) if COST_PER_MILLION else None

ALLOW_REGISTRATION = os.getenv("ALLOW_REGISTRATION", "true").lower() == "true"
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024


def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Set JWT_SECRET to at least 32 random characters")
    return secret
