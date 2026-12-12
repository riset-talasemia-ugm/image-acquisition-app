# Setup Jetson dari awal: aplikasi, layar, dan model

Untuk NVIDIA Jetson Orin Nano (Ubuntu ARM64, JetPack 6) dengan layar sentuh 7 atau 10 inci, MiiCam, dan opsional monitor HDMI.
Ditulis 2026-12-12. Bisa diikuti manusia atau agen (Claude Code) di Jetson.

**Catatan untuk agen:**
- Jalankan langkah berurutan; tiap langkah punya **Cek**. Jangan lanjut kalau cek gagal, laporkan keluarannya.
- Langkah bertanda **[pengguna]** butuh sudo, login, atau tindakan fisik (cabut-colok kamera, sentuh layar): minta pengguna menjalankannya (`! <perintah>` di Claude Code).
- Jangan commit `model_config.json` lokal, data pasien, atau token.
- Tanpa langkah 6b, analisis di aplikasi memakai model uji (kelas acak). Langkah 4-6 menguji model ringan di Jetson, langkah 6b menyambungkannya ke aplikasi.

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

**Cek [pengguna]:** di layar sentuh, buka Analisis sel, jalankan segmentasi, sentuh jalur "Daftar dan jumlah sel", pilih kelas sel, tekan Benar/Salah. Catat tombol yang sulit disentuh. Ukuran 36 px bisa dinaikkan ke 40 px di blok `@media (max-width: 1100px)` `static/css/style.css`.

## 3. Mode daya

**[pengguna]** sebelum mengukur kecepatan model. Nomor mode berbeda per papan dan versi JetPack: lihat dulu, jangan menebak.
```bash
grep POWER_MODEL /etc/nvpmodel.conf     # Orin Nano JetPack 6.2: 0=15W, 1=25W, 2=MAXN_SUPER, 3=7W
nvpmodel -q                              # mode sekarang
sudo nvpmodel -m 2 && sudo jetson_clocks # daya maksimal; pindah ke MAXN_SUPER bisa meminta reboot
```
Di Orin Nano JetPack 6.2, `-m 0` justru 15W (lebih lambat dari bawaan 25W). Catat mode yang dipakai di laporan.

**Throttling arus:** pesan "system throttled due to over current" berarti lonjakan arus sesaat melewati batas `VDD_IN` modul
(INA3221, ±5 A pada 5 V di mode 25W) dan frekuensi diturunkan sebentar. Hitungannya ada di
`/sys/class/hwmon/hwmon*/oc*_event_cnt` (cari hwmon bernama `soctherm_oc`); catat sebelum dan sesudah uji. Diukur 2026-12-12 di
25W: `oc3` naik ±350 selama uji enam gambar, 0 saat diam; angka ±5 s per gambar sudah termasuk efek ini.

## 4. Lingkungan model (venv terpisah dari aplikasi)

```bash
python3 -m venv ~/venv-model --system-site-packages
source ~/venv-model/bin/activate
```

PyTorch **tidak** dari PyPI biasa: pakai wheel NVIDIA / jetson-ai-lab yang cocok dengan versi JetPack dan CUDA dari langkah 0 (cari "PyTorch for Jetson" di forum/dokumentasi NVIDIA, atau indeks pip jetson-ai-lab untuk JetPack 6). torch dan torchvision harus berpasangan.
```bash
pip install <torch-*.whl> <torchvision-*.whl>
pip install cellpose==4.2.1.1 timm==1.0.31 scipy opencv-python-headless
```

**Cek:**
```bash
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # harus ... True
python -c "import cellpose, timm; print('ok')"
```
- torch mengeluh soal numpy 2: `pip install "numpy<2"`.
- Kalau pip memasang ulang torch dari PyPI saat memasang cellpose (cek `torch.cuda.is_available()` jadi False), pasang ulang wheel NVIDIA lalu `pip install --no-deps cellpose==4.2.1.1`.

## 5. Bobot dan kode model ringan

Model yang diuji: **Cellpose-SAM dipangkas 30%** (segmentasi) + **ConvNeXt-atto** (warna dan bentuk), dari run 28 pasien `8dc0123` fold 0. Bobot dan kode inferensinya di repo publik `rbc-model-jetson`; tidak perlu login GitHub atau token Hugging Face.

```bash
cd ~
git clone https://github.com/riset-talasemia-ugm/rbc-model-jetson.git
bash rbc-model-jetson/unduh.sh                     # ±1 GB ke rbc-model-jetson/bobot/, cek SHA256
```

**Cek:** `unduh.sh` diakhiri `cellpose_prune30.pth: OK` dan `convnext_atto_nokd.pth: OK`.

## 6. Uji model di Jetson

Tidak ada unduhan lagi: `cellpose_prune30.pth` sudah berisi semua bobot Cellpose (model dasar `cpsam` tidak diperlukan). Pakai `cellpose==4.2.1.1` persis.
```bash
source ~/venv-model/bin/activate
cd ~/rbc-model-jetson
tegrastats --interval 1000 > ~/tegrastats.log &
python uji_model.py --gambar ~/thalassemia-capture-app/contoh --keluar ~/hasil-uji.json
kill %1
```

