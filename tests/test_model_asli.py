"""Integrasi model asli (segmentation/model_asli.py) tanpa torch: layanan.py tiruan di folder sementara.

    python -m unittest tests.test_model_asli -v
"""
import json
import os
import shutil
import sys
import textwrap
import unittest
from unittest import mock

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import app as flask_app  # noqa: E402
from config import RBC_CLASS_LABELS  # noqa: E402
from segmentation import model_asli  # noqa: E402

TMP = os.path.join(ROOT, "tmp", "test-run", "model_asli")
BENTUK = ["Ovalocyte", "Elliptocyte", "Target", "Schistocyte", "Burr", "Stomatocyte", "Teardrop", "Spherocyte",
          "Bite", "Blister"]


def ann(diameter, p_hipo, p_bentuk=None, tepi=False, skor=0.9):
    pb = [0.0] * len(BENTUK)
    for nama, p in (p_bentuk or {}).items():
        pb[BENTUK.index(nama)] = p
    return {"segmentation": [[10, 10, 50, 10, 50, 50, 10, 50]], "bbox": [10, 10, 40, 40], "area": 1600,
            "category_id": 0, "atribut": {"diameter_px": diameter, "p_hipokrom": p_hipo, "p_bentuk": pb,
                                          "tepi": tepi, "skor": skor}}


def hasil(*sel):
    return {"ok": True, "lebar": 100, "tinggi": 100, "detik": 0.1, "ambangMikrositPx": 256.0, "bentuk": BENTUK,
            "sel": list(sel)}


# layanan.py tiruan: perilaku diatur lewat isi berkas MODE di folder yang sama.
LAYANAN_TIRUAN = textwrap.dedent('''
    import json, os, sys
    mode = open("MODE").read().strip()
    if mode == "gagal-muat":
        print(json.dumps({"ok": False, "siap": False, "pesan": "bobot hilang"}), flush=True); sys.exit(1)
    with open("JUMLAH-MUAT", "a") as f:
        f.write("x")
    print(json.dumps({"ok": True, "siap": True, "gpu": "Tiruan", "backend": "Uji", "detikMuat": 0}), flush=True)
    for baris in sys.stdin:
        if mode == "mati":
            sys.exit(3)
        path = json.loads(baris)["path"]
        ann = {"segmentation": [[1, 1, 9, 1, 9, 9]], "bbox": [1, 1, 8, 8], "atribut": {
            "diameter_px": 100.0, "p_hipokrom": 0.9, "p_bentuk": [0.0] * 10, "tepi": False, "skor": 0.8}}
        print(json.dumps({"ok": True, "lebar": 10, "tinggi": 10, "detik": 0.01, "ambangMikrositPx": 256.0,
                          "bentuk": %s, "sel": [ann], "path": path}), flush=True)
''' % json.dumps(BENTUK))


class TestKeDeteksi(unittest.TestCase):
    def test_atribut_dan_kelas(self):
        d = model_asli.ke_deteksi(hasil(
            ann(300, 0.1),                                   # normal
            ann(200, 0.1),                                   # mikrosit
            ann(300, 0.8),                                   # hipokrom
            ann(200, 0.8),                                   # hipokrom + mikrosit -> Hypochromia (15 -> 11)
            ann(300, 0.8, {"Target": 0.7, "Burr": 0.9}),     # bentuk menang atas hipokrom; Burr lebih yakin
            ann(300, 0.8, {"Ovalocyte": 0.9}),               # hipokrom menang atas ovalosit
            ann(300, 0.1, tepi=True),                        # terpotong tepi -> Uncategorised
        ))
        kelas = [x["classLabel"] for x in d]
        self.assertEqual(kelas, ["Normal cell", "Microcyte", "Hypochromia", "Hypochromia", "Burr cell",
                                 "Hypochromia", "Uncategorised"])
        self.assertEqual(d[4]["attributes"]["bentuk"], ["Burr", "Target"])
        self.assertEqual(d[1]["attributes"], {"ukuran": "mikrosit", "warna": "normokrom", "bentuk": []})
        self.assertIsNone(d[6]["attributes"]["ukuran"])
        self.assertTrue(d[6]["model"]["tepi"])

    def test_bentuk_kontrak_mock(self):
        d = model_asli.ke_deteksi(hasil(ann(300, 0.1, skor=0.87654)))[0]
        self.assertEqual(d["mask"], [[10, 10], [50, 10], [50, 50], [10, 50]])
        self.assertEqual(d["bbox"], [10.0, 10.0, 40.0, 40.0])
        self.assertEqual(d["confidence"], 0.877)
        self.assertEqual(d["classLabel"], RBC_CLASS_LABELS[d["classIndex"]])

    def test_poligon_rusak_dilewati(self):
        rusak = ann(300, 0.1)
        rusak["segmentation"] = [[1, 1, 2, 2]]
        self.assertEqual(model_asli.ke_deteksi(hasil(rusak, ann(300, 0.1)))[0]["id"], 1)


