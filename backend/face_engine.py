"""
face_engine.py
Core face detection & recognition logic using OpenCV LBPH.
"""

import os
import cv2
import numpy as np
from PIL import Image
from flask import current_app


# ─── Cascade Classifier ──────────────────────────────────────────────────────

def get_cascade():
    cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    return cv2.CascadeClassifier(cascade_path)


# ─── Helpers ─────────────────────────────────────────────────────────────────

def preprocess_face(img_gray, face_rect, size=(200, 200)):
    """Crop, resize, and equalise histogram for one face region."""
    x, y, w, h = face_rect
    face = img_gray[y:y+h, x:x+w]
    face = cv2.resize(face, size)
    face = cv2.equalizeHist(face)
    return face


def decode_base64_image(data_uri: str):
    """Convert base64 data-URI → numpy BGR array."""
    import base64
    if "," in data_uri:
        data_uri = data_uri.split(",", 1)[1]
    raw = base64.b64decode(data_uri)
    arr = np.frombuffer(raw, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    return img


# ─── Dataset I/O ─────────────────────────────────────────────────────────────

def save_face_sample(mahasiswa_id: int, face_img, sample_index: int):
    """Save a single greyscale face sample to disk."""
    face_dir = os.path.join(current_app.config["FACE_DATA_DIR"], str(mahasiswa_id))
    os.makedirs(face_dir, exist_ok=True)
    path = os.path.join(face_dir, f"sample_{sample_index:03d}.jpg")
    cv2.imwrite(path, face_img)
    return path


def count_samples(mahasiswa_id: int) -> int:
    face_dir = os.path.join(current_app.config["FACE_DATA_DIR"], str(mahasiswa_id))
    if not os.path.isdir(face_dir):
        return 0
    return len([f for f in os.listdir(face_dir) if f.endswith(".jpg")])


def delete_samples(mahasiswa_id: int):
    """Remove all samples for a student (reset training)."""
    import shutil
    face_dir = os.path.join(current_app.config["FACE_DATA_DIR"], str(mahasiswa_id))
    if os.path.isdir(face_dir):
        shutil.rmtree(face_dir)


# ─── Training ────────────────────────────────────────────────────────────────

def train_model(label_map: dict):
    """
    Train LBPH recogniser from all saved face samples.
    label_map: { mahasiswa_id (int) → label (int) }
    Returns True on success.
    """
    faces, labels = [], []
    face_data_dir = current_app.config["FACE_DATA_DIR"]

    for mhs_id, label in label_map.items():
        face_dir = os.path.join(face_data_dir, str(mhs_id))
        if not os.path.isdir(face_dir):
            continue
        for fname in sorted(os.listdir(face_dir)):
            if not fname.endswith(".jpg"):
                continue
            img_path = os.path.join(face_dir, fname)
            img = Image.open(img_path).convert("L")
            faces.append(np.array(img))
            labels.append(label)

    if not faces:
        return False, "No face samples found"

    recognizer = cv2.face.LBPHFaceRecognizer_create()
    recognizer.train(faces, np.array(labels))

    model_path = current_app.config["MODEL_PATH"]
    os.makedirs(os.path.dirname(model_path), exist_ok=True)
    recognizer.save(model_path)
    return True, f"Trained on {len(faces)} samples"


def load_recognizer():
    model_path = current_app.config["MODEL_PATH"]
    if not os.path.exists(model_path):
        return None
    rec = cv2.face.LBPHFaceRecognizer_create()
    rec.read(model_path)
    return rec


# ─── Detection helpers ───────────────────────────────────────────────────────

def detect_faces(img_bgr):
    """Return list of (x,y,w,h) rectangles."""
    cascade = get_cascade()
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    faces = cascade.detectMultiScale(
        gray,
        scaleFactor=1.2,
        minNeighbors=5,
        minSize=(60, 60),
        flags=cv2.CASCADE_SCALE_IMAGE,
    )
    return gray, list(faces) if len(faces) > 0 else []


def recognize_frame(img_bgr, recognizer, label_to_id: dict, threshold: float):
    """
    Detect + recognise all faces in one frame.
    Returns list of dicts: {rect, label, mahasiswa_id, confidence, confidence_pct}
    confidence_pct: 0-100 where 100 = perfect match
    """
    gray, faces = detect_faces(img_bgr)
    results = []

    for rect in faces:
        face = preprocess_face(gray, rect)
        label, distance = recognizer.predict(face)

        # LBPH distance: 0 = identical, ~100+ = no match
        confidence_pct = max(0.0, min(100.0, (1 - distance / 100) * 100))
        recognized = distance <= threshold

        results.append({
            "rect": [int(v) for v in rect],
            "label": int(label),
            "mahasiswa_id": label_to_id.get(int(label)),
            "distance": float(distance),
            "confidence_pct": round(confidence_pct, 1),
            "recognized": recognized,
        })

    return results


def draw_overlay(img_bgr, results, id_to_info: dict):
    """
    Draw green bounding boxes + confidence bars on the image.
    id_to_info: { mahasiswa_id → {nama, npm} }
    """
    overlay = img_bgr.copy()

    for r in results:
        x, y, w, h = r["rect"]
        conf = r["confidence_pct"]
        mhs_id = r["mahasiswa_id"]
        recognized = r["recognized"]

        # ── Box colour: green gradient based on confidence ──
        green_intensity = int(conf * 2.55)           # 0-255
        color = (0, green_intensity, 255 - green_intensity) if recognized else (0, 0, 255)

        # Bounding box
        cv2.rectangle(overlay, (x, y), (x+w, y+h), color, 2)

        # ── Confidence bar (below box) ──
        bar_y   = y + h + 5
        bar_h   = 8
        bar_w   = w
        bar_fill = int(bar_w * conf / 100)

        cv2.rectangle(overlay, (x, bar_y), (x + bar_w, bar_y + bar_h), (40, 40, 40), -1)
        cv2.rectangle(overlay, (x, bar_y), (x + bar_fill, bar_y + bar_h), color, -1)

        # ── Confidence % label ──
        label_text = f"{conf:.0f}%"
        if recognized and mhs_id and mhs_id in id_to_info:
            info = id_to_info[mhs_id]
            label_text = f"{info['nama']} ({conf:.0f}%)"

        # Background pill for text
        (tw, th), _ = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        cv2.rectangle(overlay, (x, y - th - 8), (x + tw + 6, y), (0, 0, 0), -1)
        cv2.putText(overlay, label_text, (x + 3, y - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1, cv2.LINE_AA)

        # ── Green grid lines (scanline effect for confidence) ──
        line_spacing = max(4, int((1 - conf / 100) * 16 + 4))
        for line_y in range(y, y + h, line_spacing):
            alpha_val = int(conf * 0.4)
            cv2.line(overlay, (x, line_y), (x + w, line_y),
                     (0, min(255, alpha_val + 80), 0), 1)

    return overlay