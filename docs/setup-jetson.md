# Setup Jetson dari awal: aplikasi, layar, dan model

Untuk NVIDIA Jetson Orin Nano (Ubuntu ARM64, JetPack 6) dengan layar sentuh 7 atau 10 inci, MiiCam, dan opsional monitor HDMI.
Ditulis 2026-12-12. Bisa diikuti manusia atau agen (Claude Code) di Jetson.

**Catatan untuk agen:**
- Jalankan langkah berurutan; tiap langkah punya **Cek**. Jangan lanjut kalau cek gagal, laporkan keluarannya.
- Langkah bertanda **[pengguna]** butuh sudo, login, atau tindakan fisik (cabut-colok kamera, sentuh layar): minta pengguna menjalankannya (`! <perintah>` di Claude Code).
- Jangan commit `model_config.json` lokal, data pasien, atau token.
- Model asli **belum tersambung ke aplikasi**: analisis di aplikasi masih mock (acak). Langkah 4-6 hanya menguji model ringan di Jetson.

## 0. Cek sistem

```bash
cat /etc/nv_tegra_release        # versi L4T/JetPack
python3 --version                # JetPack 6: Python 3.10
xrandr | grep -w connected       # nama keluaran layar dan resolusinya
df -h ~                          # perlu ±5 GB kosong untuk venv dan bobot
```

**Cek:** catat versi JetPack, resolusi layar sentuh (diharapkan 1024x600 untuk 7", 1280x800 untuk 10"), dan nama keluaran ke `docs/operasional.md` §1. Resolusi lain: laporkan, tata letak baru diuji di dua ukuran itu.

## 1. Aplikasi

**[pengguna]** paket sistem:
```bash
sudo apt update && sudo apt install -y git python3-venv python3-tk v4l-utils chromium-browser
```

```bash
cd ~
git clone https://github.com/riset-talasemia-ugm/image-acquisition-app.git thalassemia-capture-app   # sudah ada: git pull
cd thalassemia-capture-app
git checkout feat/ui-v0.3.0
echo '{ "modelPath": "", "outputType": "attributes" }' > model_config.json   # mode review Atribut; perubahan lokal, jangan di-commit
chmod +x run.sh run-demo.sh
```

**[pengguna]** jalankan pertama kali (interaktif, menawarkan udev rule MiiCam, jawab `y`, butuh sudo):
```bash
./run.sh
```
Setelah udev rule terpasang, cabut-colok MiiCam. Tanpa mikroskop: `bash run-demo.sh` (kamera Demo dari `contoh/`).

**Cek:**
- `curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:5000` mengeluarkan `200` selama server berjalan.
- Di browser: kamera MiiCam (atau Demo) muncul di daftar, **Hubungkan** menampilkan stream.
- MiiCam tidak muncul: lihat `../logbook-thalassemia-capture-app.md` (3-4 Agu 2026) dan README bagian Ubuntu/Linux. MiiCam dibaca lewat SDK ToupCam `vendor/toupcam/arm64/`, bukan V4L2.

## 2. Layar

Tata letak mengikuti lebar jendela browser, tidak ada pengaturan di aplikasi:
- **10" (1280x800)**: tiga kolom penuh.
- **7" (1024x600)**: tombol sekunder 36 px, kolom kiri Analisis sel menjadi jalur **"Daftar dan jumlah sel"** yang dibuka-tutup.

