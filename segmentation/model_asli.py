"""Model asli (rbc-model-jetson): Cellpose-SAM prune30 + ConvNeXt-atto, lewat proses terpisah.

Aplikasi tidak memasang torch. Model berjalan di venv-nya sendiri (`layanan.py` di folder rbc-model-jetson), dimuat
sekali saat segmentasi pertama, lalu tetap hidup dan menerima satu gambar per permintaan (JSON per baris lewat
stdin/stdout). Proses itu keluar sendiri saat aplikasi berhenti atau dimuat ulang (stdin tertutup).

Aktif bila model_config.json berisi:
    "modelPath":  folder rbc-model-jetson (berisi layanan.py dan bobot/)
    "pythonPath": Python venv model (opsional, bawaan ~/venv-model/bin/python)
Selain itu aplikasi tetap memakai model uji (segmentation/mock_model.py), perilakunya sama seperti v0.1.0.
"""

import atexit
import json
import os
import queue
import subprocess
import threading

from attributes import clean, derived_class_index
from config import RBC_CLASS_LABELS

PYTHON_BAWAAN = "~/venv-model/bin/python"
BATAS_MUAT_DETIK = 300   # muat model ±13 s di Orin Nano; longgar untuk boot pertama / disk lambat
BATAS_GAMBAR_DETIK = 120  # ±5 s per gambar di Orin Nano 25W
UNCATEGORISED = RBC_CLASS_LABELS.index("Uncategorised")
LOG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tmp", "model-layanan.log")


class ModelError(RuntimeError):
    """Model asli gagal dimuat atau gagal memproses gambar; pesannya untuk ditampilkan ke pengguna."""


def _folder(config):
    path = os.path.expanduser((config.get("modelPath") or "").strip())
    return path if path and os.path.isfile(os.path.join(path, "layanan.py")) else ""


def _python(config):
    return os.path.expanduser((config.get("pythonPath") or "").strip() or PYTHON_BAWAAN)


def aktif(config):
    """True bila modelPath menunjuk folder rbc-model-jetson; selain itu model uji."""
    return bool(_folder(config))


class _Layanan:
    """Satu proses layanan.py per aplikasi. Semua akses lewat lock: satu gambar diproses pada satu waktu."""

    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.kunci = None  # (folder, python) proses yang sedang hidup
        self.info = None   # baris "siap" dari layanan
        self.antrian = None
        self.memuat = False  # sedang dimuat oleh siapkan() di latar belakang
        self.galat = None    # pesan gagal muat terakhir

    def _baca(self, proc, antrian):
        try:
            for baris in proc.stdout:
                antrian.put(baris)
        except (OSError, ValueError):  # pipa ditutup oleh _hentikan
            pass
        antrian.put(None)  # EOF: proses berhenti

    def _ambil(self, batas):
        try:
            baris = self.antrian.get(timeout=batas)
        except queue.Empty:
            self._hentikan()
            raise ModelError(f"Model tidak menjawab dalam {batas} detik; proses model dihentikan.")
        if baris is None:
            kode = self.proc.wait()
            self._hentikan()
            raise ModelError(f"Proses model berhenti (kode {kode}). Lihat {LOG_PATH}.")
        return json.loads(baris)

    def _hentikan(self):
        if self.proc:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait()
            for pipa in (self.proc.stdin, self.proc.stdout):
                try:
                    pipa.close()
                except OSError:
                    pass
        self.proc = self.kunci = self.info = self.antrian = None

    def _mulai(self, folder, python):
        if not os.path.isfile(python):
            raise ModelError(f"Python model tidak ditemukan: {python} (atur pythonPath di model_config.json).")
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        log = open(LOG_PATH, "a", encoding="utf-8")
        try:
            self.proc = subprocess.Popen(
                [python, "layanan.py"], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=log, text=True, encoding="utf-8", bufsize=1,
            )
        finally:
            log.close()  # Popen sudah menyalin descriptor-nya
        self.kunci = (folder, python)
        self.antrian = queue.Queue()
        threading.Thread(target=self._baca, args=(self.proc, self.antrian), daemon=True).start()
        siap = self._ambil(BATAS_MUAT_DETIK)
        if not siap.get("siap"):
            self._hentikan()
            raise ModelError(siap.get("pesan") or "Model gagal dimuat.")
        self.info = siap

    def _pastikan(self, config):
        """Di dalam lock: proses hidup untuk config ini (dimulai/diganti bila perlu)."""
        folder, python = _folder(config), _python(config)
        if self.proc is None or self.proc.poll() is not None or self.kunci != (folder, python):
            self._hentikan()
            self.galat = None
            try:
                self._mulai(folder, python)
            except ModelError as e:
                self.galat = str(e)
                raise

    def siapkan(self, config):
        """Muat model tanpa memproses gambar (dipanggil di latar belakang saat aplikasi mulai)."""
        with self.lock:
            self.memuat = True
            try:
                self._pastikan(config)
            finally:
                self.memuat = False

    def proses(self, config, path):
        with self.lock:
            self._pastikan(config)
            try:
                self.proc.stdin.write(json.dumps({"path": os.path.abspath(path)}) + "\n")
                self.proc.stdin.flush()
            except OSError as e:
                self._hentikan()
                raise ModelError(f"Gagal mengirim gambar ke model: {e}")
            hasil = self._ambil(BATAS_GAMBAR_DETIK)
        if not hasil.get("ok"):
            raise ModelError(hasil.get("pesan") or "Model gagal memproses gambar.")
        return hasil

    def status(self):
        with self.lock:
            hidup = self.proc is not None and self.proc.poll() is None
            info = (self.info or {}) if hidup else {}
            return {"loaded": hidup, "gpu": info.get("gpu"), "backend": info.get("backend")}

    def status_cepat(self):
        """Tanpa menunggu lock (lock dipegang selama memuat); untuk tampilan status."""
        hidup = self.proc is not None and self.proc.poll() is None and self.info is not None
        info = (self.info or {}) if hidup else {}
        return {"loaded": hidup, "loading": self.memuat, "error": self.galat,
                "gpu": info.get("gpu"), "backend": info.get("backend")}

    def tutup(self):
        with self.lock:
            self._hentikan()


