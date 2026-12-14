# tareno-anim

Pipeline otomatis: MP3 + karakter GLB + story.json menjadi video animasi 3D MP4.

Dua tahap, dua workflow GitHub Actions:

```
[Generate Hero JSON]  model.glb -> inspect_rig -> Gemini (lihat foto + data rig) -> characters/<hero>/rig.json
[Generate Video]      ffprobe (durasi) -> Gemini (15-30 keyframe) -> lip-sync RMS -> Blender -> FFmpeg
```

Tiap hero punya kemampuan berbeda (ada yang tanpa mulut, tanpa kaki, atau kaku tanpa
tulang). Karena itu profil gerak disimpan per hero di `rig.json`, dan Gemini saat membuat
video hanya boleh memakai kemampuan yang tercatat di sana.

## Struktur

```
.
├── .github/workflows/
│   ├── generate-hero.yml     # buat/perbarui rig.json + preview.png tiap hero
│   └── generate-video.yml    # buat MP4 dari story
├── characters/
│   └── <hero>/
│       ├── model.glb
│       ├── rig.json          # DIBUAT OTOMATIS, jangan diedit tangan
│       ├── overrides.json    # koreksi manual Anda (tidak pernah ditimpa)
│       └── preview.png       # foto tampak depan yang dilihat Gemini
├── scripts/
│   ├── common.py
│   ├── inspect_rig.py        # GLB -> bone, shape key, deteksi kasar -> rig.json
│   ├── generate_profile.py   # rig.json + foto -> Gemini -> movement, mulut, ekspresi, gestur
│   ├── build_timeline.py     # MP3 + story + rig -> Gemini -> timeline.json
│   ├── render_video.py       # Blender: animasi, render, gabung MP3
│   └── make_demo_characters.py
├── stories/<ep>/             # story.json + voice.mp3
├── tests/test_timeline.py
├── requirements.txt
└── README.md
```

`model.glb` demo dibuat otomatis oleh workflow video (tidak ditimpa bila Anda sudah punya).
`voice.mp3` demo hanya nada berdenyut; ganti dengan rekaman Anda.

## Alur kerja harian

1. Taruh `characters/<nama>/model.glb`, push. Workflow **Generate Hero JSON** jalan
   sendiri dan meng-commit `rig.json` + `preview.png` ke folder hero itu.
2. Buka `preview.png` dan `rig.json`. Salah deteksi? Perbaiki lewat `overrides.json` (lihat bawah).
3. Taruh `stories/<ep>/story.json` + `voice.mp3`, push. Workflow **Generate Video** merender
   episode yang berubah dan menyimpan MP4 di Artifacts.

## Mulai cepat (lokal)

Butuh Blender 4.5 LTS, FFmpeg, dan Python 3.10+. Perintah `blender` harus ada di PATH.

```bash
pip install -r requirements.txt
export GEMINI_API_KEY="kunci-anda"

blender -b --python-exit-code 1 -P scripts/make_demo_characters.py
blender -b --python-exit-code 1 -P scripts/inspect_rig.py -- characters/hero_a/model.glb
python scripts/generate_profile.py characters/hero_a            # tambah --mock tanpa API
python scripts/build_timeline.py --story stories/ep001/story.json   # tambah --mock tanpa API
blender -b --python-exit-code 1 -P scripts/render_video.py -- \
  --story stories/ep001/story.json --scale 50 --engine workbench
```

Hasil: `output/ep001.mp4`. Di PowerShell pakai `$env:GEMINI_API_KEY="..."`.

## GitHub Actions

1. Push repo ke GitHub.
2. Settings → Secrets and variables → Actions → tambah secret `GEMINI_API_KEY`.
   Opsional: variable `GEMINI_MODEL` (default `gemini-3.8-flash`).
3. Actions → **Generate Hero JSON** → Run workflow (`hero` = nama folder atau `all`).
   Centang `mock` untuk uji tanpa Gemini. Workflow ini butuh izin menulis; sudah diatur
   `contents: write`.
4. Actions → **Generate Video** → Run workflow. Uji pertama: centang `mock`, `scale` 50,
   `engine` workbench.
5. Unduh MP4 dari Artifacts.

Bila sebuah hero belum punya `rig.json`, workflow video membuatkan profil sementara
(mode mock, tidak di-commit) supaya tidak gagal.

## Isi rig.json

