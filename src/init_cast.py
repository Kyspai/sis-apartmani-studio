"""Initialize locked character reference sheets and dark mystery BGM."""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from src.config import (
    ASSETS_DIR,
    BGM_PATH,
    IMAGE_MODEL,
    MUSIC_MODEL,
    get_genai_client,
    get_refs_dir,
    load_characters,
    load_series_bible,
)


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    return tuple(int(cleaned[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "C:/Windows/Fonts/georgiab.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _create_mock_reference_card(char_id: str, char_data: dict, out_path: Path) -> None:
    """Create a stylized 3:4 placeholder character reference sheet in mock mode."""
    w, h = 768, 1024
    accent = _hex_to_rgb(char_data.get("accent_color", "#F5C451"))
    img = Image.new("RGB", (w, h), (13, 18, 26))
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient
    for y in range(h):
        ratio = y / h
        r = int(12 + ratio * 14)
        g = int(18 + ratio * 22)
        b = int(28 + ratio * 26)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Accent frame and stylized silhouette
    draw.rectangle([28, 28, w - 28, h - 28], outline=accent, width=4)
    draw.ellipse([w // 2 - 110, 180, w // 2 + 110, 400], fill=(28, 36, 48), outline=accent, width=4)
    draw.rounded_rectangle([w // 2 - 180, 420, w // 2 + 180, 820], radius=60, fill=(24, 30, 42), outline=accent, width=3)

    title_font = _load_font(42)
    sub_font = _load_font(24)
    draw.text((w // 2, 80), char_data["name"].upper(), fill=accent, font=title_font, anchor="mm")
    draw.text((w // 2, 128), f"SES: {char_data['voice']} (KİLİTLİ)", fill=(220, 228, 238), font=sub_font, anchor="mm")
    draw.text((w // 2, 885), f"ID: {char_id} • MOCK REF", fill=(170, 185, 200), font=sub_font, anchor="mm")

    outfit_snippet = char_data.get("locked_outfit", "")[:56]
    draw.text((w // 2, 930), outfit_snippet, fill=(140, 155, 175), font=sub_font, anchor="mm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")


def _generate_live_reference_sheet(char_id: str, char_data: dict, style_prompt: str, out_path: Path) -> None:
    """Generate canonical character sheet via Nano Banana 2.1 REST (fail-fast on 429 Free Tier)."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY bulunamadı.")

    prompt = (
        f"{style_prompt} "
        f"Create a clean, canonical character reference portrait (head-to-thigh, three-quarter standing pose, neutral dark misty stone background) "
        f"for series continuity locking. "
        f"Character physical traits (MUST STAY IDENTICAL IN ALL EPISODES): {char_data['locked_appearance']}. "
        f"Character locked signature outfit (MUST STAY IDENTICAL IN ALL EPISODES): {char_data['locked_outfit']}. "
        f"Studio rim lighting, crystal clear facial features and clothing details, strictly no text or labels."
    )
    payload = json.dumps(
        {
            "model": IMAGE_MODEL,
            "input": prompt,
            "response_format": {
                "type": "image",
                "aspect_ratio": "3:4",
                "image_size": "1K",
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=payload,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
            "Api-Revision": "2026-05-20",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "ignore")
        if exc.code == 429:
            raise RuntimeError(
                f"Nano Banana 2.1 API kotası yok (HTTP 429 Free Tier limiti: 0). "
                f"Otonom görsel üretimi için Paid Tier anahtarı gerekir veya hazır referansları '{out_path}' konumuna koyabilirsiniz. Detay: {body[:220]}"
            ) from exc
        raise RuntimeError(f"Karakter referansı HTTP {exc.code} hatası ({char_id}): {body[:300]}") from exc

    b64_img = None
    for step in data.get("steps", []):
        if step.get("type") == "model_output":
            for item in step.get("content", []):
                if item.get("type") == "image" and item.get("data"):
                    b64_img = item["data"]
    if not b64_img:
        raise RuntimeError(f"Karakter referansı üretilemedi (boş görsel): {char_id}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(base64.b64decode(b64_img))


def _generate_ffmpeg_ambient_bgm(out_path: Path, duration_sec: int = 50) -> None:
    """Synthesize a dark, subtle neo-noir mystery ambient drone using ffmpeg."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    filter_complex = (
        f"anoisesrc=color=pink:amplitude=0.05:duration={duration_sec},lowpass=f=220[noise];"
        f"sine=frequency=55:duration={duration_sec},volume=0.14[sub1];"
        f"sine=frequency=82.41:duration={duration_sec},tremolo=f=0.25:d=0.6,volume=0.07[sub2];"
        f"sine=frequency=110:duration={duration_sec},tremolo=f=0.15:d=0.7,volume=0.04[sub3];"
        "[noise][sub1][sub2][sub3]amix=inputs=4:duration=first,"
        f"afade=t=in:st=0:d=2,afade=t=out:st={duration_sec - 3}:d=3,"
        "aresample=24000,pan=mono|c0=c0[out]"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-c:a",
        "pcm_s16le",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg BGM üretimi başarısız: {proc.stderr[-500:]}")


def _generate_bgm(force: bool = False, mock: bool = False) -> Path:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    if BGM_PATH.exists() and not force:
        print(f"[OK] BGM mevcut: {BGM_PATH}")
        return BGM_PATH

    if not mock:
        try:
            client = get_genai_client(beta=False)
            interaction = client.interactions.create(
                model=MUSIC_MODEL,
                input=(
                    "Dark neo-noir mystery thriller instrumental underscore, low cello drone, "
                    "distant rain atmosphere, subtle eerie piano pulse, 80 bpm, seamless loop, no vocals."
                ),
                response_format={"type": "audio"},
            )
            if getattr(interaction, "output_audio", None) and interaction.output_audio.data:
                raw_path = ASSETS_DIR / "bgm_raw.audio"
                raw_path.write_bytes(base64.b64decode(interaction.output_audio.data))
                proc = subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(raw_path),
                        "-ar",
                        "24000",
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(BGM_PATH),
                    ],
                    capture_output=True,
                    text=True,
                )
                raw_path.unlink(missing_ok=True)
                if proc.returncode == 0 and BGM_PATH.exists():
                    print(f"[OK] Lyria 3.5 BGM üretildi: {BGM_PATH}")
                    return BGM_PATH
        except Exception as exc:
            print(f"[WARN] Lyria 3.5 BGM üretimi atlandı ({exc}); ffmpeg ambient drone kullanılıyor.")

    _generate_ffmpeg_ambient_bgm(BGM_PATH)
    print(f"[OK] Ambient BGM üretildi (ffmpeg): {BGM_PATH}")
    return BGM_PATH


def init_cast(force: bool = False, mock: bool = False) -> dict[str, Path]:
    """Ensure all visual character references and background music exist."""
    bible = load_series_bible()
    characters = load_characters()
    refs_dir = get_refs_dir(mock=mock)
    generated: dict[str, Path] = {}

    for char_id, char_data in characters.items():
        if not char_data.get("is_visual", False):
            continue
        out_path = refs_dir / f"{char_id}.png"
        if out_path.exists() and not force:
            print(f"[OK] Referans mevcut ({char_id}): {out_path}")
            generated[char_id] = out_path
            continue

        if mock:
            _create_mock_reference_card(char_id, char_data, out_path)
            print(f"[MOCK] Karakter referans kartı oluşturuldu ({char_id}): {out_path}")
        else:
            print(f"[GEN] Karakter referansı üretiliyor ({char_id})...")
            _generate_live_reference_sheet(char_id, char_data, bible["style_prompt"], out_path)
            print(f"[OK] Karakter referansı kaydedildi ({char_id}): {out_path}")
        generated[char_id] = out_path

    _generate_bgm(force=force, mock=mock)
    return generated


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize locked character references and BGM.")
    parser.add_argument("--force", action="store_true", help="Regenerate existing assets.")
    parser.add_argument("--mock", action="store_true", help="Create offline placeholder assets.")
    args = parser.parse_args()
    init_cast(force=args.force, mock=args.mock)


if __name__ == "__main__":
    main()