_layanan = _Layanan()
atexit.register(_layanan.tutup)


def ke_deteksi(hasil):
    """Keluaran layanan.py -> detections aplikasi (kontrak mock_model: classIndex/classLabel/confidence/bbox/mask
    + attributes).

    Atribut mengikuti kelas_16 di rbc-model-jetson: mikrosit bila diameter < ambang (makrosit tidak diprediksi),
    hipokrom bila p >= 0,5, bentuk = kelompok dengan p >= 0,5 urut probabilitas menurun; kelas dari
    derived_class_index, aturan yang sama. Sel terpotong tepi gambar: ukuran tidak diketahui dan kelas
    Uncategorised (di model: Unlabeled), jadi tidak ikut hitungan skrining.
    """
    nama_bentuk = hasil.get("bentuk") or []
    ambang = float(hasil["ambangMikrositPx"])
    deteksi = []
    for i, ann in enumerate(hasil.get("sel") or []):
        a = ann.get("atribut") or {}
        poli = (ann.get("segmentation") or [[]])[0]
        mask = [[poli[j], poli[j + 1]] for j in range(0, len(poli) - 1, 2)]
        if len(mask) < 3:
            continue
        p_bentuk = a.get("p_bentuk") or []
        urut = sorted((j for j, p in enumerate(p_bentuk) if p >= 0.5 and j < len(nama_bentuk)), key=lambda j: -p_bentuk[j])
        tepi = bool(a.get("tepi"))
        attrs = clean({
            "ukuran": None if tepi else ("mikrosit" if float(a.get("diameter_px", 0)) < ambang else "normosit"),
            "warna": "hipokrom" if float(a.get("p_hipokrom", 0)) >= 0.5 else "normokrom",
            "bentuk": [nama_bentuk[j] for j in urut],
        })
        index = UNCATEGORISED if tepi else derived_class_index(attrs)
        deteksi.append({
            "id": i,
            "classIndex": index,
            "classLabel": RBC_CLASS_LABELS[index],
            "confidence": round(float(a.get("skor", 0)), 3),
            "bbox": [round(float(v), 1) for v in ann["bbox"]],
            "mask": mask,
            "attributes": attrs,
            "model": {  # keluaran mentah, untuk telusur balik; tidak dipakai UI
                "diameterPx": a.get("diameter_px"),
                "pHipokrom": a.get("p_hipokrom"),
                "pBentuk": dict(zip(nama_bentuk, p_bentuk)),
                "tepi": tepi,
            },
        })
    return deteksi


def segmentasi(config, path):
    """-> (detections, info) untuk satu gambar. ModelError bila model tidak bisa dimuat atau gagal."""
    hasil = _layanan.proses(config, path)
    info = _layanan.info or {}
    return ke_deteksi(hasil), {"seconds": hasil.get("detik"), "gpu": info.get("gpu"), "backend": info.get("backend")}


def status():
    return _layanan.status_cepat()


def muat_di_latar(config):
    """Mulai memuat model asli di thread latar (aplikasi baru dibuka): saat pengguna sampai di Analisis sel, model
    biasanya sudah siap. Gagal muat tidak menghentikan aplikasi; pesannya muncul di status dan saat segmentasi."""
    if not aktif(config):
        return None

    def kerja():
        try:
            _layanan.siapkan(config)
        except ModelError:
            pass  # disimpan di _layanan.galat; segmentasi berikutnya mencoba lagi

    t = threading.Thread(target=kerja, name="muat-model", daemon=True)
    t.start()
    return t