| Field | Arti |
|---|---|
| `height_m`, `scale` | Tinggi akhir = height_m × scale. Semua model dinormalkan ke `height_m` (default 1.7), jadi bola kecil pun jadi setinggi 1,7 m. Ubah di sini. |
| `facing_offset_deg` | Isi 180 bila karakter membelakangi kamera |
| `movement` | `walk` (kaki melangkah), `float` (melayang), `hop` (melompat), `glide` (meluncur, badan menghadap arah), `none` |
| `mouth_type` | `shape` (shape key), `jaw` (bone rahang), `head` (kepala mengangguk saat bicara), `body` (badan bergoyang), `none` |
| `mouth_shape_key`, `mouth_bone` | Target lip-sync untuk `shape` / `jaw` |
| `head_bone`, `leg_bones` | Bone kepala dan kaki (`left_up`, `left_low`, `right_up`, `right_low`) |
| `expression_shape_keys` | Shape key ekspresi yang boleh dipakai |
| `pose_bones`, `bone_hints`, `base_pose` | Bone yang boleh digerakkan, arah rotasinya, dan pose dasar (mis. menurunkan lengan dari T-pose) |
| `capabilities` | `has_legs`, `has_mouth`, `has_face`, `has_arms`, `has_skeleton`: dibaca Gemini agar tidak meminta gerakan mustahil |
| `expressions`, `gestures` | Preset bernama (`senang`, `tunjuk`, `lambai`, ...) berisi rotasi bone dan nilai shape key |

Rotasi ditulis dalam derajat pada sumbu ruang karakter (X samping, Y depan-belakang,
Z atas), bukan sumbu lokal bone. Karakter menghadap -Y (ke kamera) pada rotasi 0.

### Koreksi manual: overrides.json

`rig.json` dibuat ulang tiap workflow hero berjalan, jadi jangan diedit. Taruh koreksi di
`overrides.json`; isinya digabung di atas `rig.json` saat render:

```json
{
  "movement": "float",
  "height_m": 1.4,
  "gestures": { "khas": { "bones": { "RightArm": [0, 50, 0] } } }
}
```

## Menambah episode

Buat `stories/ep002/` berisi `story.json` dan `voice.mp3`.

- `cast[]`: `id`, `character` (nama folder), `role`, `voice_hint`, `position`, `rotation` (derajat).
- `camera.auto`: `true` berarti Gemini mengatur kamera; `false` berarti kamera tetap.
- `segments` (opsional): tentukan siapa bicara kapan, menimpa tebakan Gemini:
  `[{"start": 0, "end": 3.2, "speaker": "hero_a"}]`
- `environment.model` (opsional): GLB latar di folder episode (skala meter, lantai di z=0).
- Rute manual per cast (offset meter dari `position`, kecepatan konstan di antara titik):

```json
"path": [{"t": 0, "offset": [-1.2, 0, 0]}, {"t": 3, "offset": [0, 0, 0]}]
```

### Layout vertikal (header + video + latar blur)

```json
"layout": {
  "mode": "stacked",
  "canvas": [720, 1280],
  "video_size": [720, 406],
  "video_y": 436,
  "header_image": "header.png"
}
```

Mengambil MP3 dari video yang sudah ada:

```bash
ffmpeg -i video.mp4 -vn -q:a 2 stories/ep002/voice.mp3
```

## Pengujian

```bash
python tests/test_timeline.py
```

Menguji ketahanan `build_timeline.sanitize` terhadap keluaran Gemini yang salah tipe
(tanpa API dan tanpa Blender).

## Waktu render dan batasan

- **EEVEE di CPU sangat lambat.** Runner GitHub standar tidak punya GPU, EEVEE berjalan
  lewat Mesa (CPU). Pengukuran di sandbox CPU (bukan runner GitHub): sekitar 7 detik per
  frame pada resolusi 20% dengan 4 sampel. Video 60 detik @24 fps = 1440 frame, jadi
  hitungannya berjam-jam, dan batas satu job hosted adalah 6 jam. Untuk produksi rutin pakai
  self-hosted runner ber-GPU (hapus `LIBGL_ALWAYS_SOFTWARE` di workflow).
- Untuk preview dan uji pipeline pakai `--engine workbench` (input `engine` di workflow):
  sekitar 0,1 detik per frame, tanpa bayangan.
- Maksimal 30 keyframe, jadi audio panjang menghasilkan gerak yang renggang.
  Sebaiknya 30-90 detik per episode.
- Jalan bersifat prosedural (kaku, kaki bisa sedikit selip). Tidak ada fisika rambut/kain
  atau efek partikel. Serangan, skill, dan efek khas tiap hero tidak ada.
- Lip-sync berbasis volume (buka-tutup), bukan bentuk fonem. Musik latar yang keras ikut
  menggerakkan mulut. Siapa yang bicara bergantung pada tebakan Gemini dari audio; bila
  salah, tentukan sendiri lewat `segments`.
- File GLB besar sebaiknya memakai Git LFS.
- Pakai hanya model dan audio yang Anda punya hak pakainya.
