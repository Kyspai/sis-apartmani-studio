"""Reference-locked visual scene generator using Nano Banana 2.1."""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from src.config import (
    IMAGE_MODEL,
    get_genai_client,
    get_refs_dir,
    load_characters,
    load_series_bible,
)
from src.story_engine import EpisodeScript, SceneItem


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


def _create_mock_scene_frame(
    scene: SceneItem,
    characters: dict,
    out_path: Path,
) -> None:
    """Create an atmospheric 1080x1920 stylized neo-noir frame for offline testing."""
    w, h = 1080, 1920
    speaker = characters[scene.speaker_id]
    accent = _hex_to_rgb(speaker.get("accent_color", "#F5C451"))

    # Shift background palette slightly per scene so every frame is visibly distinct
    base_shift = (scene.scene_id * 7) % 28
    img = Image.new("RGB", (w, h), (8 + base_shift // 3, 14 + base_shift // 2, 24 + base_shift))
    draw = ImageDraw.Draw(img)

    # Vertical moody gradient
    for y in range(0, h, 4):
        ratio = y / h
        r = int(8 + ratio * 22 + (scene.scene_id % 3) * 4)
        g = int(16 + ratio * 28)
        b = int(28 + ratio * 38)
        draw.rectangle([0, y, w, y + 4], fill=(r, g, b))

    # Misty volumetric glow behind silhouettes
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    cx = 260 + ((scene.scene_id * 137) % 560)
    cy = 620 + ((scene.scene_id * 97) % 300)
    gdraw.ellipse([cx - 380, cy - 380, cx + 380, cy + 380], fill=(*accent, 55))
    gdraw.ellipse([w // 2 - 480, 1100, w // 2 + 480, 1750], fill=(20, 48, 62, 95))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    draw = ImageDraw.Draw(img)

    # Architectural noir columns / elevator lines
    for i in range(4):
        x = 90 + i * 280 + (scene.scene_id * 19) % 40
        draw.rectangle([x, 120, x + 24, 1520], fill=(16, 22, 32))

    # Character silhouettes for characters_in_frame
    chars = scene.characters_in_frame or [scene.speaker_id]
    count = len(chars)
    for idx, cid in enumerate(chars):
        cdata = characters.get(cid, speaker)
        c_accent = _hex_to_rgb(cdata.get("accent_color", "#F5C451"))
        offset_x = w // (count + 1) * (idx + 1)
        head_y = 660 + (idx * 30)
        draw.ellipse([offset_x - 85, head_y - 85, offset_x + 85, head_y + 85], fill=(18, 22, 30), outline=c_accent, width=4)
        draw.rounded_rectangle(
            [offset_x - 140, head_y + 100, offset_x + 140, head_y + 520],
            radius=50,
            fill=(15, 19, 27),
            outline=c_accent,
            width=3,
        )

    # Subtle top-right scene indicator for mock verification
    badge_font = _load_font(28)
    draw.rounded_rectangle([42, 42, 390, 102], radius=16, fill=(10, 14, 20), outline=accent, width=2)
    draw.text((216, 72), f"SAHNE {scene.scene_id}/9 • {scene.camera_motion.upper()}", fill=accent, font=badge_font, anchor="mm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")


def _generate_live_scene_frame(
    scene: SceneItem,
    bible: dict,
    characters: dict,
    refs_dir: Path,
    out_path: Path,
) -> None:
    """Generate a 9:16 scene frame locked to canonical character reference images (fail-fast on 429)."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY bulunamadı.")

    char_locks: list[str] = []
    image_parts: list[dict] = []

    for cid in scene.characters_in_frame:
        cdata = characters[cid]
        ref_path = refs_dir / f"{cid}.png"
        if not ref_path.exists():
            raise FileNotFoundError(
                f"Karakter referans görseli eksik: {ref_path}. Önce 'init' komutunu çalıştırın."
            )
        char_locks.append(
            f"- {cdata['name']} ({cid}): EXACT SAME face, hair, and outfit as the attached reference image "
            f"({cdata['locked_appearance']}; wearing {cdata['locked_outfit']})."
        )
        b64 = base64.b64encode(ref_path.read_bytes()).decode("utf-8")
        image_parts.append(
            {
                "type": "image",
                "data": b64,
                "mime_type": "image/png",
            }
        )

    lock_block = "\n".join(char_locks) if char_locks else "- No specific character close-up; pure environmental shot."
    full_prompt = (
        f"{bible['style_prompt']}\n\n"
        f"CHARACTER CONTINUITY LOCK (CRITICAL — DO NOT ALTER CLOTHING, COLORS, GLASSES, OR FACIAL FEATURES):\n"
        f"{lock_block}\n\n"
        f"SCENE {scene.scene_id} COMPOSITION:\n"
        f"{scene.scene_visual_prompt}\n"
        f"Strictly vertical 9:16 framing, clear central subject area, leave lower 25% darker for subtitles, no text or logos."
    )

    input_payload: list[dict] | str = [{"type": "text", "text": full_prompt}, *image_parts] if image_parts else full_prompt
    payload = json.dumps(
        {
            "model": IMAGE_MODEL,
            "input": input_payload,
            "response_format": {
                "type": "image",
                "aspect_ratio": "9:16",
                "image_size": "1K",
            },
        }
    ).encode("utf-8")

    last_err: Exception | None = None
    for attempt in range(2):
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
            b64_img = None
            for step in data.get("steps", []):
                if step.get("type") == "model_output":
                    for item in step.get("content", []):
                        if item.get("type") == "image" and item.get("data"):
                            b64_img = item["data"]
            if not b64_img:
                raise RuntimeError("Boş görsel yanıtı döndü.")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(base64.b64decode(b64_img))
            return
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            if exc.code == 429:
                raise RuntimeError(
                    f"Nano Banana 2.1 API kotası yok (HTTP 429 Free Tier limiti: 0). "
                    f"Otonom sahne görseli üretimi için Paid Tier anahtarı gerekir. Detay: {body[:220]}"
                ) from exc
            last_err = RuntimeError(f"HTTP {exc.code}: {body[:260]}")
        except Exception as exc:
            last_err = exc
        if attempt == 0:
            time.sleep(2)

    raise RuntimeError(f"Sahne {scene.scene_id} görseli üretilemedi: {last_err}")


def generate_episode_frames(
    script: EpisodeScript,
    episode_dir: Path,
    mock: bool = False,
    force: bool = False,
) -> list[Path]:
    """Generate 1 unique visual frame per scene (9 total) for an episode."""
    bible = load_series_bible()
    characters = load_characters()
    refs_dir = get_refs_dir(mock=mock)
    frames_dir = episode_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    frame_paths: list[Path] = []
    for scene in script.scenes:
        out_path = frames_dir / f"scene_{scene.scene_id:02d}.png"
        if out_path.exists() and not force:
            frame_paths.append(out_path)
            continue

        if mock:
            _create_mock_scene_frame(scene, characters, out_path)
        else:
            print(f"[IMG] Sahne {scene.scene_id}/9 üretiliyor ({', '.join(scene.characters_in_frame) or 'mekan'})...")
            _generate_live_scene_frame(scene, bible, characters, refs_dir, out_path)
        frame_paths.append(out_path)

    return frame_paths
