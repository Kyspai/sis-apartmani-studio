"""Cinematic 9:16 video renderer, karaoke ASS subtitles, spring badges, and ffprobe QA."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from src.config import BGM_PATH, load_characters, load_series_bible, save_json
from src.story_engine import EpisodeScript, SceneItem


def _hex_to_ass_bgr(hex_color: str) -> str:
    """Convert #RRGGBB to ASS &H00BBGGRR format."""
    cleaned = hex_color.lstrip("#")
    r, g, b = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H00{b}{g}{r}".upper()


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


def _format_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    h = cs_total // 360000
    m = (cs_total % 360000) // 6000
    s = (cs_total % 6000) // 100
    cs = cs_total % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _build_karaoke_line(text: str, duration_sec: float) -> str:
    """Split text into up to 2 balanced lines and assign exact centisecond \\kf tags."""
    words = text.strip().split()
    total_cs = max(20, int(round(duration_sec * 100)))

    # Proportional duration per word (character weight + small floor)
    weights = [max(2, len(w)) for w in words]
    weight_sum = sum(weights)
    cs_list = [max(5, int(total_cs * w / weight_sum)) for w in weights]
    diff = total_cs - sum(cs_list)
    if cs_list:
        cs_list[-1] = max(5, cs_list[-1] + diff)

    # Split into 2 balanced lines if more than 5 words
    split_idx = len(words)
    if len(words) >= 6:
        total_chars = sum(len(w) + 1 for w in words)
        acc = 0
        best_idx = len(words) // 2
        best_diff = total_chars
        for i, w in enumerate(words[:-1], start=1):
            acc += len(w) + 1
            d = abs(acc - total_chars / 2)
            if d < best_diff:
                best_diff = d
                best_idx = i
        split_idx = best_idx

    parts: list[str] = []
    for idx, (word, cs) in enumerate(zip(words, cs_list)):
        sep = r"\N" if idx == split_idx else (" " if idx > 0 else "")
        parts.append(f"{sep}{{\\kf{cs}}}{word}")
    return "".join(parts)


def generate_ass_subtitles(timing: dict, out_path: Path) -> Path:
    """Write ASS subtitle file with speaker-colored karaoke highlights."""
    characters = load_characters()

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
    ]

    font_name = "Georgia" if os.name == "nt" else "DejaVu Serif"

    for cid, cdata in characters.items():
        primary_bgr = _hex_to_ass_bgr(cdata.get("accent_color", "#F5C451"))
        header.append(
            f"Style: {cid},{font_name},66,{primary_bgr},&H00FFFFFF,&H00080A0F,&H80000000,"
            "-1,0,0,0,100,100,0,0,1,4.5,2.5,2,70,70,340,1"
        )

    header.append(
        f"Style: speaker_tag,{font_name},34,&H00E8EEF5,&H00E8EEF5,&H00080A0F,&H90000000,"
        "-1,0,0,0,100,100,1.5,0,1,3,1.5,2,70,70,495,1"
    )
    header.extend(["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"])

    events: list[str] = []
    for seg in timing["segments"]:
        start_str = _format_ass_time(seg["start_sec"])
        end_str = _format_ass_time(seg["end_sec"])
        cid = seg["speaker_id"]
        speaker_label = seg["speaker_name"].upper()
        karaoke_text = _build_karaoke_line(seg["text"], seg["duration_sec"])

        if cid != "anlatici":
            events.append(f"Dialogue: 1,{start_str},{end_str},speaker_tag,,0,0,0,,{{\\fad(120,120)}}{speaker_label}")
        events.append(f"Dialogue: 0,{start_str},{end_str},{cid},,0,0,0,,{karaoke_text}")

    out_path.write_text("\n".join(header + events) + "\n", encoding="utf-8")
    return out_path


