"""Character-locked voice generator using Gemini 3.8 TTS with fail-fast 429 fallback and viral pacing guard."""

from __future__ import annotations

import base64
import json
import math
import os
import re
import struct
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

from src.config import TTS_FALLBACK_MODEL, TTS_MODEL, load_characters, save_json
from src.story_engine import EpisodeScript, SceneItem


def _measure_wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return round(frames / float(rate), 3)


def _create_mock_speech_wav(scene: SceneItem, characters: dict, out_path: Path) -> float:
    """Create a realistic spoken-cadence placeholder WAV proportional to Turkish word count."""
    word_count = max(4, len(scene.text.split()))
    duration_sec = round(min(4.8, max(3.3, word_count / 2.55)), 3)
    sample_rate = 24000
    total_samples = int(duration_sec * sample_rate)

    pitch_map = {
        "anlatici": 135.0,
        "demir": 105.0,
        "selin": 215.0,
        "kuzgun": 92.0,
    }
    base_freq = pitch_map.get(scene.speaker_id, 150.0)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    frames = bytearray()
    syllable_rate = 4.2
    for i in range(total_samples):
        t = i / sample_rate
        env = 0.5 + 0.5 * math.sin(2 * math.pi * syllable_rate * t)
        edge = min(1.0, t / 0.08, max(0.0, (duration_sec - t) / 0.08))
        sample_val = int(4200 * env * edge * math.sin(2 * math.pi * base_freq * t))
        frames.extend(struct.pack("<h", max(-32767, min(32767, sample_val))))

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

    return _measure_wav_duration(out_path)


def _normalize_and_trim_wav(raw_wav: Path, clean_wav: Path) -> None:
    """Convert TTS WAV to 24kHz mono PCM16 and trim excess leading/trailing silence."""
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(raw_wav),
        "-af",
        "silenceremove=start_periods=1:start_duration=0.05:start_threshold=-45dB,"
        "areverse,silenceremove=start_periods=1:start_duration=0.05:start_threshold=-45dB,areverse,"
        "apad=pad_dur=0.14",
        "-ar",
        "24000",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(clean_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"WAV normalizasyon hatası: {proc.stderr[-400:]}")


def _apply_uniform_tempo(wav_path: Path, tempo: float) -> float:
    """Apply gentle uniform atempo speed-up so episode runtime stays inside viral window."""
    tmp_wav = wav_path.with_name(f"{wav_path.stem}_tempo.wav")
    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(wav_path),
            "-af",
            f"atempo={tempo:.4f}",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(tmp_wav),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Tempo ayarlama hatası: {proc.stderr[-400:]}")
    tmp_wav.replace(wav_path)
    return _measure_wav_duration(wav_path)


