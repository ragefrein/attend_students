"""
routes/face.py
All face-related endpoints:
  POST /api/face/upload-sample   – submit single photo
  POST /api/face/webcam-sample   – submit base64 frame from webcam
  POST /api/face/train           – train model from saved samples
  POST /api/face/recognize       – recognize faces in base64 image
  GET  /api/face/sample-count/<id> – how many samples saved
  DELETE /api/face/reset/<id>    – delete samples for a student
"""

import os
import cv2
import base64
import numpy as np
from flask import Blueprint, request, jsonify, current_app
from database import get_db
from face_engine import (
    detect_faces, preprocess_face, save_face_sample,
    count_samples, delete_samples, train_model,
    load_recognizer, recognize_frame, draw_overlay,
    decode_base64_image
)

face_bp = Blueprint("face", __name__)


def get_label_maps():
    """Return {mhs_id → label} and {label → mhs_id} from DB."""
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("SELECT id FROM mahasiswa ORDER BY id")
    rows = cur.fetchall()
    cur.close()

    id_to_label = {row[0]: idx for idx, row in enumerate(rows)}
    label_to_id = {idx: row[0] for idx, row in enumerate(rows)}
    return id_to_label, label_to_id


def get_id_info_map():
    """Return {mhs_id → {nama, npm}} for overlay labels."""
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("SELECT id, nama, npm FROM mahasiswa")
    rows = cur.fetchall()
    cur.close()
    return {r[0]: {"nama": r[1], "npm": r[2]} for r in rows}


# ── Upload photo sample (file upload) ────────────────────────────────────────
@face_bp.post("/upload-sample")
def upload_sample():
    mhs_id = request.form.get("mahasiswa_id", type=int)
    if not mhs_id:
        return jsonify({"success": False, "message": "mahasiswa_id diperlukan"}), 400

    file = request.files.get("photo")
    if not file:
        return jsonify({"success": False, "message": "File foto diperlukan"}), 400

    buf = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        return jsonify({"success": False, "message": "Gambar tidak valid"}), 400

    gray, faces = detect_faces(img)
    if not faces:
        return jsonify({"success": False, "message": "Wajah tidak terdeteksi"}), 422

    face_crop = preprocess_face(gray, faces[0])
    idx = count_samples(mhs_id)
    path = save_face_sample(mhs_id, face_crop, idx)

    return jsonify({
        "success": True,
        "message": f"Sample #{idx+1} tersimpan",
        "sample_count": idx + 1,
        "path": path
    })


# ── Webcam frame sample (base64) ──────────────────────────────────────────────
@face_bp.post("/webcam-sample")
def webcam_sample():
    body   = request.get_json()
    mhs_id = body.get("mahasiswa_id")
    frame  = body.get("frame")  # base64 data-URI

    if not (mhs_id and frame):
        return jsonify({"success": False, "message": "mahasiswa_id dan frame diperlukan"}), 400

    img = decode_base64_image(frame)
    if img is None:
        return jsonify({"success": False, "message": "Frame tidak valid"}), 400

    gray, faces = detect_faces(img)
    if not faces:
        return jsonify({"success": False, "message": "Wajah tidak terdeteksi dalam frame"}), 422

    face_crop = preprocess_face(gray, faces[0])
    idx       = count_samples(mhs_id)
    max_samples = current_app.config["TRAIN_SAMPLE_COUNT"]

    if idx >= max_samples:
        return jsonify({
            "success": True,
            "message": "Sampel sudah cukup",
            "sample_count": idx,
            "done": True
        })

    save_face_sample(mhs_id, face_crop, idx)
    new_count = idx + 1
    done = new_count >= max_samples

    return jsonify({
        "success": True,
        "message": f"Sample {new_count}/{max_samples} tersimpan",
        "sample_count": new_count,
        "max_samples": max_samples,
        "done": done,
        "progress": round(new_count / max_samples * 100)
    })


# ── Train model ───────────────────────────────────────────────────────────────
@face_bp.post("/train")
def train():
    id_to_label, _ = get_label_maps()
    ok, msg = train_model(id_to_label)
    if ok:
        return jsonify({"success": True, "message": msg})
    return jsonify({"success": False, "message": msg}), 422


