"""Unified CLI orchestrator for SİS APARTMANI automated serialized Shorts studio."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import (
    BGM_PATH,
    CLIENT_SECRET_PATH,
    YOUTUBE_TOKEN_PATH,
    get_episode_dir,
    get_refs_dir,
    has_gemini_api_key,
    load_characters,
    load_publish_log,
    load_series_bible,
    load_story_memory,
)
from src.init_cast import init_cast
from src.render_video import render_episode
from src.story_engine import commit_memory, generate_episode_script
from src.visual_generator import generate_episode_frames
from src.voice_generator import generate_episode_voices
from src.youtube_publisher import publish_episode


def _ensure_refs(mock: bool = False) -> None:
    characters = load_characters()
    refs_dir = get_refs_dir(mock=mock)
    missing = [
        cid
        for cid, c in characters.items()
        if c.get("is_visual", False) and not (refs_dir / f"{cid}.png").exists()
    ]
    if missing or not BGM_PATH.exists():
        print(f"[INIT] Eksik varlıklar hazırlanıyor (eksik referanslar: {missing})...")
        init_cast(force=False, mock=mock)


def produce_episode(
    episode_number: int | None = None,
    mock: bool = False,
    force: bool = False,
    commit_mock: bool = False,
) -> tuple[int, dict, object]:
    """Produce a complete episode end-to-end and run QA."""
    _ensure_refs(mock=mock)

    memory = load_story_memory()
    ep_num = episode_number or int(memory["next_episode_number"])
    ep_dir = get_episode_dir(ep_num, mock=mock)
    script_path = ep_dir / "script.json"

    print(f"\n=== SİS APARTMANI • BÖLÜM {ep_num} {'[MOCK]' if mock else '[LIVE]'} ===")
    script = generate_episode_script(episode_number=ep_num, out_path=script_path, mock=mock)
    print(f"[SCRIPT] '{script.title}' ({len(script.scenes)} sahne) -> {script_path}")

    frame_paths = generate_episode_frames(script=script, episode_dir=ep_dir, mock=mock, force=force)
    print(f"[FRAMES] {len(frame_paths)} benzersiz kare hazır.")

    timing = generate_episode_voices(script=script, episode_dir=ep_dir, mock=mock, force=force)
    print(f"[VOICE] Toplam ses süresi: {timing['total_duration_sec']}s")

    qa_report = render_episode(script=script, episode_dir=ep_dir, frame_paths=frame_paths, timing=timing)
    print(f"[QA] PASSED={qa_report['passed']} | {qa_report['width']}x{qa_report['height']} | {qa_report['duration_sec']}s")

    if not mock or commit_mock:
        commit_memory(script)
        print(f"[MEMORY] story_memory.json güncellendi -> sıradaki bölüm: {ep_num + 1}")
    else:
        print("[MEMORY] Mock çalıştırma olduğu için gerçek story_memory.json değiştirilmedi.")

    return ep_num, qa_report, script


def show_status() -> None:
    bible = load_series_bible()
    characters = load_characters()
    memory = load_story_memory()
    pub = load_publish_log()
    refs_dir = get_refs_dir(mock=False)

    print(f"\n=== {bible['series_title']} ({bible['genre']}) ===")
    print(f"Sıradaki Bölüm: {memory['next_episode_number']}")
    print(f"Üretilen Bölüm Sayısı: {len(memory.get('episodes', []))}")
    print(f"Yayınlanan Video Sayısı: {len(pub.get('uploads', []))}")
    print(f"Açık Cliffhanger: {memory.get('open_cliffhanger', '-')}")

    print("\n--- Kilitli Karakter Kadrosu ---")
    for cid, c in characters.items():
        ref_status = "Dış Ses"
        if c.get("is_visual", False):
            ref_status = "Referans HAZIR" if (refs_dir / f"{cid}.png").exists() else "Referans EKSİK (init çalıştır)"
        print(f"  * {c['name']} [{cid}] -> Ses: {c['voice']} | {ref_status}")

    print("\n--- Hazırlık Kontrolü ---")
    print(f"  * GEMINI_API_KEY       : {'HAZIR' if has_gemini_api_key() else 'EKSİK (.env içine ekle)'}")
    print(f"  * Ambient BGM          : {'HAZIR' if BGM_PATH.exists() else 'EKSİK'}")
    print(f"  * YouTube client_secret: {'HAZIR' if CLIENT_SECRET_PATH.exists() else 'EKSİK (secrets/client_secret.json)'}")
    print(f"  * YouTube OAuth token  : {'HAZIR' if YOUTUBE_TOKEN_PATH.exists() else 'EKSİK (auth_youtube.py çalıştır)'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="SİS APARTMANI — Otomatik Hikayeli Shorts Stüdyosu")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Karakter referans görsellerini ve BGM'i üret")
    p_init.add_argument("--force", action="store_true")
    p_init.add_argument("--mock", action="store_true")

    p_prod = sub.add_parser("produce", help="Bir sonraki bölümü üret ve QA kontrolünden geçir")
    p_prod.add_argument("--episode", type=int, default=None)
    p_prod.add_argument("--mock", action="store_true")
    p_prod.add_argument("--force", action="store_true")
    p_prod.add_argument("--commit-mock", action="store_true")

    p_pub = sub.add_parser("publish", help="Üretilmiş bölümü YouTube Shorts'a yükle")
    p_pub.add_argument("--episode", type=int, required=True)
    p_pub.add_argument("--privacy", choices=["public", "unlisted", "private"], default=None)
    p_pub.add_argument("--publish-at", default=None)

    p_cycle = sub.add_parser("run-cycle", help="Tam otonom döngü: üret + QA + opsiyonel YouTube yayın")
    p_cycle.add_argument("--episode", type=int, default=None)
    p_cycle.add_argument("--publish", action="store_true")
    p_cycle.add_argument("--privacy", choices=["public", "unlisted", "private"], default=None)
    p_cycle.add_argument("--publish-at", default=None)
    p_cycle.add_argument("--mock", action="store_true")
    p_cycle.add_argument("--force", action="store_true")

    sub.add_parser("status", help="Dizi durumu, kilitli sesler ve API hazırlık kontrolü")

    args = parser.parse_args()
    if args.command == "init":
        init_cast(force=args.force, mock=args.mock)
    elif args.command == "produce":
        produce_episode(
            episode_number=args.episode,
            mock=args.mock,
            force=args.force,
            commit_mock=args.commit_mock,
        )
    elif args.command == "publish":
        publish_episode(
            episode_number=args.episode,
            privacy=args.privacy,
            publish_at=args.publish_at,
        )
    elif args.command == "run-cycle":
        ep_num, _, _ = produce_episode(
            episode_number=args.episode,
            mock=args.mock,
            force=args.force,
        )
        if args.publish:
            if args.mock:
                print("[SKIP] --mock modunda gerçek YouTube yüklemesi atlandı.")
            else:
                publish_episode(
                    episode_number=ep_num,
                    privacy=args.privacy,
                    publish_at=args.publish_at,
                )
    elif args.command == "status":
        show_status()


if __name__ == "__main__":
    main()
