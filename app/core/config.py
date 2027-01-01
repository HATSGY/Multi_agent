"""Settings from the environment or .env."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///bi.db")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024

# set this from your provider's price list; 0 means cost is not shown
COST_PER_MILLION = float(os.getenv("LLM_COST_PER_MILLION_TOKENS") or 0)


def cost(tokens: int) -> float | None:
    return round(tokens * COST_PER_MILLION / 1_000_000, 6) if COST_PER_MILLION else None

ALLOW_REGISTRATION = os.getenv("ALLOW_REGISTRATION", "false").lower() == "true"
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024


def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Set JWT_SECRET to at least 32 random characters")
    return secret


@dataclass(frozen=True)
class LLMSettings:
    api_key: str
    model: str


def llm() -> LLMSettings | None:
    """Read at call time, so a changed environment applies. None means rules only."""
    key, model = os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL")
    return LLMSettings(key, model) if key and model else None


def search_key() -> str:
    return os.getenv("TAVILY_API_KEY", "")


def research_market() -> str:
    return os.getenv("RESEARCH_MARKET", "India")


def app_password() -> str:
    """Optional password for the Streamlit view."""
    return os.getenv("APP_PASSWORD", "")


def agent_timeout() -> float:
    """Longest one agent may take. The default leaves room for the LLM retries."""
    seconds = float(os.getenv("AGENT_TIMEOUT_SECONDS") or 240)
    if not seconds > 0:
        raise RuntimeError("AGENT_TIMEOUT_SECONDS must be above zero")
    return seconds


STALE_RUN_SECONDS = 3600  # a run still "running" after this was interrupted


def run_mode() -> str:
    """inline: the request does the work. worker: it is queued for app.worker."""
    mode = os.getenv("RUN_MODE") or "inline"
    if mode not in ("inline", "worker"):
        raise RuntimeError("RUN_MODE must be inline or worker")
    return mode


def retention_days() -> int:
    """Uploads older than this are deleted. 0 keeps them."""
    days = int(os.getenv("DATA_RETENTION_DAYS") or 0)
    if days < 0:
        raise RuntimeError("DATA_RETENTION_DAYS cannot be negative")
    return days


def data_key() -> str:
    return os.getenv("DATA_ENCRYPTION_KEY", "")


def cookie_secure() -> bool:
    """Only plain-HTTP local use should switch this off."""
    return os.getenv("COOKIE_SECURE", "true").lower() != "false"
