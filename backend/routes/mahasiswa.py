"""routes/mahasiswa.py – CRUD mahasiswa"""

from flask import Blueprint, request, jsonify
from database import get_db

mahasiswa_bp = Blueprint("mahasiswa", __name__)


def row_to_dict(cursor, row):
    cols = [d[0] for d in cursor.description]
    return dict(zip(cols, row))


# ── GET all mahasiswa ─────────────────────────────────────────────────────────
@mahasiswa_bp.get("/")
def get_all():
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("""
        SELECT m.*, r.total_hadir, r.total_izin, r.total_sakit, r.total_alfa,
               r.total_pertemuan, r.persentase_kehadiran
        FROM mahasiswa m
        LEFT JOIN rekap_absensi r ON m.id = r.id
        ORDER BY m.kelas, m.nama
    """)
    rows = cur.fetchall()
    data = [row_to_dict(cur, r) for r in rows]
    cur.close()
    return jsonify({"success": True, "data": data})


# ── GET single mahasiswa ──────────────────────────────────────────────────────
@mahasiswa_bp.get("/<int:mhs_id>")
def get_one(mhs_id):
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("""
        SELECT m.*, r.total_hadir, r.total_izin, r.total_sakit, r.total_alfa,
               r.persentase_kehadiran
        FROM mahasiswa m
        LEFT JOIN rekap_absensi r ON m.id = r.id
        WHERE m.id = %s
    """, (mhs_id,))
    row = cur.fetchone()
    cur.close()
    if not row:
        return jsonify({"success": False, "message": "Mahasiswa tidak ditemukan"}), 404
    return jsonify({"success": True, "data": row_to_dict(cur, row)})


# ── POST create mahasiswa ─────────────────────────────────────────────────────
@mahasiswa_bp.post("/")
def create():
    body = request.get_json()
    npm   = body.get("npm", "").strip()
    nama  = body.get("nama", "").strip()
    kelas = body.get("kelas", "").strip()

    if not (npm and nama and kelas):
        return jsonify({"success": False, "message": "npm, nama, kelas wajib diisi"}), 400

    db = get_db()
    cur = db.connection.cursor()
    try:
        cur.execute(
            "INSERT INTO mahasiswa (npm, nama, kelas) VALUES (%s, %s, %s)",
            (npm, nama, kelas)
        )
        new_id = cur.lastrowid

        # Init 14 weeks absensi
        cur.execute("""
            INSERT INTO absensi (mahasiswa_id, minggu, tanggal, status)
            SELECT %s, w.minggu,
                   DATE_ADD(CURDATE(), INTERVAL (w.minggu - 1) WEEK),
                   'alfa'
            FROM (
              SELECT 1 AS minggu UNION SELECT 2 UNION SELECT 3 UNION SELECT 4
              UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8
              UNION SELECT 9 UNION SELECT 10 UNION SELECT 11 UNION SELECT 12
              UNION SELECT 13 UNION SELECT 14
            ) w
        """, (new_id,))

        db.connection.commit()
        return jsonify({"success": True, "message": "Mahasiswa berhasil ditambahkan", "id": new_id}), 201
    except Exception as e:
        db.connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()


# ── PUT update mahasiswa ──────────────────────────────────────────────────────
@mahasiswa_bp.put("/<int:mhs_id>")
def update(mhs_id):
    body  = request.get_json()
    nama  = body.get("nama")
    kelas = body.get("kelas")

    if not (nama and kelas):
        return jsonify({"success": False, "message": "nama dan kelas wajib diisi"}), 400

    db = get_db()
    cur = db.connection.cursor()
    try:
        cur.execute(
            "UPDATE mahasiswa SET nama=%s, kelas=%s WHERE id=%s",
            (nama, kelas, mhs_id)
        )
        db.connection.commit()
        return jsonify({"success": True, "message": "Data diperbarui"})
    except Exception as e:
        db.connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()


# ── DELETE mahasiswa ──────────────────────────────────────────────────────────
@mahasiswa_bp.delete("/<int:mhs_id>")
def delete(mhs_id):
    from face_engine import delete_samples
    db = get_db()
    cur = db.connection.cursor()
    try:
        delete_samples(mhs_id)
        cur.execute("DELETE FROM mahasiswa WHERE id=%s", (mhs_id,))
        db.connection.commit()
        return jsonify({"success": True, "message": "Mahasiswa dihapus"})
    except Exception as e:
        db.connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()


# ── GET kelas list ────────────────────────────────────────────────────────────
@mahasiswa_bp.get("/kelas/list")
def get_kelas():
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("SELECT DISTINCT kelas FROM mahasiswa ORDER BY kelas")
    rows = cur.fetchall()
    cur.close()
    return jsonify({"success": True, "data": [r[0] for r in rows]})