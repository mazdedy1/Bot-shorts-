# Pabrik Shorts
1. Upload SEMUA isi zip ke repo (termasuk folder .github).
2. Settings > Secrets and variables > Actions > New repository secret: GEMINI_API_KEY (dari Google AI Studio).
3. Actions > Buat Short > Run workflow. Pertama kali centang "Tes cepat" (video pendek tanpa suara).
4. Unduh artefak short-mp4.

Karakter utama: character.json. Musik opsional: assets/music.mp3.
Model lain: env GEMINI_MODEL. Suara: Gemini TTS (1 request per video), waktu subtitle dari faster-whisper.
Ganti suara di character.json (mis. Puck, Fenrir, Leda). Model TTS: env TTS_MODEL.
Repo publik: menit runner standar gratis. Repo privat: render memakai kuota menit.
