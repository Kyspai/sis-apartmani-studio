"""Automated YouTube Shorts uploader with playlist management and scheduling."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from src.auth_youtube import SCOPES
from src.config import (
    PUBLISH_LOG_PATH,
    YOUTUBE_DEFAULT_PRIVACY,
    YOUTUBE_SCHEDULE_HOURS_AHEAD,
    YOUTUBE_TOKEN_PATH,
    get_episode_dir,
    load_json,
    load_publish_log,
    load_series_bible,
    save_json,
)


def _get_youtube_service():
    if not YOUTUBE_TOKEN_PATH.exists():
        raise FileNotFoundError(
            f"YouTube token bulunamadı ({YOUTUBE_TOKEN_PATH}). Önce 'python src/auth_youtube.py' çalıştırın."
        )
    creds = Credentials.from_authorized_user_file(str(YOUTUBE_TOKEN_PATH), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        YOUTUBE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    if not creds.valid:
        raise RuntimeError("YouTube token geçersiz. Lütfen 'python src/auth_youtube.py' ile yeniden giriş yapın.")
    return build("youtube", "v3", credentials=creds)


def _ensure_playlist(youtube, playlist_title: str, publish_log: dict) -> str:
    cached_id = publish_log.get("playlist_id")
    if cached_id:
        return cached_id

    resp = youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for item in resp.get("items", []):
        if item["snippet"]["title"] == playlist_title:
            publish_log["playlist_id"] = item["id"]
            return item["id"]

    created = (
        youtube.playlists()
        .insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": playlist_title,
                    "description": f"{playlist_title} — Tüm bölümler sırayla burada.",
                    "defaultLanguage": "tr",
                },
                "status": {"privacyStatus": "public"},
            },
        )
        .execute()
    )
    publish_log["playlist_id"] = created["id"]
    return created["id"]


def publish_episode(
    episode_number: int,
    privacy: str | None = None,
    publish_at: str | None = None,
    mock: bool = False,
) -> dict:
    """Upload rendered Short to YouTube, add to series playlist, and log result."""
    ep_dir = get_episode_dir(episode_number, mock=mock)
    video_path = ep_dir / "final_short.mp4"
    script_path = ep_dir / "script.json"
    qa_path = ep_dir / "qa_report.json"

    if not video_path.exists() or not script_path.exists():
        raise FileNotFoundError(f"Bölüm {episode_number} çıktıları eksik: {ep_dir}")

    if qa_path.exists():
        qa = load_json(qa_path)
        if not qa.get("passed", False):
            raise RuntimeError(f"QA geçemediği için yayın durduruldu: {qa}")

    script_data = load_json(script_path)
    bible = load_series_bible()
    publish_log = load_publish_log()

    title = script_data["youtube_title"]
    if "#shorts" not in title.lower():
        title = f"{title} #Shorts"[:100]

    description = script_data["youtube_description"]
    if "#shorts" not in description.lower():
        description = f"{description}\n\n#Shorts"

    resolved_privacy = privacy or YOUTUBE_DEFAULT_PRIVACY
    resolved_publish_at = publish_at
    if not resolved_publish_at and YOUTUBE_SCHEDULE_HOURS_AHEAD > 0:
        dt = datetime.now(timezone.utc) + timedelta(hours=YOUTUBE_SCHEDULE_HOURS_AHEAD)
        resolved_publish_at = dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    status_body: dict = {
        "privacyStatus": "private" if resolved_publish_at else resolved_privacy,
        "selfDeclaredMadeForKids": False,
    }
    if resolved_publish_at:
        status_body["publishAt"] = resolved_publish_at

    youtube = _get_youtube_service()
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": script_data.get("tags", ["Shorts", "SisApartmani"]),
            "categoryId": "24",
            "defaultLanguage": "tr",
            "defaultAudioLanguage": "tr",
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"[YT] Yükleniyor: %{int(status.progress() * 100)}")

    video_id = response["id"]
    playlist_id = _ensure_playlist(youtube, bible["playlist_title"], publish_log)
    youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    ).execute()

    record = {
        "episode_number": episode_number,
        "title": script_data["title"],
        "video_id": video_id,
        "url": f"https://youtube.com/shorts/{video_id}",
        "playlist_id": playlist_id,
        "privacy": status_body["privacyStatus"],
        "publish_at": resolved_publish_at,
        "uploaded_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    publish_log.setdefault("uploads", []).append(record)
    save_json(PUBLISH_LOG_PATH, publish_log)
    print(f"[OK] YouTube Shorts yayında: {record['url']}")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish an episode to YouTube Shorts.")
    parser.add_argument("--episode", type=int, required=True, help="Episode number to upload.")
    parser.add_argument("--privacy", choices=["public", "unlisted", "private"], default=None)
    parser.add_argument("--publish-at", default=None, help="ISO-8601 UTC timestamp (e.g. 2026-12-15T18:00:00Z).")
    args = parser.parse_args()
    publish_episode(args.episode, privacy=args.privacy, publish_at=args.publish_at)


if __name__ == "__main__":
    main()