class TestLayanan(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP, ignore_errors=True)
        os.makedirs(TMP)
        with open(os.path.join(TMP, "layanan.py"), "w") as f:
            f.write(LAYANAN_TIRUAN)
        self.mode("normal")
        self.config = {"modelPath": TMP, "pythonPath": sys.executable, "lowConfidenceThreshold": 70}
        self.gambar = os.path.join(TMP, "sel.png")
        cv2.imwrite(self.gambar, np.full((20, 30, 3), 200, np.uint8))
        model_asli._layanan.tutup()

    def tearDown(self):
        model_asli._layanan.tutup()

    def mode(self, m):
        with open(os.path.join(TMP, "MODE"), "w") as f:
            f.write(m)

    def jumlah_muat(self):
        p = os.path.join(TMP, "JUMLAH-MUAT")
        return len(open(p).read()) if os.path.exists(p) else 0

    def test_aktif_hanya_dengan_folder_model(self):
        self.assertTrue(model_asli.aktif(self.config))
        self.assertFalse(model_asli.aktif({"modelPath": ""}))
        self.assertFalse(model_asli.aktif({"modelPath": "tes"}))  # snapshot v0.1.0: path lama tetap mock

    def test_dimuat_sekali(self):
        for _ in range(3):
            dets, info = model_asli.segmentasi(self.config, self.gambar)
        self.assertEqual(self.jumlah_muat(), 1)
        self.assertEqual(dets[0]["classLabel"], "Hypochromia")
        self.assertEqual(info["gpu"], "Tiruan")
        self.assertEqual(info["backend"], "Uji")
        self.assertTrue(model_asli.status()["loaded"])

    def test_muat_di_latar(self):
        t = model_asli.muat_di_latar(self.config)
        t.join(10)
        self.assertTrue(model_asli.status()["loaded"])
        self.assertFalse(model_asli.status()["loading"])
        model_asli.segmentasi(self.config, self.gambar)  # memakai proses yang sudah dimuat
        self.assertEqual(self.jumlah_muat(), 1)
        self.assertIsNone(model_asli.muat_di_latar({"modelPath": ""}))  # model uji: tidak ada yang dimuat

    def test_muat_di_latar_gagal(self):
        self.mode("gagal-muat")
        model_asli.muat_di_latar(self.config).join(10)
        st = model_asli.status()
        self.assertFalse(st["loaded"])
        self.assertIn("bobot hilang", st["error"])
        client = flask_app.test_client()
        with mock.patch("segmentation.routes._load_model_config", return_value=self.config):
            msg = client.get("/api/segmentation/model-status").get_json()["message"]
        self.assertIn("Gagal dimuat", msg)

    def test_gagal_muat(self):
        self.mode("gagal-muat")
        with self.assertRaisesRegex(model_asli.ModelError, "bobot hilang"):
            model_asli.segmentasi(self.config, self.gambar)
        self.assertFalse(model_asli.status()["loaded"])

    def test_proses_mati_dimulai_ulang(self):
        self.mode("mati")
        with self.assertRaisesRegex(model_asli.ModelError, "berhenti"):
            model_asli.segmentasi(self.config, self.gambar)
        self.mode("normal")
        model_asli.segmentasi(self.config, self.gambar)
        self.assertEqual(self.jumlah_muat(), 2)

    def test_python_tidak_ada(self):
        with self.assertRaisesRegex(model_asli.ModelError, "Python model tidak ditemukan"):
            model_asli.segmentasi({**self.config, "pythonPath": os.path.join(TMP, "tidak-ada")}, self.gambar)

    def test_route_run_dan_status(self):
        client = flask_app.test_client()
        with mock.patch("segmentation.routes._load_model_config", return_value=self.config):
            res = client.post("/api/segmentation/run", json={"path": self.gambar}).get_json()
            status = client.get("/api/segmentation/model-status").get_json()
        self.assertTrue(res["ok"])
        self.assertFalse(res["mock"])
        self.assertEqual(res["classCounts"]["Hypochromia"], 1)
        self.assertEqual((res["imageWidth"], res["imageHeight"]), (30, 20))
        self.assertFalse(status["usingMock"])
        self.assertTrue(status["modelLoaded"])
        self.assertEqual(status["outputType"], "attributes")
        self.assertIn("Tiruan, Uji", status["message"])
        self.assertIn("Tiruan, Uji", res["message"])

    def test_route_run_gagal_bukan_mock(self):
        self.mode("gagal-muat")
        client = flask_app.test_client()
        with mock.patch("segmentation.routes._load_model_config", return_value=self.config):
            res = client.post("/api/segmentation/run", json={"path": self.gambar})
        self.assertEqual(res.status_code, 500)  # tidak diam-diam jatuh ke hasil acak
        self.assertIn("bobot hilang", res.get_json()["message"])


if __name__ == "__main__":
    unittest.main()
