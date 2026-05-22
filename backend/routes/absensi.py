"""routes/absensi.py – absensi CRUD + rekap"""

from flask import Blueprint, request, jsonify
from database import get_db
from datetime import timedelta

absensi_bp = Blueprint("absensi", __name__)


def row_to_dict(cursor, row):
    """Convert database row to dictionary, handling timedelta objects"""
    cols = [d[0] for d in cursor.description]
    result = dict(zip(cols, row))
    
    # Convert any timedelta objects to string (HH:MM:SS format)
    for key, value in result.items():
        if isinstance(value, timedelta):
            # Convert timedelta to HH:MM:SS string
            total_seconds = int(value.total_seconds())
            hours = total_seconds // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            result[key] = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        # Handle time objects if needed
        elif hasattr(value, 'strftime') and callable(getattr(value, 'strftime')):
            try:
                result[key] = value.strftime('%H:%M:%S')
            except:
                pass  # Keep original if strftime fails
    
    return result


# ── GET absensi per mahasiswa (14 minggu) ─────────────────────────────────────
@absensi_bp.get("/<int:mhs_id>")
def get_by_mahasiswa(mhs_id):
    db = get_db()
    cur = db.connection.cursor()
    cur.execute("""
        SELECT a.*, m.nama, m.npm, m.kelas
        FROM absensi a
        JOIN mahasiswa m ON a.mahasiswa_id = m.id
        WHERE a.mahasiswa_id = %s
        ORDER BY a.minggu
    """, (mhs_id,))
    rows = cur.fetchall()
    data = [row_to_dict(cur, r) for r in rows]
    cur.close()
    return jsonify({"success": True, "data": data})


# ── GET rekap absensi all mahasiswa ───────────────────────────────────────────
@absensi_bp.get("/rekap/all")
def rekap_all():
    kelas = request.args.get("kelas")
    db = get_db()
    cur = db.connection.cursor()
    if kelas:
        cur.execute("SELECT * FROM rekap_absensi WHERE kelas=%s ORDER BY nama", (kelas,))
    else:
        cur.execute("SELECT * FROM rekap_absensi ORDER BY kelas, nama")
    rows = cur.fetchall()
    data = [row_to_dict(cur, r) for r in rows]
    cur.close()
    return jsonify({"success": True, "data": data})


# ── GET absensi minggu ini (semua mahasiswa, satu kelas) ──────────────────────
@absensi_bp.get("/minggu/<int:minggu>")
def get_by_minggu(minggu):
    kelas = request.args.get("kelas")
    db = get_db()
    cur = db.connection.cursor()
    if kelas:
        cur.execute("""
            SELECT a.*, m.nama, m.npm, m.kelas
            FROM absensi a
            JOIN mahasiswa m ON a.mahasiswa_id = m.id
            WHERE a.minggu = %s AND m.kelas = %s
            ORDER BY m.nama
        """, (minggu, kelas))
    else:
        cur.execute("""
            SELECT a.*, m.nama, m.npm, m.kelas
            FROM absensi a
            JOIN mahasiswa m ON a.mahasiswa_id = m.id
            WHERE a.minggu = %s
            ORDER BY m.kelas, m.nama
        """, (minggu,))
    rows = cur.fetchall()
    data = [row_to_dict(cur, r) for r in rows]
    cur.close()
    return jsonify({"success": True, "data": data})


# ── PATCH update status absensi ────────────────────────────────────────────────
@absensi_bp.patch("/<int:absensi_id>")
def update_status(absensi_id):
    body      = request.get_json()
    status    = body.get("status")
    keterangan = body.get("keterangan", "")

    valid = {"hadir", "izin", "sakit", "alfa"}
    if status not in valid:
        return jsonify({"success": False, "message": f"Status harus salah satu dari {valid}"}), 400

    db = get_db()
    cur = db.connection.cursor()
    try:
        cur.execute("""
            UPDATE absensi
            SET status=%s, keterangan=%s, metode='manual'
            WHERE id=%s
        """, (status, keterangan, absensi_id))
        db.connection.commit()
        
        # Fetch the updated record to return
        cur.execute("""
            SELECT a.*, m.nama, m.npm, m.kelas
            FROM absensi a
            JOIN mahasiswa m ON a.mahasiswa_id = m.id
            WHERE a.id = %s
        """, (absensi_id,))
        row = cur.fetchone()
        data = row_to_dict(cur, row) if row else {}
        
        return jsonify({"success": True, "message": "Status absensi diperbarui", "data": data})
    except Exception as e:
        db.connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()


