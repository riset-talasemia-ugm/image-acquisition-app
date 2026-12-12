"""Cek tata letak di layar sentuh kecil (kamera Demo, citra contoh/).

    python scripts/layar-kecil/cek.py [1280x800 1024x600 ...]

Tiap layar: tangkapan layar ke tmp/layar-kecil/<ukuran>/ dan daftar kontrol yang
terpotong (keluar viewport atau tertutup elemen lain). Kontrol di dalam panel yang
memang bisa di-scroll dilaporkan terpisah ("scroll"), bukan galat.
Ukuran = viewport browser; layar penuh/kiosk berarti sama dengan resolusi panel.
"""
import os, shutil, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tmp/layar-kecil"
SIMPAN = ROOT / "tmp/layar-kecil/citra"
URL = "http://127.0.0.1:5081"
PY = ROOT / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")
UKURAN = sys.argv[1:] or ["1280x800", "1024x600"]

CEK_JS = """() => {
  const vw = innerWidth, vh = innerHeight, out = [];
  const nama = e => e.id ? '#' + e.id : (e.textContent || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 30);
  for (const e of document.querySelectorAll('button, input:not([type=hidden]), select, [role=tab]')) {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height || getComputedStyle(e).visibility === 'hidden') continue;
    if (e.closest('dialog:not([open]), .view-hidden, [hidden]')) continue;
    const modal = document.querySelector('dialog[open]');
    if (modal && !modal.contains(e)) continue;
    let scroll = false;
    for (let p = e.parentElement; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (/(auto|scroll)/.test(s.overflowY + s.overflowX) && (p.scrollHeight > p.clientHeight + 1 || p.scrollWidth > p.clientWidth + 1)) { scroll = true; break; }
    }
    const cx = Math.min(Math.max(r.left + r.width / 2, 0), vw - 1), cy = Math.min(Math.max(r.top + r.height / 2, 0), vh - 1);
    const di = document.elementFromPoint(cx, cy);
    const keluar = r.right > vw + 1 || r.bottom > vh + 1 || r.left < -1 || r.top < -1;
    const tertutup = !keluar && di && !(e === di || e.contains(di) || di.contains(e) || (e.labels && [...e.labels].some(l => l.contains(di))));
    if (keluar || tertutup) out.push(`${scroll ? 'scroll' : 'POTONG'} ${keluar ? 'keluar' : 'tertutup'} ${nama(e)} (${Math.round(r.left)},${Math.round(r.top)} ${Math.round(r.width)}x${Math.round(r.height)})`);
    if (r.height < 40 && !e.matches('input[type=checkbox], input[type=radio], input[type=range]')) out.push(`kecil ${nama(e)} tinggi ${Math.round(r.height)}`);
  }
  const de = document.documentElement;
  if (de.scrollWidth > vw + 1 || de.scrollHeight > vh + 1) out.push(`HALAMAN scroll ${de.scrollWidth}x${de.scrollHeight}`);
  return out;
}"""


def main():
    if any((ROOT / "recovery").glob("*")):
        raise SystemExit("recovery/ berisi capture yang belum disimpan; selesaikan dulu di aplikasi.")
    log = open(ROOT / "tmp/layar-kecil.log", "w")
    srv = subprocess.Popen([str(PY), "-c", "from app import app; app.run(port=5081, threaded=True)"],
                           cwd=ROOT, env={**os.environ, "DEMO": "1"}, stdout=log, stderr=log)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(URL); break
            except OSError:
                time.sleep(0.5)
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome")
            for uk in UKURAN:
                w, h = map(int, uk.split("x"))
                jalankan(b, w, h, OUT / uk)
            b.close()
    finally:
        srv.terminate()
        shutil.rmtree(SIMPAN, ignore_errors=True)


def jalankan(b, w, h, out):
    shutil.rmtree(SIMPAN, ignore_errors=True); SIMPAN.mkdir(parents=True)
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    pg = b.new_page(viewport={"width": w, "height": h})
    pg.on("pageerror", lambda e: print("JS ERROR", e))
    pg.route("**/api/select-folder", lambda r: r.fulfill(json={"ok": True, "path": str(SIMPAN)}))
    print(f"== {w}x{h}")
    kecil_lapor = set()

    def cek(nama):
        pg.wait_for_timeout(700)
        pg.screenshot(path=str(out / f"{nama}.png"))
        hasil = [x for x in pg.evaluate(CEK_JS)]
        print(f"-- {nama}: {sum(x.startswith(('POTONG', 'HALAMAN')) for x in hasil)} terpotong")
        for x in hasil:
            if x.startswith(("POTONG", "HALAMAN")) or (x.startswith("kecil") and x.split()[1] not in kecil_lapor):
                print("   ", x); kecil_lapor.add(x.split()[1])
        n_scroll = sum(x.startswith("scroll") for x in hasil)
        if n_scroll:
            print(f"    ({n_scroll} kontrol di panel scroll)")

    pg.goto(URL, wait_until="load"); pg.wait_for_timeout(3000)
    pg.add_style_tag(content="#btnCameraSettings{display:none!important}")  # tombol ini hanya ada di Windows
    if pg.locator("#startupDialog[open]").count():
        cek("01-dialog-mulai"); pg.click("#btnStartupOk")
    pg.fill("#patientName", "CONTOH"); pg.click("#btnFolder")
    pg.click("#btnConnectCamera"); pg.wait_for_timeout(4000); cek("02-akuisisi-live")
    pg.click("#btnCapture"); pg.wait_for_selector("#captureBody img"); pg.wait_for_timeout(1500); cek("03-hasil-ambil")
    pg.click("#btnSave"); pg.wait_for_timeout(2000); cek("04-tersimpan")
    pg.click("#btnSummary"); cek("05-ringkasan-folder"); pg.click("#btnCloseSummary")
    pg.click("#tabRating"); pg.fill("#ratingRater", "Penilai"); pg.locator("#ratingRater").dispatch_event("change")
    pg.wait_for_timeout(2500); cek("06-penilaian-citra")
    pg.click("#tabCapture"); pg.click("#btnSendToSegmentation"); pg.wait_for_timeout(1500)
    pg.click("#btnRunSegmentation"); pg.wait_for_timeout(4000)
    pg.keyboard.press("ArrowDown"); cek("07-analisis-sel")
    pg.get_by_text("Ukuran, bentuk, warna", exact=True).click(); cek("08-review-atribut")
    pg.get_by_text("Satu kelas", exact=True).click()
    rail = pg.locator("#btnSideLeft").is_visible()  # layar sempit: kolom kiri berupa panel buka-tutup
    if rail:
        pg.click("#btnSideLeft"); cek("08b-panel-kiri-terbuka")
    pg.click("#segClassTabChart"); cek("09-grafik-kelas")
    if rail:
        pg.click("#btnSideLeft")
    pg.click("#btnSaveSegmentation"); pg.wait_for_timeout(2500)
    pg.click("#btnOpenReport"); cek("10-laporan-dan-export"); pg.keyboard.press("Escape")
    pg.click("#btnOpenSettings"); cek("11-pengaturan-model"); pg.keyboard.press("Escape")
    pg.close()


if __name__ == "__main__":
    main()