def _create_badge_png(text: str, accent_hex: str, out_path: Path) -> Path:
    """Render a crisp translucent pop-up card badge PNG with Pillow."""
    font = _load_font(34)
    accent = _hex_to_rgb(accent_hex)

    dummy = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    pad_x, pad_y = 34, 20
    w = max(320, tw + pad_x * 2)
    h = th + pad_y * 2 + 8

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([2, 2, w - 3, h - 3], radius=18, fill=(10, 14, 22, 215), outline=(*accent, 245), width=3)
    draw.text((w // 2, h // 2 - 2), text, fill=(245, 248, 252, 255), font=font, anchor="mm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def _zoompan_expr(motion: str, total_frames: int) -> str:
    n = max(2, total_frames)
    if motion == "zoom_in":
        return f"z='1+0.12*(on/{n})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    if motion == "zoom_out":
        return f"z='1.12-0.12*(on/{n})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    if motion == "pan_left":
        return f"z='1.10':x='(iw-iw/zoom)*(1-on/{n})':y='ih/2-(ih/zoom/2)'"
    if motion == "pan_right":
        return f"z='1.10':x='(iw-iw/zoom)*(on/{n})':y='ih/2-(ih/zoom/2)'"
    # dramatic_push
    return f"z='1+0.18*(on/{n})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"


def _render_scene_clip(
    scene: SceneItem,
    frame_path: Path,
    duration_sec: float,
    accent_color: str,
    clip_path: Path,
    fps: int = 30,
) -> None:
    """Render an animated 1080x1920 30fps scene clip with camera motion and optional spring badge."""
    total_frames = max(1, int(round(duration_sec * fps)))
    exact_dur = total_frames / float(fps)
    zp = _zoompan_expr(scene.camera_motion, total_frames)

    base_vf = (
        f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
        f"zoompan={zp}:d={total_frames}:s=1080x1920:fps={fps},"
        "vignette=PI/4.5"
    )

    if scene.card_badge:
        badge_path = clip_path.with_name(f"badge_{scene.scene_id:02d}.png")
        _create_badge_png(scene.card_badge, accent_color, badge_path)
        # Spring overshoot entrance from top (-160 -> 130px)
        filter_complex = (
            f"[0:v]{base_vf}[bg];"
            f"[bg][1:v]overlay=x='(W-w)/2':y='if(lt(t,0.65), 130 - 240*exp(-7.5*t)*cos(13*t), 130)'"
            f":enable='between(t,0.05,{max(0.5, exact_dur - 0.15):.3f})'[v]"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(frame_path),
            "-loop",
            "1",
            "-t",
            f"{exact_dur:.3f}",
            "-i",
            str(badge_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-t",
            f"{exact_dur:.3f}",
            "-r",
            str(fps),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(clip_path),
        ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(frame_path),
            "-vf",
            base_vf,
            "-t",
            f"{exact_dur:.3f}",
            "-r",
            str(fps),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(clip_path),
        ]

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Sahne {scene.scene_id} klip render hatası: {proc.stderr[-600:]}")


def _create_thumbnail(scene1_frame: Path, episode_number: int, title: str, out_path: Path) -> None:
    """Create 1080x1920 episode thumbnail from Scene 1."""
    img = Image.open(scene1_frame).convert("RGBA")
    img = img.resize((1080, 1920), Image.Resampling.LANCZOS)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle([0, 140, 1080, 420], fill=(8, 12, 20, 185))

    font_ep = _load_font(42)
    font_title = _load_font(64)
    draw.text((540, 210), f"SİS APARTMANI • BÖLÜM {episode_number}", fill=(245, 196, 81, 255), font=font_ep, anchor="mm")
    draw.text((540, 310), title.upper(), fill=(245, 248, 252, 255), font=font_title, anchor="mm")

    out = Image.alpha_composite(img, overlay).convert("RGB")
    out.save(out_path, "PNG")


def run_qa(
    video_path: Path,
    script: EpisodeScript,
    timing: dict,
    qa_path: Path,
) -> dict:
    """Run automated ffprobe + rule checks and write qa_report.json."""
    bible = load_series_bible()
    rules = bible["format_rules"]

    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe hatası: {proc.stderr}")

    info = json.loads(proc.stdout)
    streams = info.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width = int(v_stream["width"]) if v_stream else 0
    height = int(v_stream["height"]) if v_stream else 0
    duration_sec = round(float(info["format"]["duration"]), 3)
    file_size_bytes = video_path.stat().st_size if video_path.exists() else 0

    checks = {
        "resolution_1080x1920": width == int(rules["width"]) and height == int(rules["height"]),
        "scene_count_9": len(script.scenes) == int(rules["scene_count"]) and timing["scene_count"] == 9,
        "duration_in_viral_window": float(rules["min_duration_sec"]) <= duration_sec <= float(rules["max_duration_sec"]),
        "has_audio_stream": a_stream is not None,
        "file_size_valid": file_size_bytes > 100_000,
    }
    passed = all(checks.values())

    report = {
        "passed": passed,
        "episode_number": script.episode_number,
        "video_path": str(video_path),
        "width": width,
        "height": height,
        "duration_sec": duration_sec,
        "scene_count": len(script.scenes),
        "file_size_bytes": file_size_bytes,
        "checks": checks,
    }
    save_json(qa_path, report)
    if not passed:
        raise RuntimeError(f"QA kontrolü başarısız oldu: {json.dumps(checks, ensure_ascii=False)}")
    return report


def render_episode(
    script: EpisodeScript,
    episode_dir: Path,
    frame_paths: list[Path],
    timing: dict,
) -> dict:
    """Assemble clips, voice tracks, ambient BGM, and ASS subtitles into final_short.mp4."""
    bible = load_series_bible()
    characters = load_characters()
    fps = int(bible["format_rules"]["fps"])

    clips_dir = episode_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    ass_path = generate_ass_subtitles(timing, episode_dir / "subtitles.ass")

    clip_paths: list[Path] = []
    wav_paths: list[Path] = []
    for scene, frame_path, seg in zip(script.scenes, frame_paths, timing["segments"]):
        clip_path = clips_dir / f"clip_{scene.scene_id:02d}.mp4"
        accent = characters[scene.speaker_id].get("accent_color", "#F5C451")
        _render_scene_clip(
            scene=scene,
            frame_path=frame_path,
            duration_sec=float(seg["duration_sec"]),
            accent_color=accent,
            clip_path=clip_path,
            fps=fps,
        )
        clip_paths.append(clip_path)
        wav_paths.append(Path(seg["wav_path"]))

    # Concat lists using relative/forward-slash paths inside clips_dir
    v_list = clips_dir / "concat_video.txt"
    v_list.write_text(
        "\n".join(f"file '{p.name}'" for p in clip_paths) + "\n",
        encoding="utf-8",
    )
    a_list = clips_dir / "concat_audio.txt"
    a_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in wav_paths) + "\n",
        encoding="utf-8",
    )

    merged_video = clips_dir / "merged_video.mp4"
    merged_voice = clips_dir / "merged_voice.wav"

    proc_v = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(v_list),
            "-c",
            "copy",
            str(merged_video),
        ],
        capture_output=True,
        text=True,
    )
    if proc_v.returncode != 0:
        raise RuntimeError(f"Video birleştirme hatası: {proc_v.stderr[-500:]}")

    proc_a = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(a_list),
            "-c:a",
            "pcm_s16le",
            str(merged_voice),
        ],
        capture_output=True,
        text=True,
    )
    if proc_a.returncode != 0:
        raise RuntimeError(f"Ses birleştirme hatası: {proc_a.stderr[-500:]}")

    final_video = episode_dir / "final_short.mp4"
    total_dur = float(timing["total_duration_sec"])
    fade_start = max(0.5, total_dur - 1.8)

    # Run inside episode_dir so ass=subtitles.ass needs no Windows drive colon escaping
    if BGM_PATH.exists():
        audio_filter = (
            "[1:a]volume=1.0[voice];"
            f"[2:a]aloop=loop=-1:size=2400000,atrim=0:{total_dur:.3f},"
            f"afade=t=in:st=0:d=0.8,afade=t=out:st={fade_start:.3f}:d=1.8,volume=0.14[bgm];"
            "[voice][bgm]amix=inputs=2:duration=first:dropout_transition=1,alimiter=limit=0.95[aout]"
        )
        cmd_final = [
            "ffmpeg",
            "-y",
            "-i",
            merged_video.relative_to(episode_dir).as_posix(),
            "-i",
            merged_voice.relative_to(episode_dir).as_posix(),
            "-i",
            str(BGM_PATH),
            "-filter_complex",
            f"[0:v]ass={ass_path.name}[vout];{audio_filter}",
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            final_video.name,
        ]
    else:
        cmd_final = [
            "ffmpeg",
            "-y",
            "-i",
            merged_video.relative_to(episode_dir).as_posix(),
            "-i",
            merged_voice.relative_to(episode_dir).as_posix(),
            "-vf",
            f"ass={ass_path.name}",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            final_video.name,
        ]

    proc_final = subprocess.run(cmd_final, cwd=str(episode_dir), capture_output=True, text=True)
    if proc_final.returncode != 0:
        raise RuntimeError(f"Final video render hatası: {proc_final.stderr[-700:]}")

    thumb_path = episode_dir / "thumbnail.png"
    _create_thumbnail(frame_paths[0], script.episode_number, script.title, thumb_path)

    qa_report = run_qa(
        video_path=final_video,
        script=script,
        timing=timing,
        qa_path=episode_dir / "qa_report.json",
    )
    qa_report["thumbnail_path"] = str(thumb_path)
    qa_report["subtitles_path"] = str(ass_path)
    return qa_report