# ── POST absensi via face recognition result ──────────────────────────────────
@absensi_bp.post("/hadir")
def mark_hadir():
    """Called by face route after successful recognition."""
    body        = request.get_json()
    mhs_id      = body.get("mahasiswa_id")
    minggu      = body.get("minggu")
    confidence  = body.get("confidence_pct", 0)

    if not (mhs_id and minggu):
        return jsonify({"success": False, "message": "mahasiswa_id dan minggu wajib"}), 400

    db = get_db()
    cur = db.connection.cursor()
    try:
        # First check if record exists
        cur.execute("""
            SELECT id FROM absensi 
            WHERE mahasiswa_id = %s AND minggu = %s
        """, (mhs_id, minggu))
        existing = cur.fetchone()
        
        if existing:
            # Update existing record
            cur.execute("""
                UPDATE absensi
                SET status='hadir',
                    jam_masuk=CURTIME(),
                    confidence=%s,
                    metode='face_recognition'
                WHERE mahasiswa_id=%s AND minggu=%s
            """, (confidence, mhs_id, minggu))
        else:
            # Insert new record (in case it doesn't exist)
            cur.execute("""
                INSERT INTO absensi (mahasiswa_id, minggu, status, jam_masuk, confidence, metode)
                VALUES (%s, %s, 'hadir', CURTIME(), %s, 'face_recognition')
            """, (mhs_id, minggu, confidence))
            
        db.connection.commit()

        # Fetch the updated/inserted record
        cur.execute("""
            SELECT a.*, m.nama, m.npm, m.kelas
            FROM absensi a 
            JOIN mahasiswa m ON a.mahasiswa_id = m.id
            WHERE a.mahasiswa_id=%s AND a.minggu=%s
        """, (mhs_id, minggu))
        row = cur.fetchone()
        data = row_to_dict(cur, row) if row else {}
        
        return jsonify({"success": True, "message": "Absensi berhasil dicatat", "data": data})
    except Exception as e:
        db.connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()


# ── POST create absensi record (if needed) ────────────────────────────────────
@absensi_bp.post("")
def create_absensi():
    """Create a new absensi record (for initialization)"""
    body = request.get_json()
    mhs_id = body.get("mahasiswa_id")
    minggu = body.get("minggu")
    
    if not (mhs_id and minggu):
        return jsonify({"success": False, "message": "mahasiswa_id dan minggu wajib"}), 400
    
    # Validate minggu is between 1-14
    if not (1 <= minggu <= 14):
        return jsonify({"success": False, "message": "Minggu harus antara 1-14"}), 400
    
    db = get_db()
    cur = db.connection.cursor()
    try:
        # Check if record already exists
        cur.execute("""
            SELECT id FROM absensi 
            WHERE mahasiswa_id = %s AND minggu = %s
        """, (mhs_id, minggu))
        
        if cur.fetchone():
            return jsonify({"success": False, "message": "Record already exists"}), 409
        
        # Create new record with default 'alfa' status
        cur.execute("""
            INSERT INTO absensi (mahasiswa_id, minggu, status, metode)
            VALUES (%s, %s, 'alfa', 'system')
        """, (mhs_id, minggu))
        
        db.connection.commit()
        
        # Fetch the created record
        cur.execute("""
            SELECT a.*, m.nama, m.npm, m.kelas
            FROM absensi a
            JOIN mahasiswa m ON a.mahasiswa_id = m.id
            WHERE a.mahasiswa_id = %s AND a.minggu = %s
        """, (mhs_id, minggu))
        
        row = cur.fetchone()
        data = row_to_dict(cur, row) if row else {}
        
        return jsonify({"success": True, "message": "Absensi record created", "data": data}), 201
    except Exception as e:
        db.connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()


# ── DELETE absensi record ─────────────────────────────────────────────────────
@absensi_bp.delete("/<int:absensi_id>")
def delete_absensi(absensi_id):
    """Delete an absensi record"""
    db = get_db()
    cur = db.connection.cursor()
    try:
        cur.execute("DELETE FROM absensi WHERE id = %s", (absensi_id,))
        db.connection.commit()
        
        if cur.rowcount == 0:
            return jsonify({"success": False, "message": "Record not found"}), 404
            
        return jsonify({"success": True, "message": "Absensi record deleted"})
    except Exception as e:
        db.connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()


# ── GET absensi summary statistics ────────────────────────────────────────────
@absensi_bp.get("/summary/<int:mhs_id>")
def get_summary(mhs_id):
    """Get summary statistics for a student"""
    db = get_db()
    cur = db.connection.cursor()
    try:
        cur.execute("""
            SELECT 
                COUNT(*) as total_minggu,
                SUM(CASE WHEN status = 'hadir' THEN 1 ELSE 0 END) as total_hadir,
                SUM(CASE WHEN status = 'izin' THEN 1 ELSE 0 END) as total_izin,
                SUM(CASE WHEN status = 'sakit' THEN 1 ELSE 0 END) as total_sakit,
                SUM(CASE WHEN status = 'alfa' THEN 1 ELSE 0 END) as total_alfa,
                ROUND(AVG(CASE 
                    WHEN status = 'hadir' AND jam_masuk IS NOT NULL 
                    THEN HOUR(jam_masuk) * 60 + MINUTE(jam_masuk) 
                    ELSE NULL 
                END)) as avg_jam_masuk_menit
            FROM absensi
            WHERE mahasiswa_id = %s
        """, (mhs_id,))
        
        row = cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            summary = dict(zip(cols, row))
            
            # Calculate percentage
            if summary['total_minggu'] > 0:
                summary['persentase_hadir'] = round(
                    (summary['total_hadir'] / summary['total_minggu']) * 100, 2
                )
            else:
                summary['persentase_hadir'] = 0
                
            # Convert average minutes to time string if exists
            if summary['avg_jam_masuk_menit']:
                hours = int(summary['avg_jam_masuk_menit']) // 60
                minutes = int(summary['avg_jam_masuk_menit']) % 60
                summary['avg_jam_masuk'] = f"{hours:02d}:{minutes:02d}"
            else:
                summary['avg_jam_masuk'] = None
                
            return jsonify({"success": True, "data": summary})
        else:
            return jsonify({"success": False, "message": "No data found"}), 404
            
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        cur.close()