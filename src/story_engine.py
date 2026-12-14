"""Serialized story continuity engine for SİS APARTMANI."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from src.config import (
    STORY_MEMORY_PATH,
    TEXT_MODEL,
    get_genai_client,
    load_characters,
    load_series_bible,
    load_story_memory,
    save_json,
)

CameraMotion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "dramatic_push"]


class SceneItem(BaseModel):
    scene_id: int = Field(ge=1, le=9)
    speaker_id: str
    emotion_style: str = Field(min_length=3, max_length=160)
    text: str = Field(min_length=8, max_length=220)
    characters_in_frame: list[str] = Field(default_factory=list)
    camera_motion: CameraMotion
    scene_visual_prompt: str = Field(min_length=20, max_length=700)
    card_badge: str | None = Field(default=None, max_length=42)

    @field_validator("text")
    @classmethod
    def check_sentence_length(cls, value: str) -> str:
        words = value.strip().split()
        if len(words) < 4 or len(words) > 22:
            raise ValueError(f"Cümle 4-22 kelime arasında olmalı (şu an {len(words)}): {value}")
        return value.strip()


class MemoryUpdate(BaseModel):
    episode_summary: str = Field(min_length=15, max_length=400)
    new_clues: list[str] = Field(default_factory=list)
    resolved_clues: list[str] = Field(default_factory=list)
    open_cliffhanger: str = Field(min_length=10, max_length=300)
    character_states: dict[str, str] = Field(default_factory=dict)


class EpisodeScript(BaseModel):
    episode_number: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=80)
    youtube_title: str = Field(min_length=10, max_length=100)
    youtube_description: str = Field(min_length=20, max_length=1500)
    tags: list[str] = Field(min_length=3, max_length=15)
    scenes: list[SceneItem]
    memory_update: MemoryUpdate

    @model_validator(mode="after")
    def validate_scenes_and_cast(self) -> "EpisodeScript":
        characters = load_characters()
        valid_speakers = set(characters.keys())
        visual_chars = {cid for cid, c in characters.items() if c.get("is_visual", False)}

        if len(self.scenes) != 9:
            raise ValueError(f"Tam olarak 9 sahne olmalı, gelen: {len(self.scenes)}")

        for idx, scene in enumerate(self.scenes, start=1):
            if scene.scene_id != idx:
                raise ValueError(f"Sahne ID sıralı olmalı ({idx} beklenirken {scene.scene_id})")
            if scene.speaker_id not in valid_speakers:
                raise ValueError(f"Geçersiz speaker_id: {scene.speaker_id}")
            for cid in scene.characters_in_frame:
                if cid not in visual_chars:
                    raise ValueError(f"Görsel karakter değil veya tanımsız: {cid}")

        return self


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return cleaned


def _build_mock_episode(episode_number: int) -> EpisodeScript:
    """Return a rich Episode 1 script featuring all 4 locked characters across 9 scenes."""
    return EpisodeScript(
        episode_number=episode_number,
        title="7. Katın Anahtarı",
        youtube_title=f"Sis Apartmanı #{episode_number}: 7. Katın Anahtarı #Shorts",
        youtube_description=(
            f"SİS APARTMANI — Bölüm {episode_number}: 7. Katın Anahtarı.\n\n"
            "Dedektif Demir Kaya ve gazeteci Selin Arslan, haritada bile görünmeyen Sis Apartmanı'na girer. "
            "Ama kapıcı Bay Kuzgun'un cebindeki bakır anahtar, kayıp kiracılardan çok daha eski bir sırrı saklamaktadır.\n\n"
            "Devamı bir sonraki bölümde! #Shorts #Gizem #Gerilim #Hikaye #SisApartmani"
        ),
        tags=[
            "Shorts",
            "SisApartmani",
            "Gizem",
            "Gerilim",
            "TürkçeHikaye",
            "Dedektif",
            "KısaHikaye",
            "Animasyon",
        ],
        scenes=[
            SceneItem(
                scene_id=1,
                speaker_id="anlatici",
                emotion_style="karanlık, merak uyandırıcı ve gerilimli açılış tonu",
                text="İstanbul'un sisli arka sokağındaki bu apartman hiçbir haritada görünmüyordu.",
                characters_in_frame=["demir", "selin"],
                camera_motion="zoom_in",
                scene_visual_prompt=(
                    "Wide low-angle shot of an eerie 7-story neo-noir stone apartment building shrouded in thick teal night mist. "
                    "Wet cobblestone street reflecting warm amber streetlamps. Detective Demir Kaya and journalist Selin Arslan stand before the wrought-iron gate."
                ),
                card_badge=f"SİS APARTMANI • BÖLÜM {episode_number}",
            ),
            SceneItem(
                scene_id=2,
                speaker_id="selin",
                emotion_style="tedirgin ama meraklı, hafif fısıltılı gazeteci tonu",
                text="Demir, burada yaşayan son üç kiracı da aynı gece kaybolmuş.",
                characters_in_frame=["selin", "demir"],
                camera_motion="pan_right",
                scene_visual_prompt=(
                    "Medium two-shot inside the dim marble lobby of the old apartment building. "
                    "Selin Arslan holds up her vintage camera showing a blurry clue photo to Detective Demir Kaya under flickering brass sconces."
                ),
                card_badge=None,
            ),
            SceneItem(
                scene_id=3,
                speaker_id="demir",
                emotion_style="soğukkanlı, alçak sesli, kararlı dedektif tonu",
                text="Bak şuraya, asansörde yedinci kat düğmesi bile yok.",
                characters_in_frame=["demir"],
                camera_motion="dramatic_push",
                scene_visual_prompt=(
                    "Close-up over-the-shoulder shot of Detective Demir Kaya examining an antique ornate brass elevator panel. "
                    "The buttons clearly go only from 1 to 6, with a scratched hollow slot where number 7 should be, warm amber highlights."
                ),
                card_badge="İPUCU #1",
            ),
            SceneItem(
                scene_id=4,
                speaker_id="anlatici",
                emotion_style="gerilimi yükselten, ağır tempolu belgesel tonu",
                text="Tam o anda gölgelerin içinden soğuk bir metal sesi yükseldi.",
                characters_in_frame=["kuzgun"],
                camera_motion="zoom_out",
                scene_visual_prompt=(
                    "Dramatic silhouette emerging from deep teal shadows at the end of a long checkered marble hallway. "
                    "Bay Kuzgun steps slowly into a shaft of amber light, heavy brass key ring glinting at his belt."
                ),
                card_badge=None,
            ),
            SceneItem(
                scene_id=5,
                speaker_id="kuzgun",
                emotion_style="fısıltılı, ürpertici, alaycı ve bilmece gibi",
                text="Bazı katlara çıkmak için düğmeye değil, davete ihtiyacınız vardır.",
                characters_in_frame=["kuzgun"],
                camera_motion="zoom_in",
                scene_visual_prompt=(
                    "Tight dramatic portrait of Bay Kuzgun in dark emerald-black coat and leather gloves, "
                    "half his gaunt face lit by cold moonlight, faint enigmatic half-smile, holding up an unmarked copper key."
                ),
                card_badge=None,
            ),
            SceneItem(
                scene_id=6,
                speaker_id="selin",
                emotion_style="şaşkın, hızlı nefesli ve gergin",
                text="Elindeki o bakır anahtar kayıp dosyasındaki çizimle birebir aynı!",
                characters_in_frame=["selin"],
                camera_motion="dramatic_push",
                scene_visual_prompt=(
                    "Expressive close-up of Selin Arslan widening her eyes behind round tortoiseshell glasses, "
                    "holding an old yellowed case sketch up beside her face in the misty corridor."
                ),
                card_badge="DOSYA EŞLEŞMESİ",
            ),
            SceneItem(
                scene_id=7,
                speaker_id="demir",
                emotion_style="sert, sorgulayıcı, otoriter dedektif sesi",
                text="O anahtarı bize ver Kuzgun, yukarıda ne saklıyorsun?",
                characters_in_frame=["demir", "kuzgun"],
                camera_motion="pan_left",
                scene_visual_prompt=(
                    "Tense confrontation shot in the narrow mist-filled stairwell: Detective Demir Kaya steps forward blocking Bay Kuzgun's path, "
                    "strong teal and amber rim lighting cutting across both characters' faces."
                ),
                card_badge=None,
            ),
            SceneItem(
                scene_id=8,
                speaker_id="anlatici",
                emotion_style="hızlı, çarpıcı, şok anını vurgulayan ton",
                text="Kapıcı gülümsedi ve asansörün kapısı kendi kendine açılıverdi.",
                characters_in_frame=["demir", "selin", "kuzgun"],
                camera_motion="zoom_out",
                scene_visual_prompt=(
                    "Wide dramatic shot of the antique brass elevator doors sliding open by themselves, "
                    "pouring thick glowing mist onto the lobby floor as Demir, Selin, and Kuzgun stare into the dark shaft."
                ),
                card_badge=None,
            ),
            SceneItem(
                scene_id=9,
                speaker_id="kuzgun",
                emotion_style="derin fısıltı, tüyler ürperten bölüm sonu vurgusu",
                text="Yedinci kat sizi zaten bekliyordu... ama hanginiz geri dönebilecek?",
                characters_in_frame=["kuzgun"],
                camera_motion="dramatic_push",
                scene_visual_prompt=(
                    "Extreme cinematic close-up of Bay Kuzgun stepping backwards into the misty elevator shadow as the doors begin closing, "
                    "golden '7' engraving suddenly glowing faintly above the brass doorframe."
                ),
                card_badge="DEVAMI BÖLÜM 2'DE",
            ),
        ],
        memory_update=MemoryUpdate(
            episode_summary=(
                "Demir ve Selin Sis Apartmanı'na girdi. Asansörde 7. kat düğmesi olmadığını gördüler. "
                "Kapıcı Bay Kuzgun elinde kayıp dosyasındaki çizimle eşleşen bakır bir anahtarla ortaya çıktı; "
                "asansör kapısı kendiliğinden açıldı ve kapının üstünde gizli '7' işareti parladı."
            ),
            new_clues=[
                "Bay Kuzgun'un belindeki bakır anahtar kayıp dosyasındaki çizimle birebir aynı",
                "Asansörün üstünde yalnızca karanlıkta parlayan gizli bir 7 sembolü var",
            ],
            resolved_clues=[],
            open_cliffhanger=(
                "Asansör kapısı kendiliğinden açıldı ve Bay Kuzgun gölgelerin içinden 'Hanginiz geri dönebilecek?' dedi; "
                "Demir ve Selin 7. kata çıkıp çıkmamaya karar vermek zorundadır."
            ),
            character_states={
                "demir": "Asansör kapısının önünde tetikte, Kuzgun'dan şüpheleniyor.",
                "selin": "Anahtarı ve parlayan 7 işaretini fotoğraflamaya çalışıyor.",
                "kuzgun": "Asansörün gölgeli eşiğinde durmuş ikiliyi 7. kata davet ediyor.",
            },
        ),
    )


def _build_story_prompt(bible: dict, characters: dict, memory: dict, episode_number: int) -> str:
    cast_summary = []
    for cid, c in characters.items():
        cast_summary.append(
            f"- `{cid}` ({c['name']} | {c['role']} | is_visual={c['is_visual']} | kişilik: {c['personality']})"
        )

    recent_eps = memory.get("episodes", [])[-4:]
    recent_text = json.dumps(recent_eps, ensure_ascii=False, indent=2) if recent_eps else "[] (Bu ilk bölüm!)"

    return f"""Sen '{bible['series_title']}' adlı Türkçe dikey gizem/gerilim YouTube Shorts dizisinin baş senaristisin.

