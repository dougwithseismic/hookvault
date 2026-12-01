"""Centralized paths, environment loading, and runtime defaults."""

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
STATIC_DIR = PACKAGE_DIR / "static"

DATA_DIR = Path(os.environ.get("HOOKVAULT_DATA_DIR", PROJECT_ROOT / "data")).expanduser().resolve()
ENV_PATH = PROJECT_ROOT / ".env"

ADS_JSONL_PATH = DATA_DIR / "ads.jsonl"
ADS_JSON_PATH = DATA_DIR / "ads.json"
ADS_CSV_PATH = DATA_DIR / "ads.csv"
CATEGORIES_PATH = DATA_DIR / "categories.json"
SUMMARY_PATH = DATA_DIR / "summary.json"
TRANSCRIPTS_PATH = DATA_DIR / "transcripts.jsonl"
CLASSIFIED_PATH = DATA_DIR / "classified.jsonl"
DB_PATH = DATA_DIR / "hookvault.db"

OPENROUTER_SYSTEMONE_URL = "https://openrouter.ai/api/v1/systemone"
DEFAULT_JEV_MODEL = os.environ.get("HOOKVAULT_JEV_MODEL", "~typesafe/jev-latest")

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _read_dotenv(path: Path = ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def get_env(key: str, default: str | None = None) -> str | None:
    """Resolve a setting from process environment first, then local .env file."""
    val = os.environ.get(key)
    if val:
        return val.strip()
    dotenv = _read_dotenv()
    if key in dotenv and dotenv[key]:
        return dotenv[key]
    return default


def get_openrouter_api_key() -> str:
    key = get_env("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError(
            "OPENROUTER_API_KEY is not set. Export it in your shell or add it to .env "
            "(see .env.example)."
        )
    return key


def get_default_whisper_model() -> str:
    """Resolve the local ggml Whisper model path portably across macOS/Linux."""
    configured = get_env("WHISPER_MODEL_PATH")
    if configured:
        return str(Path(configured).expanduser())

    candidates = [
        Path.home() / ".cache" / "whisper-cpp" / "ggml-base.en.bin",
        Path.home() / ".cache" / "whisper" / "ggml-base.en.bin",
        Path("/opt/homebrew/share/whisper.cpp/ggml-base.en.bin"),
        Path("/usr/local/share/whisper.cpp/ggml-base.en.bin"),
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    return str(candidates[0])