def _call_tts_rest(model: str, text: str, style: str, voice: str, api_key: str) -> bytes:
    """Call Gemini 3.8 TTS via REST with fail-fast HTTP 429 handling."""
    payload = json.dumps(
        {
            "model": model,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": style,
                                }
                            ],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio"},
            "generation_config": {
                "speech_config": [{"voice": voice}],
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
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    b64_audio = None
    for step in data.get("steps", []):
        if step.get("type") == "model_output":
            for item in step.get("content", []):
                if item.get("type") == "audio" and item.get("data"):
                    b64_audio = item["data"]
    if not b64_audio:
        raise RuntimeError("Boş ses yanıtı döndü.")
    return base64.b64decode(b64_audio)


def _generate_live_tts_wav(
    scene: SceneItem,
    characters: dict,
    out_path: Path,
    active_model: str,
) -> tuple[float, str]:
    """Synthesize a single scene line with locked voice; fail fast on 429 and fall back cleanly."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY bulunamadı.")

    char_cfg = characters[scene.speaker_id]
    locked_voice = char_cfg["voice"]
    combined_style = f"{char_cfg['voice_style']}; {scene.emotion_style}"
    raw_path = out_path.with_name(f"{out_path.stem}_raw.wav")

    model_to_use = active_model
    last_err: Exception | None = None
    for attempt in range(4):
        try:
            wav_bytes = _call_tts_rest(model_to_use, scene.text, combined_style, locked_voice, api_key)
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_bytes(wav_bytes)
            _normalize_and_trim_wav(raw_path, out_path)
            raw_path.unlink(missing_ok=True)
            return _measure_wav_duration(out_path), model_to_use
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            if exc.code == 429 and model_to_use != TTS_FALLBACK_MODEL:
                print(f"[TTS] {model_to_use} 429 limitine takıldı -> {TTS_FALLBACK_MODEL} modeline geçiliyor.")
                model_to_use = TTS_FALLBACK_MODEL
                continue
            last_err = RuntimeError(f"HTTP {exc.code}: {body[:260]}")
            if exc.code == 429:
                is_rpm = ("per minute" in body.lower()) and ("per day" not in body.lower()) and ("limit: 0" not in body.lower())
                if is_rpm and attempt < 3:
                    m = re.search(r"retry in\s+(\d+)s", body, flags=re.IGNORECASE)
                    wait_s = min(65, (int(m.group(1)) if m else 20) + 2)
                    print(f"[TTS] Free Tier RPM limiti (3/dk); {wait_s}s beklenip devam ediliyor...")
                    time.sleep(wait_s)
                    continue
                break
        except Exception as exc:
            last_err = exc
        if attempt < 3:
            time.sleep(2)

    raise RuntimeError(f"Sahne {scene.scene_id} sesi üretilemedi ({locked_voice}, {model_to_use}): {last_err}")


def generate_episode_voices(
    script: EpisodeScript,
    episode_dir: Path,
    mock: bool = False,
    force: bool = False,
) -> dict:
    """Generate locked-voice WAVs for all 9 scenes, enforce viral duration, and write timing.json."""
    characters = load_characters()
    audio_dir = episode_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    active_model = TTS_MODEL
    segments: list[dict] = []

    for scene in script.scenes:
        wav_path = audio_dir / f"scene_{scene.scene_id:02d}.wav"
        char_cfg = characters[scene.speaker_id]

        if wav_path.exists() and not force:
            dur = _measure_wav_duration(wav_path)
        elif mock:
            dur = _create_mock_speech_wav(scene, characters, wav_path)
        else:
            print(f"[TTS] Sahne {scene.scene_id}/9 ({char_cfg['name']} -> {char_cfg['voice']} | {active_model})...")
            dur, used_model = _generate_live_tts_wav(scene, characters, wav_path, active_model)
            active_model = used_model

        segments.append(
            {
                "scene_id": scene.scene_id,
                "speaker_id": scene.speaker_id,
                "speaker_name": char_cfg["name"],
                "voice": char_cfg["voice"],
                "accent_color": char_cfg["accent_color"],
                "text": scene.text,
                "wav_path": str(wav_path),
                "duration_sec": dur,
            }
        )

    raw_total = round(sum(s["duration_sec"] for s in segments), 3)
    if raw_total > 44.0:
        tempo = min(1.25, raw_total / 42.0)
        print(f"[TTS] Toplam süre {raw_total}s > 44.0s; tüm sahnelere sabit tempo ({tempo:.3f}x) uygulanıyor...")
        for seg in segments:
            seg["duration_sec"] = _apply_uniform_tempo(Path(seg["wav_path"]), tempo)

    cursor = 0.0
    for seg in segments:
        start = round(cursor, 3)
        end = round(cursor + float(seg["duration_sec"]), 3)
        cursor = end
        seg["start_sec"] = start
        seg["end_sec"] = end

    timing = {
        "episode_number": script.episode_number,
        "tts_model": "mock" if mock else active_model,
        "total_duration_sec": round(cursor, 3),
        "scene_count": len(segments),
        "segments": segments,
    }
    save_json(audio_dir / "timing.json", timing)
    return timing