**Layar penuh** (wajib di 7"; bar browser memakan ±90 px). Pilih satu:
- Tombol **Layar penuh** di kanan atas (ikon sudut, sebelah tema). Sentuh lagi untuk keluar. Harus disentuh tiap kali aplikasi dibuka atau dimuat ulang.
- `KIOSK=1 ./run.sh` (atau `KIOSK=1 bash run-demo.sh`): Chromium langsung layar penuh; keluar hanya dengan Alt+F4 (perlu keyboard).

**Monitor HDMI** (opsional): jadikan layar utama, jangan mode cermin (cermin memaksa 1024x600). Nama keluaran di bawah hanya contoh; pakai hasil `xrandr`. Orin Nano devkit standar memakai DisplayPort (`DP-0`), bukan HDMI.
```bash
xrandr --output HDMI-0 --auto --primary --right-of DSI-0
xinput list                                              # cari nama perangkat sentuh
xinput map-to-output "<nama perangkat sentuh>" DSI-0     # sentuhan hanya untuk layar sentuh
```
Jalankan aplikasi sesudah monitor tersambung; jendela layar penuh tidak pindah sendiri. Perintah `xrandr`/`xinput` hilang setelah restart. Detail: `docs/operasional.md` §1.1.

**Cek [pengguna]:** di layar sentuh, buka Analisis sel, jalankan segmentasi (mock), sentuh jalur "Daftar dan jumlah sel", pilih kelas sel, tekan Benar/Salah. Catat tombol yang sulit disentuh. Ukuran 36 px bisa dinaikkan ke 40 px di blok `@media (max-width: 1100px)` `static/css/style.css`.

## 3. Mode daya

**[pengguna]** sebelum mengukur kecepatan model:
```bash
sudo nvpmodel -m 0 && sudo jetson_clocks
```

## 4. Lingkungan model (venv terpisah dari aplikasi)

```bash
python3 -m venv ~/venv-model --system-site-packages
source ~/venv-model/bin/activate
```

PyTorch **tidak** dari PyPI biasa: pakai wheel NVIDIA / jetson-ai-lab yang cocok dengan versi JetPack dan CUDA dari langkah 0 (cari "PyTorch for Jetson" di forum/dokumentasi NVIDIA, atau indeks pip jetson-ai-lab untuk JetPack 6). torch dan torchvision harus berpasangan.
```bash
pip install <torch-*.whl> <torchvision-*.whl>
pip install cellpose==4.2.1.1 timm==1.0.31 pycocotools scikit-learn huggingface_hub opencv-python-headless
```

**Cek:**
```bash
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # harus ... True
python -c "import cellpose, timm; print('ok')"
```
- torch mengeluh soal numpy 2: `pip install "numpy<2"`.
- Jangan memasang `requirements.txt` repo riset: isinya torch CPU x86 dan numpy 2.4 (butuh Python 3.11).
- Kalau pip memasang ulang torch dari PyPI saat memasang cellpose (cek `torch.cuda.is_available()` jadi False), pasang ulang wheel NVIDIA lalu `pip install --no-deps cellpose==4.2.1.1`.

## 5. Kode riset dan bobot model ringan

Model yang diuji: **Cellpose-SAM dipangkas 30%** (segmentasi) + **ConvNeXt-atto** (warna dan bentuk), dari run 28 pasien `8dc0123` fold 0. Bobotnya di repo publik `rbc-model-jetson` (GitHub Release), tanpa token Hugging Face.

```bash
cd ~
git clone https://github.com/riset-talasemia-ugm/rbc-model-jetson.git
bash rbc-model-jetson/unduh.sh                     # ±1 GB ke rbc-model-jetson/bobot/, cek SHA256
git clone https://github.com/riset-talasemia-ugm/sardjito-atribut-eksperimen.git   # kode praproses; repo privat
git -C sardjito-atribut-eksperimen checkout 8dc0123
```

**[pengguna]** repo `sardjito-atribut-eksperimen` privat: login GitHub dulu (`gh auth login`, atau token saat `git clone`).

**Cek:** `unduh.sh` diakhiri dua baris `OK` (`cellpose_prune30.pth`, `convnext_atto_nokd.pth`).

## 6. Uji model di Jetson

Model dasar Cellpose-SAM (`cpsam`, ±1,2 GB, publik) diunduh otomatis oleh cellpose saat pertama kali, lalu dipangkas dan ditimpa bobot `cellpose_prune30.pth`.
```bash
source ~/venv-model/bin/activate
export CELLPOSE_LOCAL_MODELS_PATH=~/model/cellpose
tegrastats --interval 1000 > ~/tegrastats.log &
python ~/rbc-model-jetson/uji_model.py --kode ~/sardjito-atribut-eksperimen \
  --gambar ~/thalassemia-capture-app/contoh --keluar ~/hasil-uji.json
kill %1
```

**Cek dan catat:** baris `GPU:` menyebut Orin (bukan `CPU`); detik per gambar (gambar pertama = pemanasan, tidak dihitung); jumlah sel per gambar masuk akal (puluhan sampai ratusan); memori GPU puncak dan RAM tertinggi di `~/tegrastats.log`.

Risiko yang belum diuji:
- **Cellpose-SAM (ViT-L)**, walau dipangkas 30%, bagian terberat; bisa kehabisan memori di Orin Nano 8 GB. Tutup aplikasi dan browser selama uji. Kalau kehabisan memori, laporkan, jangan ubah kode riset.
- Pasangan Cellpose prune30 + ConvNeXt-atto belum pernah dievaluasi akurasinya (keduanya dievaluasi terpisah). Uji ini mengukur kecepatan dan memastikan keluarannya masuk akal, bukan akurasi.
- Ensemble 5 fold ConvNeXt-tiny dan Cellpose asli (model utama naskah) tidak dipakai di sini; ada di HF `kafkuy/sardjito-rbc-hasil` bila perlu dibandingkan.

## 7. Melaporkan hasil

Tulis ke `tmp/laporan-jetson.md` (tidak di-commit) dan ringkas ke pengguna:
- versi JetPack, resolusi dan nama keluaran layar;
- hasil cek tiap langkah, termasuk yang gagal beserta keluarannya;
- waktu per foto, memori puncak, jumlah sel;
- tombol yang sulit disentuh di layar 7".

## Lampiran: memasang Claude Code di Jetson

```bash
curl -fsSL https://claude.ai/install.sh | bash
claude --version
cd ~/thalassemia-capture-app && claude
```
Lalu minta: "ikuti docs/setup-jetson.md". `CLAUDE.md` repo ini tidak ikut di-clone (ada di `.gitignore`), jadi konteks proyek bagi agen di Jetson berasal dari README, `docs/`, dan file ini.