DİZİ EVRENİ:
- Tür: {bible['genre']}
- Mekan: {bible['setting']['location']}
- Atmosfer: {bible['setting']['atmosphere']}
- Ana Hikaye: {memory['premise']}

KİLİTLİ KARAKTER KADROSU (ASLA YENİ KARAKTER EKLEME, İSİMLERİ DEĞİŞTİRME):
{chr(10).join(cast_summary)}

MEVCUT HİKAYE HAFIZASI (Bölüm {episode_number} için devamlılık):
- Aktif İpuçları: {json.dumps(memory.get('active_clues', []), ensure_ascii=False)}
- Açık Kalan Merak Unsuru (Cliffhanger): {memory.get('open_cliffhanger', '')}
- Karakterlerin Son Durumu: {json.dumps(memory.get('character_states', {}), ensure_ascii=False)}
- Son Bölümler Özeti: {recent_text}

ZORUNLU FORMAT KURALLARI:
1. Tam olarak **9 sahne** (`scene_id` 1..9) üret. Her cümle/sahne yeni bir görsel kare olacak.
2. Toplam ses süresi 33–43 saniye arasında olmalı. Bu yüzden her sahnenin `text` alanı **tek, vurucu, sıkı tempolu Türkçe bir cümle (6–10 kelime, en fazla 65 karakter)** olsun ve `emotion_style` içinde asla "yavaş" veya "ağır" kelimelerini kullanma.
3. Diyaloglar karakterlerin sabit kişiliklerine uygun olsun; `anlatici` atmosferi ve geçişleri kursun, diğer sahnelerde `demir`, `selin`, `kuzgun` doğrudan kendi sesiyle konuşsun.
4. `characters_in_frame` sadece `is_visual=true` olan karakterleri (`demir`, `selin`, `kuzgun`) içerebilir. Anlatıcı (`anlatici`) görsel değildir, asla `characters_in_frame` listesine ekleme!
5. `scene_visual_prompt` alanı **İngilizce** yazılmalı, sahnenin kamera açısını, mekanını, ışıklandırmasını ve karedeki karakterlerin eylemini betimlemeli (kıyafet/yüz tarifi yazma, o referans görsellerden gelecek; sadece karakter adını ve ne yaptığını yaz).
6. `camera_motion` değeri sadece şunlardan biri olabilir: `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `dramatic_push`.
7. Sahne 1'de `card_badge` olarak `"SİS APARTMANI • BÖLÜM {episode_number}"` kullan; Sahne 9 güçlü bir cliffhanger ile bitsin (`card_badge`: `"DEVAMI SONRAKİ BÖLÜMDE"`). Ara sahnelerde en fazla 1-2 ipucu kartı kullan, diğerleri `null` olsun.
8. `youtube_title` içinde `#Shorts` geçsin ve 90 karakteri geçmesin.

