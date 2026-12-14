"""Central configuration, paths, model constants, and JSON/GenAI helpers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

BIBLE_DIR = ROOT_DIR / "bible"
REFS_DIR = BIBLE_DIR / "refs"
REFS_MOCK_DIR = BIBLE_DIR / "refs_mock"
STATE_DIR = ROOT_DIR / "state"
ASSETS_DIR = ROOT_DIR / "assets"
OUT_DIR = ROOT_DIR / "out"
SECRETS_DIR = ROOT_DIR / "secrets"
SCRIPTS_DIR = ROOT_DIR / "scripts"

SERIES_BIBLE_PATH = BIBLE_DIR / "series_bible.json"
CHARACTERS_PATH = BIBLE_DIR / "characters.json"
STORY_MEMORY_PATH = STATE_DIR / "story_memory.json"
PUBLISH_LOG_PATH = STATE_DIR / "publish_log.json"

CLIENT_SECRET_PATH = SECRETS_DIR / "client_secret.json"
YOUTUBE_TOKEN_PATH = SECRETS_DIR / "youtube_token.json"
BGM_PATH = ASSETS_DIR / "bgm_mystery.wav"

# Current Gemini API / SDK model identifiers (never use legacy 2.5/2.0/1.5)
TEXT_MODEL = "gemini-4-hydrogen"
IMAGE_MODEL = "gemini-nano-banana-2.1"
TTS_MODEL = "gemini-3.8-flash-tts"
TTS_FALLBACK_MODEL = "gemini-3.8-flash-lite-tts"
MUSIC_MODEL = "lyria-3.5"

YOUTUBE_DEFAULT_PRIVACY = os.getenv("YOUTUBE_DEFAULT_PRIVACY", "private")
YOUTUBE_SCHEDULE_HOURS_AHEAD = float(os.getenv("YOUTUBE_SCHEDULE_HOURS_AHEAD", "0"))
SERIES_TIMEZONE = os.getenv("SERIES_TIMEZONE", "+03:00")


def get_refs_dir(mock: bool = False) -> Path:
    """Return the character reference directory for live or mock runs."""
    target = REFS_MOCK_DIR if mock else REFS_DIR
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_episode_dir(episode_number: int, mock: bool = False) -> Path:
    """Return the output folder for a specific episode."""
    suffix = "_mock" if mock else ""
    ep_dir = OUT_DIR / f"ep_{episode_number:03d}{suffix}"
    ep_dir.mkdir(parents=True, exist_ok=True)
    return ep_dir


def load_json(path: Path) -> Any:
    """Read UTF-8 JSON file."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: Any) -> None:
    """Write UTF-8 JSON file with clean formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_series_bible() -> dict[str, Any]:
    return load_json(SERIES_BIBLE_PATH)


def load_characters() -> dict[str, Any]:
    return load_json(CHARACTERS_PATH)


def load_story_memory() -> dict[str, Any]:
    return load_json(STORY_MEMORY_PATH)


def load_publish_log() -> dict[str, Any]:
    return load_json(PUBLISH_LOG_PATH)


def has_gemini_api_key() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def get_genai_client(beta: bool = False):
    """Instantiate Google GenAI SDK client using GEMINI_API_KEY / GOOGLE_API_KEY."""
    from google import genai

    if not has_gemini_api_key():
        raise RuntimeError(
            "GEMINI_API_KEY bulunamadı. Lütfen .env dosyasına GEMINI_API_KEY ekleyin "
            "veya test için --mock bayrağını kullanın."
        )

    if beta:
        return genai.Client(http_options={"api_version": "v1beta"})
    return genai.Client()