**Cek dan catat:** baris `GPU:` menyebut Orin (bukan `CPU`); detik per gambar (gambar pertama = pemanasan, tidak dihitung); jumlah sel per gambar (patokan laptop RTX 3050: 78, 71, 59 sel pada tiga gambar pertama `contoh/`; Jetson harus sama atau hampir sama); memori GPU puncak dan RAM tertinggi di `~/tegrastats.log`.

Risiko yang belum diuji:
- **Cellpose-SAM (ViT-L)**, walau dipangkas 30%, bagian terberat; bisa kehabisan memori di Orin Nano 8 GB. Tutup aplikasi dan browser selama uji. Kalau kehabisan memori, laporkan, jangan ubah kode model. Hasil 2026-12-12 (25W): 5,3 s per gambar, memori GPU puncak 947 MB, jumlah sel sama dengan laptop; sekali `CUDA out of memory` saat desktop memakai ±3,9 GB (lolos saat diulang).
- Pasangan Cellpose prune30 + ConvNeXt-atto belum pernah dievaluasi akurasinya (keduanya dievaluasi terpisah). Uji ini mengukur kecepatan dan memastikan keluarannya masuk akal, bukan akurasi.
- Ensemble 5 fold ConvNeXt-tiny dan Cellpose asli (model utama naskah) tidak dipakai di sini.

## 6b. Sambungkan model ke aplikasi

Aplikasi tidak memasang torch: ia menjalankan `rbc-model-jetson/layanan.py` dengan Python `~/venv-model` sebagai proses
terpisah, dimuat sekali saat segmentasi pertama. Isi `model_config.json` lokal (jangan di-commit):
```bash
cd ~/thalassemia-capture-app
cat > model_config.json <<'JSON'
{
  "modelPath": "/home/jetson/rbc-model-jetson",
  "pythonPath": "/home/jetson/venv-model/bin/python",
  "outputType": "attributes"
}
JSON
./run.sh
```
Folder model juga bisa diisi dari dialog pengaturan model di Analisis sel ("Folder model"); `pythonPath` tetap tersimpan.

**Cek:**
- Dialog model dan bar status tidak lagi menyebut "model uji"; pesan status menyebut "Model asli: Cellpose-SAM prune30 + ConvNeXt-atto".
- Model mulai dimuat di latar begitu aplikasi dibuka (status "Sedang dimuat di latar belakang", siap ±20 s sesudah `./run.sh`). Sesudah siap, segmentasi `contoh/contoh-01.jpg` ±5 s (PyTorch) atau ±3,3 s (TensorRT, langkah 6c), juga yang pertama. Patokan: 78, 71, 59 sel pada `contoh-01..03` (2026-12-12: sama, kelas tiap sel sama dengan keluaran model riset).
- Gagal memuat (bobot hilang, Python salah, kehabisan memori) tampil sebagai galat, bukan hasil acak. Log proses model: `tmp/model-layanan.log`.
- Laporan pasien memuat peringatan "Model analisis belum divalidasi klinis".

Pemetaan ke aplikasi (`segmentation/model_asli.py`): mikrosit bila diameter < ambang `ukuran.json`, hipokrom bila p >= 0,5,
bentuk = kelompok dengan p >= 0,5; kelas dari aturan `attributes.py` (sama dengan `kelas_16` model). Sel terpotong tepi
gambar menjadi Uncategorised (tidak ikut hitungan skrining). Makrosit tidak diprediksi model.
Ambang mikrosit (±256 px) dikalibrasi pada citra Sardjito; untuk kamera dan perbesaran lain ambang ini belum diperiksa.

## 6c. TensorRT fp16 (opsional, ±40% lebih cepat)

Tutup aplikasi dan browser (perlu ±4 GB RAM bebas), lalu:
```bash
source ~/venv-model/bin/activate
cd ~/rbc-model-jetson
bash trt/bangun_engine.sh       # ±3 menit; engine khusus perangkat ini, tidak di-commit
python trt/cek_trt.py --gambar ~/thalassemia-capture-app/contoh --acuan trt/acuan_fp32.json --buat-acuan --fp32
python trt/cek_trt.py --gambar ~/thalassemia-capture-app/contoh --acuan trt/acuan_fp32.json --engine trt/cellpose_prune30_fp16.engine
```
**Cek:** baris `TOTAL` jumlah sel sama, kelas sama >= 99%, IoU median >= 0,99 (2026-12-12, 25W: 462 vs 462 sel, 99,8%,
1,000; 3,1 s per gambar vs 5,5 s). Jalankan ulang aplikasi: pesan status model menyebut "TensorRT fp16".
Bangun ulang sesudah memperbarui JetPack/TensorRT. Detail: `rbc-model-jetson/trt/README.md`.

Patokan jumlah sel: PyTorch bfloat16 (bawaan, juga di laptop) 78, 71, 59; fp32 dan TensorRT 78, 72, 59 pada `contoh-01..03`.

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
