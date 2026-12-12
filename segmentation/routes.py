"""Route segmentasi: kelas, pilih/jalankan/muat/simpan hasil, batch, ringkasan, status dan konfigurasi model."""

import csv
import json
import os
import threading
import time
from datetime import datetime

import cv2
import numpy as np
from flask import jsonify, request

from config import (
    DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    MODEL_CONFIG_PATH,
    RBC_CLASS_COLORS,
    RBC_CLASS_LABELS,
    SEGMENTATION_LOG_FIELDNAMES,
    SEGMENTATION_LOG_FILENAME,
)
from csvlog import _ensure_log_columns, segmentation_log_lock
from segmentation import segmentation_bp
from segmentation import model_asli
from segmentation.mock_model import generate_mock_instance_segmentation
from attributes import BENTUK, UKURAN, WARNA, clean, derived_class_index
from rating import rating_summary
from segmentation.storage import active_detections, _latest_segmentation_rows, _load_model_config, _load_segmentation_detail_file
from utils import frame_to_png_base64


# ---------------------------------------------------------------------------
# Routes - segmentasi & klasifikasi morfologi sel
# ---------------------------------------------------------------------------
# Scaffold UI + hasil DUMMY dulu -- model instance segmentation beneran
# (rencana: Mask R-CNN/Detectron2, dilatih dari RBC Chula dataset) belum
# dilatih/dipasang. Kontrak response endpoint-endpoint ini sudah dirancang
# final (bukan sekadar placeholder acak) supaya begitu model beneran
# dipasang, frontend nggak perlu diubah lagi.
@segmentation_bp.route("/api/segmentation/classes")
def api_segmentation_classes():
    return jsonify([
        {"index": i, "label": label, "color": RBC_CLASS_COLORS[i]}
        for i, label in enumerate(RBC_CLASS_LABELS)
    ])


@segmentation_bp.route("/api/segmentation/attributes", methods=["GET", "POST"])
def api_segmentation_attributes():
    """GET: kosakata atribut (ukuran, warna, kelompok bentuk). POST {attributes}:
    kelas turunan untuk mode review "Ukuran, bentuk, warna" (attributes.py)."""
    if request.method == "GET":
        return jsonify({"ukuran": UKURAN, "warna": WARNA, "bentuk": list(BENTUK)})
    attrs = clean((request.json or {}).get("attributes"))
    if attrs is None:
        return jsonify({"ok": False, "message": "Atribut tidak valid."}), 400
    index = derived_class_index(attrs)
    return jsonify({"ok": True, "attributes": attrs, "classIndex": index, "classLabel": RBC_CLASS_LABELS[index]})