# ── Recognize frame ───────────────────────────────────────────────────────────
@face_bp.post("/recognize")
def recognize():
    """
    Body: { frame: "<base64 data-uri>", minggu: 1-14, mark_attendance: true/false }
    Returns detected faces + annotated image.
    """
    body   = request.get_json()
    frame  = body.get("frame")
    minggu = body.get("minggu", 1)
    mark   = body.get("mark_attendance", False)

    if not frame:
        return jsonify({"success": False, "message": "frame diperlukan"}), 400

    recognizer = load_recognizer()
    if recognizer is None:
        return jsonify({"success": False, "message": "Model belum dilatih. Silakan train dulu."}), 503

    img = decode_base64_image(frame)
    if img is None:
        return jsonify({"success": False, "message": "Frame tidak valid"}), 400

    _, label_to_id = get_label_maps()
    threshold      = current_app.config["CONFIDENCE_THRESHOLD"]
    id_info        = get_id_info_map()

    results = recognize_frame(img, recognizer, label_to_id, threshold)

    # Draw overlay with green grid lines
    annotated = draw_overlay(img, results, id_info)
    _, buf   = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])
    annotated_b64 = "data:image/jpeg;base64," + base64.b64encode(buf).decode()

    # Mark attendance if requested
    attendance_results = []
    if mark and results:
        from routes.absensi import absensi_bp
        db = get_db()
        cur = db.connection.cursor()
        for r in results:
            if r["recognized"] and r["mahasiswa_id"]:
                mhs_id = r["mahasiswa_id"]
                try:
                    cur.execute("""
                        UPDATE absensi
                        SET status='hadir', jam_masuk=CURTIME(),
                            confidence=%s, metode='face_recognition'
                        WHERE mahasiswa_id=%s AND minggu=%s AND status != 'hadir'
                    """, (r["confidence_pct"], mhs_id, minggu))
                    db.connection.commit()
                    if cur.rowcount > 0:
                        info = id_info.get(mhs_id, {})
                        attendance_results.append({
                            "mahasiswa_id": mhs_id,
                            "nama": info.get("nama", ""),
                            "npm": info.get("npm", ""),
                            "confidence_pct": r["confidence_pct"],
                            "status": "marked"
                        })
                    else:
                        attendance_results.append({
                            "mahasiswa_id": mhs_id,
                            "status": "already_marked"
                        })
                except Exception:
                    pass
        cur.close()

    # Add student names to results
    enriched = []
    for r in results:
        info = id_info.get(r["mahasiswa_id"], {}) if r["mahasiswa_id"] else {}
        enriched.append({**r, **info})

    return jsonify({
        "success": True,
        "faces": enriched,
        "annotated_frame": annotated_b64,
        "attendance": attendance_results
    })


# ── Sample count ──────────────────────────────────────────────────────────────
@face_bp.get("/sample-count/<int:mhs_id>")
def sample_count(mhs_id):
    n = count_samples(mhs_id)
    max_n = current_app.config["TRAIN_SAMPLE_COUNT"]
    return jsonify({
        "success": True,
        "mahasiswa_id": mhs_id,
        "sample_count": n,
        "max_samples": max_n,
        "ready": n >= max_n
    })


# ── Reset samples ─────────────────────────────────────────────────────────────
@face_bp.delete("/reset/<int:mhs_id>")
def reset_samples(mhs_id):
    delete_samples(mhs_id)
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("UPDATE mahasiswa SET face_trained=FALSE WHERE id=%s", (mhs_id,))
    db.connection.commit()
    cur.close()
    return jsonify({"success": True, "message": "Sampel wajah dihapus"})


# ── Mark model trained in DB ──────────────────────────────────────────────────
@face_bp.post("/mark-trained")
def mark_trained():
    body   = request.get_json()
    mhs_id = body.get("mahasiswa_id")
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("UPDATE mahasiswa SET face_trained=TRUE WHERE id=%s", (mhs_id,))
    db.connection.commit()
    cur.close()
    return jsonify({"success": True})