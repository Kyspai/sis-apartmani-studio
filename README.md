# SİS APARTMANI — Otonom Hikayeli YouTube Shorts Stüdyosu

Bölümler arası **karakter yüzü/kıyafeti**, **karakter sesi** ve **hikaye hafızası** sürekliliğini koruyan tam otomatik dikey (9:16) gizem/gerilim YouTube Shorts üretim ve yayın sistemi.

## Kilitli Kadro (`bible/characters.json`)
| Karakter | ID | Sabit Ses (Gemini 3.8 TTS) | Kilitli Görünüm |
|---|---|---|---|
| Anlatıcı | `anlatici` | `Sadaltager` | Dış ses |
| Dedektif Demir Kaya | `demir` | `Fenrir` | Kömür grisi trençkot, bordo boğazlı kazak, kaş izi |
| Selin Arslan | `selin` | `Kore` | Hardal sarısı parka, yuvarlak kaplumbağa kabuğu gözlük, kamera çantası |
| Bay Kuzgun | `kuzgun` | `Charon` | Zümrüt-siyah kapıcı paltosu, siyah deri eldiven, pirinç anahtar halkası |

## Kurulum
1. Bağımlılıkları kontrol edin:
   ```powershell
   pip install -r requirements.txt
   ```
2. `.env.example` dosyasını `.env` olarak kopyalayıp `GEMINI_API_KEY` değerini girin.
3. (Otomatik YouTube yayını için) Google Cloud Console'dan Desktop App OAuth2 `client_secret.json` indirip `secrets/client_secret.json` içine koyun ve bir kez giriş yapın:
   ```powershell
   python src/auth_youtube.py
   ```

## Kullanım Komutları
- **Durum kontrolü:**
  ```powershell
  python src/autopilot.py status
  ```
- **Çevrimdışı test (API anahtarsız tam render & QA doğrulaması):**
  ```powershell
  python src/autopilot.py init --mock
  python src/autopilot.py produce --mock
  ```
- **Gerçek kilitli karakter referanslarını üretme (tek seferlik):**
  ```powershell
  python src/autopilot.py init
  ```
- **Yeni bölüm üretme (QA + hikaye hafızası güncellemesi):**
  ```powershell
  python src/autopilot.py produce
  ```
- **Tek komutta üret + YouTube Shorts'a yükle:**
  ```powershell
  python src/autopilot.py run-cycle --publish --privacy public
  ```
- **Günlük otomatik Windows zamanlayıcı kurulumu:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts/setup_scheduler.ps1 -DailyTime "19:00" -Privacy "public"
  ```

## GitHub Actions (Bulut Otomasyonu — PC Kapalıyken)
Bu repo `.github/workflows/daily-episode.yml` üzerinden **her gün 19:00 TR (16:00 UTC)** saatinde otomatik çalışacak şekilde hazırdır; tüm API anahtarları repo dışında **GitHub Actions Secrets** içinde saklanır (`.env` ve `secrets/` asla GitHub'a yüklenmez).

### Gerekli GitHub Repository Secrets (`Settings -> Secrets and variables -> Actions`)
- `GEMINI_API_KEY`: Senaryo, görsel ve karakter sesleri için Gemini API anahtarı (**Paid Tier** önerilir; Free Tier'da `nano-banana-2.1` görsel kotası kapalıdır ve TTS günde 10 istekle sınırlıdır).
- `YOUTUBE_CLIENT_SECRET_JSON` *(opsiyonel)*: Google Cloud OAuth2 `client_secret.json` içeriği.
- `YOUTUBE_TOKEN_JSON` *(opsiyonel)*: Yerelde bir kez `python src/auth_youtube.py` çalıştırılıp üretilen `secrets/youtube_token.json` içeriği. Bu iki secret eklendiğinde zamanlanmış görev videoyu otomatik olarak YouTube Shorts'a yükler ve `state/story_memory.json` dosyasını repoda günceller.

## Yeni Dizi / Karakter Özelleştirme
- Görsel tarz, sahne sayısı ve süre sınırları için `bible/series_bible.json` dosyasını düzenleyin.
- Yeni karakter eklemek veya kıyafet/ses değiştirmek için `bible/characters.json` dosyasını güncelleyip `python src/autopilot.py init --force` çalıştırın.
- Hikaye akışını yönlendirmek için `state/story_memory.json` içindeki `active_clues` ve `open_cliffhanger` alanlarını düzenleyebilirsiniz.
