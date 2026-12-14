"""One-time OAuth2 desktop flow for YouTube Shorts automated publishing."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from src.config import CLIENT_SECRET_PATH, YOUTUBE_TOKEN_PATH

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def authenticate_youtube() -> Credentials:
    """Run or refresh YouTube OAuth2 credentials and save youtube_token.json."""
    creds: Credentials | None = None
    if YOUTUBE_TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(YOUTUBE_TOKEN_PATH), SCOPES)

    if creds and creds.valid:
        print(f"[OK] Mevcut YouTube token geçerli: {YOUTUBE_TOKEN_PATH}")
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        YOUTUBE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        print(f"[OK] YouTube token yenilendi: {YOUTUBE_TOKEN_PATH}")
        return creds

    if not CLIENT_SECRET_PATH.exists():
        raise FileNotFoundError(
            f"OAuth istemci dosyası bulunamadı: {CLIENT_SECRET_PATH}\n"
            "Google Cloud Console -> APIs & Services -> Credentials üzerinden Desktop App OAuth2 JSON "
            "indirip 'secrets/client_secret.json' olarak kaydedin."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_PATH), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    YOUTUBE_TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    YOUTUBE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    print(f"[OK] YouTube OAuth tamamlandı ve kaydedildi: {YOUTUBE_TOKEN_PATH}")
    return creds


if __name__ == "__main__":
    authenticate_youtube()