ÇIKTI FORMATI:
Sadece ve sadece geçerli bir JSON objesi döndür (markdown veya açıklama ekleme). Şema:
{{
  "episode_number": {episode_number},
  "title": "Bölüm Adı",
  "youtube_title": "Sis Apartmanı #{episode_number}: ... #Shorts",
  "youtube_description": "Açıklama ve hashtagler...",
  "tags": ["Shorts", "SisApartmani", "Gizem", "Gerilim"],
  "scenes": [
    {{
      "scene_id": 1,
      "speaker_id": "anlatici",
      "emotion_style": "Türkçe duygu/okuma tonu",
      "text": "8-14 kelimelik vurucu Türkçe cümle.",
      "characters_in_frame": ["demir", "selin"],
      "camera_motion": "zoom_in",
      "scene_visual_prompt": "English cinematic 9:16 scene description...",
      "card_badge": "SİS APARTMANI • BÖLÜM {episode_number}"
    }}
  ],
  "memory_update": {{
    "episode_summary": "Bu bölümde olanların 2-3 cümlelik özeti.",
    "new_clues": ["varsa yeni ipucu"],
    "resolved_clues": [],
    "open_cliffhanger": "Bölüm sonu merak sorusu/olayı.",
    "character_states": {{
      "demir": "yeni durum",
      "selin": "yeni durum",
      "kuzgun": "yeni durum"
    }}
  }}
}}"""


def generate_episode_script(
    episode_number: int | None = None,
    out_path: Path | None = None,
    mock: bool = False,
) -> EpisodeScript:
    """Generate and validate the next episode script from persistent story memory."""
    bible = load_series_bible()
    characters = load_characters()
    memory = load_story_memory()
    ep_num = episode_number or int(memory["next_episode_number"])

    if mock:
        script = _build_mock_episode(ep_num)
    else:
        client = get_genai_client(beta=False)
        prompt = _build_story_prompt(bible, characters, memory, ep_num)
        last_err: Exception | None = None
        script = None

        for attempt in range(2):
            retry_note = (
                f"\n\nÖNCEKİ DENEMEDE HATA OLDU ({last_err}). Lütfen şemaya %100 uygun saf JSON döndür."
                if last_err
                else ""
            )
            interaction = client.interactions.create(
                model=TEXT_MODEL,
                input=prompt + retry_note,
            )
            raw_text = interaction.output_text or ""
            try:
                script = EpisodeScript.model_validate_json(_strip_json_fences(raw_text))
                break
            except Exception as exc:
                last_err = exc

        if script is None:
            raise RuntimeError(f"Senaryo JSON doğrulamasından geçemedi: {last_err}")

    if out_path is not None:
        save_json(out_path, script.model_dump())
    return script


def commit_memory(script: EpisodeScript) -> dict:
    """Persist episode outcome into story_memory.json after QA passes."""
    memory = load_story_memory()
    existing_nums = {ep["episode_number"] for ep in memory.get("episodes", [])}
    if script.episode_number not in existing_nums:
        memory.setdefault("episodes", []).append(
            {
                "episode_number": script.episode_number,
                "title": script.title,
                "summary": script.memory_update.episode_summary,
                "cliffhanger": script.memory_update.open_cliffhanger,
            }
        )

    active = list(memory.get("active_clues", []))
    resolved_set = set(script.memory_update.resolved_clues)
    active = [c for c in active if c not in resolved_set]
    for clue in script.memory_update.new_clues:
        if clue and clue not in active:
            active.append(clue)

    memory["active_clues"] = active
    memory["open_cliffhanger"] = script.memory_update.open_cliffhanger
    if script.memory_update.character_states:
        memory["character_states"].update(script.memory_update.character_states)
    memory["next_episode_number"] = max(int(memory["next_episode_number"]), script.episode_number + 1)

    save_json(STORY_MEMORY_PATH, memory)
    return memory
