"""Ambil tangkapan layar UI untuk dokumentasi (kamera Demo, citra contoh/).

Jalankan dengan Python yang punya playwright (Chrome terpasang):
    python scripts/tangkapan-layar/ambil.py
Hasil: docs/img/v0.3.0/*.png
"""
import os, shutil, subprocess, time, urllib.request
from urllib.parse import quote
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/img/v0.3.0"
SIMPAN = Path("D:/.tmp/citra-apusan") if os.name == "nt" else ROOT / "tmp/citra-apusan"
URL = "http://127.0.0.1:5079"
PY = ROOT / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")

if any((ROOT / "recovery").glob("*")):
    raise SystemExit("recovery/ berisi capture yang belum disimpan; selesaikan dulu di aplikasi.")
shutil.rmtree(SIMPAN, ignore_errors=True)
SIMPAN.mkdir(parents=True)
OUT.mkdir(parents=True, exist_ok=True)
log = open(ROOT / "tmp/tangkapan-layar.log", "w")
srv = subprocess.Popen([str(PY), "-c", "from app import app; app.run(port=5079, threaded=True)"],
                       cwd=ROOT, env={**os.environ, "DEMO": "1"}, stdout=log, stderr=log)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(URL); break
        except OSError:
            time.sleep(0.5)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1600, "height": 900}, device_scale_factor=1.5)
        pg.on("pageerror", lambda e: print("JS ERROR", e))
        pg.route("**/api/select-folder", lambda r: r.fulfill(json={"ok": True, "path": str(SIMPAN)}))

        def foto(nama, target=None):
            pg.wait_for_timeout(700)
            pg.evaluate("document.querySelectorAll('#toast').forEach(t => t.style.visibility='hidden')")
            (target or pg).screenshot(path=str(OUT / f"{nama}.png"))
            pg.evaluate("document.querySelectorAll('#toast').forEach(t => t.style.visibility='')")
            print(nama)

        pg.goto(URL, wait_until="load")
        pg.wait_for_timeout(3000)
        if pg.locator("#startupDialog[open]").count():
            foto("01-dialog-mulai")
            pg.click("#btnStartupOk")
        pg.fill("#patientName", "CONTOH")
        pg.click("#btnFolder")
        pilihan = pg.locator("#cameraSelect option:checked").inner_text()
        assert "Demo" in pilihan, f"bukan kamera demo: {pilihan}"
        pg.click("#btnConnectCamera")
        pg.wait_for_timeout(4000)
        foto("02-akuisisi-live")
        pg.click("#btnCapture")
        pg.wait_for_selector("#captureBody img")
        pg.wait_for_timeout(2000)
        foto("03-hasil-ambil")
        pg.click("#btnSave")
        pg.wait_for_timeout(2000)
        for _ in range(2):
            pg.wait_for_timeout(9500)      # kamera Demo berganti gambar tiap 10 detik
            pg.click("#btnCapture"); pg.wait_for_timeout(2500)
            pg.click("#btnSave"); pg.wait_for_timeout(1500)
        foto("04-tersimpan")
        pg.click("#btnSummary"); foto("05-ringkasan-folder")
        pg.click("#btnCloseSummary")
        pg.click("#tabRating")
        pg.fill("#ratingRater", "Penilai")
        pg.locator("#ratingRater").dispatch_event("change")
        pg.wait_for_timeout(2500); foto("06-penilaian-citra")
        pg.click("#tabCapture"); pg.click("#btnSendToSegmentation")
        pg.wait_for_timeout(1500)
        pg.click("#btnRunSegmentation"); pg.wait_for_timeout(4000)
        pg.keyboard.press("ArrowDown"); pg.keyboard.press("b"); pg.keyboard.press("b")
        foto("07-analisis-sel")
        pg.get_by_text("Ukuran, bentuk, warna", exact=True).click(); foto("08-review-atribut")
        pg.get_by_text("Satu kelas", exact=True).click()
        pg.click("#segClassTabChart"); foto("09-grafik-kelas")
        pg.click("#btnSaveSegmentation"); pg.wait_for_timeout(2500)
        pg.click("#btnOpenReport"); foto("10-laporan-dan-export")
        pg.keyboard.press("Escape")
        pg.click("#btnOpenSettings"); foto("11-pengaturan-model")
        pg.keyboard.press("Escape")
        pg.click("#btnTheme"); foto("12-mode-gelap")
        lap = b.new_page(viewport={"width": 1000, "height": 1300}, device_scale_factor=1.5)
        lap.goto(f"{URL}/laporan?folder={quote(str(SIMPAN))}&patient=CONTOH", wait_until="load")
        lap.screenshot(path=str(OUT / "13-laporan-pasien.png"), full_page=True)
        print("13-laporan-pasien")
        b.close()
finally:
    srv.terminate()
    shutil.rmtree(SIMPAN, ignore_errors=True)
