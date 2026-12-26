import hashlib
import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

DB_PATH = "exam_system.db"


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_name TEXT NOT NULL,
            style TEXT NOT NULL,
            weights TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS study_guides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_name TEXT NOT NULL,
            level TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pomodoro_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mode TEXT NOT NULL,
            minutes INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS calendar_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            note_date TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    # ایجاد یک کاربر پیش‌فرض برای تست سریع (admin / 1234)
    cur.execute("SELECT id FROM users WHERE username = ?", ("admin",))
    if not cur.fetchone():
        cur.execute(
            "INSERT INTO users (username, full_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            ("admin", "دانشجوی مهمان", _hash_password("1234"), datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
    conn.commit()
    conn.close()


def create_user(username: str, full_name: str, password: str) -> bool:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO users (username, full_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (
                username.strip().lower(),
                full_name.strip() or username.strip(),
                _hash_password(password),
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def verify_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    row = cur.execute(
        "SELECT id, username, full_name FROM users WHERE username = ? AND password_hash = ?",
        (username.strip().lower(), _hash_password(password)),
    ).fetchone()
    conn.close()
    if row:
        return {"id": row["id"], "username": row["username"], "full_name": row["full_name"]}
    return None


def save_exam(course_name: str, style: str, weights: str, result: Dict[str, Any]) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO exams (course_name, style, weights, result_json, created_at) VALUES (?, ?, ?, ?, ?)",
        (
            course_name,
            style,
            weights,
            json.dumps(result, ensure_ascii=False),
            datetime.now().strftime("%Y-%m-%d %H:%M"),
        ),
    )
    exam_id = cur.lastrowid
    conn.commit()
    conn.close()
    return exam_id


def save_study_guide(course_name: str, level: str, result: Dict[str, Any]) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO study_guides (course_name, level, result_json, created_at) VALUES (?, ?, ?, ?)",
        (
            course_name,
            level,
            json.dumps(result, ensure_ascii=False),
            datetime.now().strftime("%Y-%m-%d %H:%M"),
        ),
    )
    guide_id = cur.lastrowid
    conn.commit()
    conn.close()
    return guide_id


def list_exams() -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM exams ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return [
        {
            "id": r["id"],
            "course_name": r["course_name"],
            "style": r["style"],
            "weights": r["weights"],
            "result": json.loads(r["result_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def list_study_guides() -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM study_guides ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return [
        {
            "id": r["id"],
            "course_name": r["course_name"],
            "level": r["level"],
            "result": json.loads(r["result_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def log_pomodoro(mode: str, minutes: int) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO pomodoro_logs (mode, minutes, created_at) VALUES (?, ?, ?)",
        (mode, minutes, datetime.now().strftime("%Y-%m-%d %H:%M")),
    )
    log_id = cur.lastrowid
    conn.commit()
    conn.close()
    return log_id


def add_calendar_note(note_date: str, title: str) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO calendar_notes (note_date, title, created_at) VALUES (?, ?, ?)",
        (note_date, title.strip(), datetime.now().strftime("%Y-%m-%d %H:%M")),
    )
    note_id = cur.lastrowid
    conn.commit()
    conn.close()
    return note_id


def list_calendar_notes() -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM calendar_notes ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_analytics_summary() -> Dict[str, Any]:
    exams = list_exams()
    guides = list_study_guides()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    pomo_rows = cur.execute("SELECT * FROM pomodoro_logs ORDER BY id DESC").fetchall()
    conn.close()

    total_questions = sum(len(e["result"].get("questions", [])) for e in exams)
    total_focus_minutes = sum(r["minutes"] for r in pomo_rows if r["mode"] == "focus")
    total_pomodoros = sum(1 for r in pomo_rows if r["mode"] == "focus")

    level_counts = {"مبتدی": 0, "متوسط": 0, "دانشگاهی": 0}
    for g in guides:
        lvl = g.get("level", "متوسط")
        level_counts[lvl] = level_counts.get(lvl, 0) + 1

    # ساخت داده‌های جدول و نمودار
    recent_records = []
    for e in exams[:15]:
        recent_records.append(
            {
                "type": "آزمون",
                "course_name": e["course_name"],
                "detail": f"{len(e['result'].get('questions', []))} سوال | {e['style']}",
                "created_at": e["created_at"],
            }
        )
    for g in guides[:15]:
        recent_records.append(
            {
                "type": "بسته آموزشی",
                "course_name": g["course_name"],
                "detail": f"سطح {g['level']} | ۶ قالب آموزشی",
                "created_at": g["created_at"],
            }
        )
    recent_records.sort(key=lambda x: x["created_at"], reverse=True)

    return {
        "total_exams": len(exams),
        "total_guides": len(guides),
        "total_questions": total_questions,
        "total_focus_minutes": total_focus_minutes,
        "total_pomodoros": total_pomodoros,
        "level_counts": level_counts,
        "recent_records": recent_records[:20],
    }