@segmentation_bp.route("/api/segmentation/select-image", methods=["POST"])
def api_segmentation_select_image():
    """Buka dialog pilih file gambar NATIVE lewat tkinter, baca isinya, dan
    kirim balik sebagai base64 buat preview (konsisten dengan pola
    /api/capture yang sudah ada -- bukan serve file lewat URL)."""
    result = {"path": None}

    def open_dialog():
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        result["path"] = filedialog.askopenfilename(
            title="Pilih Citra Apusan Darah",
            filetypes=[
                ("Gambar", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff"),
                ("Semua file", "*.*"),
            ],
        )
        root.destroy()

    t = threading.Thread(target=open_dialog)
    t.start()
    t.join()

    if not result["path"]:
        return jsonify({"ok": False}), 400

    frame = cv2.imread(result["path"])
    if frame is None:
        return jsonify({"ok": False, "message": "Gagal membaca file gambar."}), 400

    b64 = frame_to_png_base64(frame)
    height, width = frame.shape[:2]
    return jsonify({
        "ok": True,
        "path": result["path"],
        "filename": os.path.basename(result["path"]),
        "image": b64,
        "width": width,
        "height": height,
    })


@segmentation_bp.route("/api/segmentation/open-path", methods=["POST"])
def api_segmentation_open_path():
    """Buka gambar sumber dari path yang sudah diketahui (tanpa dialog),
    dipakai untuk melanjutkan draf koreksi setelah aplikasi tertutup (UC-10)."""
    path = ((request.json or {}).get("path") or "").strip()
    if not path or not os.path.isfile(path):
        return jsonify({"ok": False, "message": f"Gambar sumber tidak ditemukan: {path}"}), 400
    frame = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        return jsonify({"ok": False, "message": "Gagal membaca file gambar."}), 400
    height, width = frame.shape[:2]
    return jsonify({
        "ok": True,
        "path": path,
        "filename": os.path.basename(path),
        "image": frame_to_png_base64(frame),
        "width": width,
        "height": height,
    })


@segmentation_bp.route("/api/segmentation/run", methods=["POST"])
def api_segmentation_run():
    """PLACEHOLDER -- model instance segmentation beneran (Mask R-CNN/
    Detectron2, dilatih dari RBC Chula dataset) belum dilatih & dipasang.
    Endpoint ini mengembalikan deteksi DUMMY (lihat
    generate_mock_instance_segmentation) supaya seluruh alur UI bisa
    dibangun & dites duluan. Begitu modelnya siap, ganti isi fungsi ini jadi
    manggil inference beneran -- kontrak response-nya (detections +
    classCounts) dipertahankan supaya frontend nggak perlu diubah lagi."""
    data = request.json or {}
    path = (data.get("path") or "").strip()
    if not path or not os.path.isfile(path):
        return jsonify({"ok": False, "message": "Gambar sumber tidak valid."}), 400

    frame = cv2.imread(path)
    if frame is None:
        return jsonify({"ok": False, "message": "Gagal membaca gambar sumber."}), 400

    config = _load_model_config()
    if model_asli.aktif(config):
        try:
            detections, info = model_asli.segmentasi(config, path)
        except model_asli.ModelError as e:
            return jsonify({"ok": False, "message": f"Model gagal: {e}"}), 500
        class_counts = {label: 0 for label in RBC_CLASS_LABELS}
        for d in detections:
            class_counts[d["classLabel"]] += 1
        height, width = frame.shape[:2]
        return jsonify({
            "ok": True,
            "mock": False,
            "message": f"Segmentasi model selesai dalam {info['seconds']} detik "
                       f"({', '.join(filter(None, (info['gpu'], info.get('backend'))))}).",
            "imageWidth": width,
            "imageHeight": height,
            "detections": detections,
            "classCounts": class_counts,
        })

    # Simulasi waktu proses model beneran, biar indikator progres di UI ada
    # gunanya buat dites -- kecilkan/hapus begitu inference asli dipasang.
    time.sleep(1.2)

    detections = generate_mock_instance_segmentation(frame, _load_model_config().get("outputType", "single"))
    class_counts = {label: 0 for label in RBC_CLASS_LABELS}
    for d in detections:
        class_counts[d["classLabel"]] += 1

    height, width = frame.shape[:2]
    return jsonify({
        "ok": True,
        "mock": True,
        "message": (
            "Hasil DUMMY/Placeholder"
        ),
        "imageWidth": width,
        "imageHeight": height,
        "detections": detections,
        "classCounts": class_counts,
    })


@segmentation_bp.route("/api/segmentation/load", methods=["POST"])
def api_segmentation_load():
    """Buka file JSON hasil segmentasi yang sudah pernah disimpan lewat
    /api/segmentation/save, muat balik detections-nya (termasuk koreksi
    manual sebelumnya kalau ada), dan coba baca ulang gambar sumbernya buat
    preview -- biar user bisa lihat & lanjut koreksi tanpa mulai dari nol."""
    result = {"path": None}

    def open_dialog():
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        result["path"] = filedialog.askopenfilename(
            title="Pilih File Hasil Segmentasi (JSON)",
            filetypes=[("Hasil segmentasi (JSON)", "*.json"), ("Semua file", "*.*")],
        )
        root.destroy()

    t = threading.Thread(target=open_dialog)
    t.start()
    t.join()

    if not result["path"]:
        return jsonify({"ok": False}), 400

    return jsonify(_load_segmentation_detail_file(result["path"]))


@segmentation_bp.route("/api/segmentation/load-path", methods=["POST"])
def api_segmentation_load_path():
    """Sama seperti /api/segmentation/load, tapi path file JSON-nya dikirim
    langsung dari frontend (klik salah satu baris di daftar "Hasil di
    Folder Ini"), TANPA buka dialog file lagi -- dipakai buat review hasil
    batch (banyak gambar sekaligus, mis. satu pasien ~20 capture) tanpa
    perlu buka-tutup dialog satu-satu per gambar."""
    data = request.json or {}
    detail_path = (data.get("path") or "").strip()
    if not detail_path or not os.path.isfile(detail_path):
        return jsonify({"ok": False, "message": "File hasil tidak valid."}), 400
    return jsonify(_load_segmentation_detail_file(detail_path))


@segmentation_bp.route("/api/segmentation/list-results")
def api_segmentation_list_results():
    """Daftar hasil segmentasi TERBARU per gambar sumber di satu folder
    (dibaca dari segmentation_log.csv) -- ditampilkan sebagai daftar yang
    bisa diklik satu-satu di dalam aplikasi (lewat /load-path).

    Satu gambar bisa saja tercatat berkali-kali di log (mis. diproses
    individual dulu, terus ikut ke-proses lagi lewat batch, atau batch
    dijalankan dua kali) -- karena hasilnya masih DUMMY/acak, tiap proses
    ulang menghasilkan deteksi yang beda. Supaya nggak ambigu "yang mana
    yang berlaku", di sini CUMA baris dengan timestamp TERBARU per
    source_image yang ditampilkan; baris-baris lama tetap ada di CSV
    (nggak dihapus, buat jejak audit) tapi disembunyikan dari daftar ini."""
    folder = (request.args.get("folder") or "").strip()
    if not folder or not os.path.isdir(folder):
        return jsonify({"ok": False, "message": "Folder tidak valid."}), 400

    try:
        rows = _latest_segmentation_rows(folder)
    except OSError as e:
        return jsonify({"ok": False, "message": f"Gagal membaca log: {e}"}), 500

    results = [
        {
            "detailPath": os.path.join(folder, row.get("detail_file")),
            "detailFile": row.get("detail_file"),
            "sourceImage": row.get("source_image"),
            "patientId": row.get("patient_id"),
            "totalCells": row.get("total_cells"),
            "timestamp": row.get("timestamp"),
            "isDuplicate": (row.get("is_duplicate") or "0") == "1",
            "duplicateOfFile": row.get("duplicate_of") or None,
        }
        for row in rows
        if row.get("detail_file")
    ]
    results.sort(key=lambda r: r["timestamp"] or "", reverse=True)
    return jsonify({"ok": True, "folder": folder, "results": results})


@segmentation_bp.route("/api/segmentation/save", methods=["POST"])
def api_segmentation_save():
    """Simpan hasil segmentasi (termasuk koreksi manual dari UI, kalau ada)
    ke dua tempat, keduanya di folder yang sama dengan gambar sumbernya:
      1. File JSON detail per-sel (mask polygon, confidence, status koreksi)
      2. Satu baris ringkasan di segmentation_log.csv (jumlah sel per kelas
         -- format kolom per kelas biar gampang dianalisis langsung di Excel)

    Sebelum benar-benar nulis, dicek dulu apakah hasil ini PERSIS SAMA
    (total sel + jumlah per kelas identik) dengan hasil TERAKHIR yang sudah
    tersimpan buat gambar yang sama -- kalau iya dan client belum kirim
    `force: true`, nggak jadi ditulis, cuma balikin `needsConfirmation` biar
    frontend nanya dulu ke user (lihat doSaveSegmentation()). Ini buat
    nyegah folder numpuk banyak file JSON isinya sama persis tanpa sadar.
    """
    data = request.json or {}
    path = (data.get("path") or "").strip()
    patient_id = (data.get("patientId") or "").strip()
    detections = data.get("detections") or []
    force = bool(data.get("force"))
    label_mode = "attributes" if data.get("labelMode") == "attributes" else "single"

    if not path or not os.path.isfile(path):
        return jsonify({"ok": False, "message": "Gambar sumber tidak valid."}), 400
    if not detections:
        return jsonify({"ok": False, "message": "Belum ada hasil segmentasi untuk disimpan."}), 400

    folder = os.path.dirname(path)
    base_name = os.path.splitext(os.path.basename(path))[0]
    source_image_basename = os.path.basename(path)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    counted = active_detections(detections)  # tanpa sel yang dihapus dokter
    class_counts = {label: 0 for label in RBC_CLASS_LABELS}
    for d in counted:
        label = d.get("correctedClassLabel") or d.get("classLabel")
        if label in class_counts:
            class_counts[label] += 1

    # Agregasi penilaian dokter per sel (doctorVerdict: "correct"/"incorrect"/
    # null kalau belum direview) -- dipakai buat kolom ringkasan di
    # segmentation_log.csv & laporan Excel (lihat api_segmentation_export_report).
    doctor_correct_count = sum(1 for d in counted if d.get("doctorVerdict") == "correct")
    doctor_incorrect_count = sum(1 for d in counted if d.get("doctorVerdict") == "incorrect")
    doctor_reviewed_count = doctor_correct_count + doctor_incorrect_count

    with segmentation_log_lock:
        log_path = os.path.join(folder, SEGMENTATION_LOG_FILENAME)
        _ensure_log_columns(log_path, SEGMENTATION_LOG_FIELDNAMES)

        prev_row = next(
            (r for r in _latest_segmentation_rows(folder) if r.get("source_image") == source_image_basename),
            None,
        )
        is_duplicate = False
        duplicate_of = ""
        if prev_row is not None:
            # Duplikat = isi deteksi persis sama dengan hasil tersimpan terakhir
            # (sel, kelas koreksi, DAN penilaian dokter). Dulu hanya jumlah per
            # kelas yang dibandingkan, sehingga review dokter yang hanya menambah
            # verdict dianggap duplikat dan bisa batal tersimpan.
            try:
                with open(os.path.join(folder, prev_row.get("detail_file") or ""), encoding="utf-8") as f:
                    is_duplicate = json.load(f).get("detections") == detections
            except (OSError, ValueError):
                try:
                    prev_total = int(prev_row.get("total_cells") or 0)
                    counts_match = all(
                        int(prev_row.get(label) or 0) == class_counts[label] for label in RBC_CLASS_LABELS
                    )
                    verdicts_match = (
                        int(prev_row.get("doctor_correct_count") or 0) == doctor_correct_count
                        and int(prev_row.get("doctor_incorrect_count") or 0) == doctor_incorrect_count
                    )
                    is_duplicate = counts_match and verdicts_match and prev_total == len(counted)
                except (TypeError, ValueError):
                    is_duplicate = False
            if is_duplicate:
                duplicate_of = prev_row.get("detail_file") or ""

        if is_duplicate and not force:
            return jsonify({
                "ok": True,
                "needsConfirmation": True,
                "isDuplicate": True,
                "lastTimestamp": prev_row.get("timestamp"),
                "lastDetailFile": duplicate_of,
            })

        detail_filename = f"{base_name}_segmentation_{timestamp}.json"
        detail_path = os.path.join(folder, detail_filename)
        # Timestamp cuma presisi per detik -- kalau ada dua save dalam detik
        # yang sama (mis. warning duplikat lalu langsung "tetap simpan"),
        # nama filenya bakal sama & nimpa file sebelumnya. Tambah suffix
        # numerik biar tetap unik.
        dedup_suffix = 1
        while os.path.exists(detail_path):
            detail_filename = f"{base_name}_segmentation_{timestamp}-{dedup_suffix}.json"
            detail_path = os.path.join(folder, detail_filename)
            dedup_suffix += 1
        try:
            detail = {
                "timestamp": timestamp,
                "patientId": patient_id,
                "sourceImage": path,
                "detections": detections,
                "isDuplicate": is_duplicate,
                "duplicateOfFile": duplicate_of or None,
            }
            # Mode review atribut dicatat per hasil (F15); mode satu kelas = bawaan,
            # tidak ditulis supaya bentuk file v0.1.0 tidak berubah.
            if label_mode == "attributes":
                detail["labelMode"] = label_mode
            with open(detail_path, "w", encoding="utf-8") as f:
                json.dump(detail, f, ensure_ascii=False, indent=2)
        except OSError as e:
            return jsonify({"ok": False, "message": f"Gagal menyimpan file detail: {e}"}), 500

        is_new = not os.path.exists(log_path)
        row = {
            "timestamp": timestamp,
            "patient_id": patient_id or "?",
            "source_image": source_image_basename,
            "detail_file": detail_filename,
            "total_cells": len(counted),
            "is_duplicate": "1" if is_duplicate else "0",
            "duplicate_of": duplicate_of,
            "doctor_reviewed_count": doctor_reviewed_count,
            "doctor_correct_count": doctor_correct_count,
            "doctor_incorrect_count": doctor_incorrect_count,
            **class_counts,
        }
        try:
            with open(log_path, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=SEGMENTATION_LOG_FIELDNAMES)
                if is_new:
                    writer.writeheader()
                writer.writerow(row)
        except OSError as e:
            return jsonify({"ok": False, "message": f"Gagal menulis log: {e}"}), 500

    return jsonify({
        "ok": True,
        "detailPath": detail_path,
        "logPath": log_path,
        "totalCells": len(counted),
        "isDuplicate": is_duplicate,
    })


@segmentation_bp.route("/api/segmentation/batch-select", methods=["POST"])
def api_segmentation_batch_select():
    """Dialog pilih FOLDER buat proses batch -- daftar file gambar langsung
    di dalam folder itu (bukan rekursif ke subfolder) dikembalikan supaya
    frontend bisa konfirmasi dulu jumlahnya ke user sebelum benar-benar
    diproses (bisa makan waktu kalau isinya banyak)."""
    result = {"path": None}

    def open_dialog():
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        result["path"] = filedialog.askdirectory(title="Pilih Folder Citra untuk Diproses Batch")
        root.destroy()

    t = threading.Thread(target=open_dialog)
    t.start()
    t.join()

    if not result["path"]:
        return jsonify({"ok": False}), 400

    image_exts = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
    try:
        files = sorted(
            f for f in os.listdir(result["path"])
            if f.lower().endswith(image_exts) and os.path.isfile(os.path.join(result["path"], f))
        )
    except OSError as e:
        return jsonify({"ok": False, "message": f"Gagal membaca isi folder: {e}"}), 400

    unworthy, rated = rating_summary(result["path"])
    return jsonify({
        "ok": True, "folder": result["path"], "files": files,
        # Penilaian citra (F14) dilakukan sebelum analisis; citra tidak layak dilewati.
        "unworthy": sum(1 for f in files if f in unworthy),
        "unrated": sum(1 for f in files if f not in rated),
    })


@segmentation_bp.route("/api/segmentation/batch-run", methods=["POST"])
def api_segmentation_batch_run():
    """PLACEHOLDER -- proses SEMUA gambar dalam satu folder sekaligus:
    jalankan (mock) instance segmentation + langsung simpan hasilnya (JSON
    detail + baris di segmentation_log.csv) untuk tiap gambar, tanpa jeda
    buat koreksi manual per gambar (koreksi tetap bisa dilakukan belakangan
    per file lewat "Muat Hasil Tersimpan"). Model instance segmentation
    beneran belum dilatih -- begitu siap, ganti pemanggilan
    generate_mock_instance_segmentation() di bawah jadi inference asli,
    sisanya (penyimpanan, agregasi) nggak perlu diubah."""
    data = request.json or {}
    folder = (data.get("folder") or "").strip()
    patient_id = (data.get("patientId") or "").strip()
    skip_existing = bool(data.get("skipExisting"))
    skip_unworthy = data.get("skipUnworthy", True)  # bawaan: lewati citra yang dinilai tidak layak
    if not folder or not os.path.isdir(folder):
        return jsonify({"ok": False, "message": "Folder tidak valid."}), 400

    image_exts = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
    files = sorted(
        f for f in os.listdir(folder)
        if f.lower().endswith(image_exts) and os.path.isfile(os.path.join(folder, f))
    )
    if not files:
        return jsonify({"ok": False, "message": "Tidak ada file gambar di folder ini."}), 400

    model_config = _load_model_config()
    use_model = model_asli.aktif(model_config)
    grand_total_counts = {label: 0 for label in RBC_CLASS_LABELS}
    per_image_results = []
    already_processed = set()
    unworthy = rating_summary(folder)[0] if skip_unworthy else set()

    with segmentation_log_lock:
        log_path = os.path.join(folder, SEGMENTATION_LOG_FILENAME)
        _ensure_log_columns(log_path, SEGMENTATION_LOG_FIELDNAMES)
        is_new_log = not os.path.exists(log_path)

        if skip_existing and os.path.isfile(log_path):
            try:
                with open(log_path, "r", newline="", encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        si = row.get("source_image")
                        if si:
                            already_processed.add(si)
            except OSError:
                pass

        for fname in files:
            if fname in unworthy:
                per_image_results.append({
                    "filename": fname, "ok": True, "skipped": True, "unworthy": True,
                    "message": "Dilewati -- dinilai tidak layak oleh dokter.",
                })
                continue
            if skip_existing and fname in already_processed:
                per_image_results.append({
                    "filename": fname, "ok": True, "skipped": True,
                    "message": "Dilewati -- sudah pernah diproses sebelumnya.",
                })
                continue

            fpath = os.path.join(folder, fname)
            frame = cv2.imread(fpath)
            if frame is None:
                per_image_results.append({"filename": fname, "ok": False, "message": "Gagal dibaca."})
                continue

            if use_model:
                try:
                    detections, _ = model_asli.segmentasi(model_config, fpath)
                except model_asli.ModelError as e:
                    per_image_results.append({"filename": fname, "ok": False, "message": f"Model gagal: {e}"})
                    continue
            else:
                # Delay simulasi diperkecil dibanding mode satu-gambar, biar
                # batch banyak file nggak kelamaan (delay ini murni buat placeholder).
                time.sleep(0.3)
                detections = generate_mock_instance_segmentation(frame, model_config.get("outputType", "single"))

            base_name = os.path.splitext(fname)[0]
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            detail_filename = f"{base_name}_segmentation_{timestamp}.json"
            detail_path = os.path.join(folder, detail_filename)
            try:
                with open(detail_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "timestamp": timestamp,
                        "patientId": patient_id,
                        "sourceImage": fpath,
                        "detections": detections,
                    }, f, ensure_ascii=False, indent=2)
            except OSError as e:
                per_image_results.append({"filename": fname, "ok": False, "message": f"Gagal menyimpan detail: {e}"})
                continue

            class_counts = {label: 0 for label in RBC_CLASS_LABELS}
            for d in detections:
                class_counts[d["classLabel"]] += 1
                grand_total_counts[d["classLabel"]] += 1

            row = {
                "timestamp": timestamp,
                "patient_id": patient_id or "?",
                "source_image": fname,
                "detail_file": detail_filename,
                "total_cells": len(detections),
                "is_duplicate": "0",  # batch selalu jalankan segmentasi baru, nggak dicek duplikat
                "duplicate_of": "",
                # Hasil batch murni mock otomatis, belum pernah direview dokter
                # satu-satu -- kolomnya tetap diisi 0 biar CSV konsisten.
                "doctor_reviewed_count": 0,
                "doctor_correct_count": 0,
                "doctor_incorrect_count": 0,
                **class_counts,
            }
            try:
                with open(log_path, "a", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=SEGMENTATION_LOG_FIELDNAMES)
                    if is_new_log:
                        writer.writeheader()
                        is_new_log = False
                    writer.writerow(row)
            except OSError as e:
                per_image_results.append({"filename": fname, "ok": False, "message": f"Gagal menulis log: {e}"})
                continue

            per_image_results.append({
                "filename": fname,
                "ok": True,
                "totalCells": len(detections),
                "classCounts": class_counts,
                "detailFile": detail_filename,
            })

    total_unworthy = sum(1 for r in per_image_results if r.get("unworthy"))
    total_skipped = sum(1 for r in per_image_results if r.get("skipped")) - total_unworthy
    total_processed = sum(1 for r in per_image_results if r["ok"] and not r.get("skipped"))
    total_failed = sum(1 for r in per_image_results if not r["ok"])
    if use_model:
        message = (
            f"Batch selesai dengan model: {total_processed} gambar diproses"
            + (f", {total_skipped} dilewati (sudah ada)" if total_skipped else "")
            + (f", {total_unworthy} dilewati (tidak layak)" if total_unworthy else "")
            + (f", {total_failed} gagal" if total_failed else "")
            + ". Hasil belum direview dokter."
        )
    else:
        message = (
            f"Batch selesai dengan model uji (kelas acak): {total_processed} gambar diproses"
            + (f", {total_skipped} dilewati (sudah ada)" if total_skipped else "")
            + (f", {total_unworthy} dilewati (tidak layak)" if total_unworthy else "")
            + ". Model asli belum dilatih."
        )
    return jsonify({
        "ok": True,
        "mock": not use_model,
        "folder": folder,
        "totalImages": len(files),
        "totalImagesOk": sum(1 for r in per_image_results if r["ok"]),
        "totalSkipped": total_skipped,
        "totalUnworthy": total_unworthy,
        "grandTotalCounts": grand_total_counts,
        "perImage": per_image_results,
        "message": message,
    })


@segmentation_bp.route("/api/segmentation/check-existing")
def api_segmentation_check_existing():
    """Cek apakah satu gambar (by path) sudah pernah punya hasil segmentasi
    tersimpan di segmentation_log.csv folder yang sama -- dipakai buat
    warning sebelum reprocess individual (biar nggak nggak sadar bikin
    hasil baru yang beda random dari yang lama, lihat juga skipExisting di
    /batch-run buat kasus batch)."""
    path = (request.args.get("path") or "").strip()
    if not path:
        return jsonify({"exists": False})

    folder = os.path.dirname(path)
    fname = os.path.basename(path)
    log_path = os.path.join(folder, SEGMENTATION_LOG_FILENAME)
    if not os.path.isfile(log_path):
        return jsonify({"exists": False})

    latest = None
    try:
        with open(log_path, "r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("source_image") != fname:
                    continue
                ts = row.get("timestamp") or ""
                if latest is None or ts >= (latest.get("timestamp") or ""):
                    latest = row
    except OSError:
        return jsonify({"exists": False})

    if latest is None:
        return jsonify({"exists": False})

    return jsonify({
        "exists": True,
        "detailFile": latest.get("detail_file"),
        "totalCells": latest.get("total_cells"),
        "timestamp": latest.get("timestamp"),
    })


@segmentation_bp.route("/api/segmentation/patient-summary")
def api_segmentation_patient_summary():
    """Agregasi segmentation_log.csv per patient_id dalam satu folder --
    total gambar, total sel, dan breakdown per kelas.

    Dedup dulu per source_image (ambil baris TERBARU aja per gambar,
    sama seperti /api/segmentation/list-results) SEBELUM diagregasi --
    kalau tidak, gambar yang kebetulan diproses lebih dari sekali
    (individual lalu ikut batch, atau batch dijalankan dua kali) bakal
    kehitung dobel/lebih di total & breakdown per kelas."""
    folder = (request.args.get("folder") or "").strip()
    if not folder or not os.path.isdir(folder):
        return jsonify({"ok": False, "message": "Folder tidak valid."}), 400

    try:
        rows = _latest_segmentation_rows(folder)
    except OSError as e:
        return jsonify({"ok": False, "message": f"Gagal membaca log: {e}"}), 500

    patients = {}
    for row in rows:
        pid = row.get("patient_id") or "?"
        if pid not in patients:
            patients[pid] = {
                "patientId": pid,
                "totalImages": 0,
                "totalCells": 0,
                "totalReviewed": 0,
                "totalCorrect": 0,
                "totalIncorrect": 0,
                "classCounts": {label: 0 for label in RBC_CLASS_LABELS},
            }
        patients[pid]["totalImages"] += 1
        try:
            patients[pid]["totalCells"] += int(row.get("total_cells") or 0)
        except ValueError:
            pass
        for key, field in (
            ("totalReviewed", "doctor_reviewed_count"),
            ("totalCorrect", "doctor_correct_count"),
            ("totalIncorrect", "doctor_incorrect_count"),
        ):
            try:
                patients[pid][key] += int(row.get(field) or 0)
            except (ValueError, TypeError):
                pass
        for label in RBC_CLASS_LABELS:
            try:
                patients[pid]["classCounts"][label] += int(row.get(label) or 0)
            except (ValueError, TypeError):
                pass

    return jsonify({
        "ok": True,
        "patients": sorted(patients.values(), key=lambda p: p["patientId"]),
    })


@segmentation_bp.route("/api/segmentation/model-status")
def api_segmentation_model_status():
    config = _load_model_config()
    model_path = (config.get("modelPath") or "").strip()
    if model_asli.aktif(config):
        state = model_asli.status()
        return jsonify({
            "ok": True,
            "usingMock": False,
            "modelPath": model_path,
            "modelFileFound": True,
            "modelLoaded": state["loaded"],
            "modelLoading": state["loading"],
            "lowConfidenceThreshold": config["lowConfidenceThreshold"],
            "outputType": "attributes",  # model asli selalu multi-label (ukuran, bentuk, warna)
            "message": (
                "Model asli: Cellpose-SAM prune30 + ConvNeXt-atto (rbc-model-jetson). "
                + (f"Sudah dimuat ({', '.join(filter(None, (state['gpu'], state.get('backend'))))})." if state["loaded"]
                   else "Sedang dimuat di latar belakang (±15-20 detik)." if state["loading"]
                   else f"Gagal dimuat: {state['error']} Dicoba lagi saat segmentasi." if state["error"]
                   else "Dimuat saat segmentasi pertama (±15-20 detik).")
            ),
        })
    model_file_found = bool(model_path) and os.path.isfile(model_path)
    if model_path:
        detail = (
            f'Path model tersimpan ("{model_path}"), tapi kode inference asli belum '
            "dipasang."
        )
    else:
        detail = "Belum ada path model dikonfigurasi."
    return jsonify({
        "ok": True,
        "usingMock": True,
        "modelPath": model_path,
        "modelFileFound": model_file_found,
        "lowConfidenceThreshold": config["lowConfidenceThreshold"],
        "outputType": config.get("outputType", "single"),
        "message": "Hasil segmentasi masih dari model uji: kelas sel diisi acak. " + detail,
    })


@segmentation_bp.route("/api/segmentation/model-config", methods=["POST"])
def api_segmentation_model_config():
    data = request.json or {}
    model_path = (data.get("modelPath") or "").strip()
    try:
        threshold = int(data.get("lowConfidenceThreshold"))
        if not (1 <= threshold <= 100):
            raise ValueError
    except (TypeError, ValueError):
        threshold = DEFAULT_LOW_CONFIDENCE_THRESHOLD
    # Jenis keluaran model: "single" (satu kelas per sel) atau "attributes"
    # (ukuran, bentuk, warna + kelas turunan). Untuk model asli nanti diambil
    # dari metadata model; selama mock, menentukan apa yang dikeluarkan mock.
    output_type = data.get("outputType") if data.get("outputType") in ("single", "attributes") else "single"
    # Kunci lain di file (mis. pythonPath untuk model asli) dipertahankan.
    stored = {k: v for k, v in _load_model_config().items() if k not in ("modelPath", "lowConfidenceThreshold", "outputType")}
    try:
        with open(MODEL_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(
                {"modelPath": model_path, "lowConfidenceThreshold": threshold, "outputType": output_type, **stored},
                f, ensure_ascii=False, indent=2,
            )
    except OSError as e:
        return jsonify({"ok": False, "message": f"Gagal menyimpan konfigurasi: {e}"}), 500
    return jsonify({"ok": True, "modelPath": model_path, "lowConfidenceThreshold": threshold,
                    "outputType": output_type})
