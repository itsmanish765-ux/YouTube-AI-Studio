# ============================================================
# YOUTUBE AI STUDIO MASTER BACKUP PRO
# VERSION: 1.0
# PART 1 OF 3
# CORE SYSTEM + DATABASE + PROJECT MANAGEMENT
# ============================================================

import os
import re
import io
import json
import uuid
import time
import shutil
import zipfile
import sqlite3
import logging
import tempfile
import subprocess
from pathlib import Path
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    request,
    jsonify,
    render_template_string,
    send_file,
    redirect,
    url_for
)

try:
    import edge_tts
    EDGE_TTS_AVAILABLE = True
except ImportError:
    edge_tts = None
    EDGE_TTS_AVAILABLE = False


# ============================================================
# 1. APPLICATION CONFIGURATION
# ============================================================

APP_NAME = "YouTube AI Studio MASTER BACKUP PRO"
APP_VERSION = "1.0"

BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = Path(
    os.environ.get("DATA_DIR", BASE_DIR / "studio_data")
)

DATABASE_DIR = DATA_DIR / "database"
PROJECT_DIR = DATA_DIR / "projects"
UPLOAD_DIR = DATA_DIR / "uploads"
AUDIO_DIR = DATA_DIR / "audio"
VIDEO_DIR = DATA_DIR / "videos"
EXPORT_DIR = DATA_DIR / "exports"
BACKUP_DIR = DATA_DIR / "backups"
THUMBNAIL_DIR = DATA_DIR / "thumbnails"

for folder in [
    DATA_DIR,
    DATABASE_DIR,
    PROJECT_DIR,
    UPLOAD_DIR,
    AUDIO_DIR,
    VIDEO_DIR,
    EXPORT_DIR,
    BACKUP_DIR,
    THUMBNAIL_DIR
]:
    folder.mkdir(parents=True, exist_ok=True)

DB_PATH = DATABASE_DIR / "studio.db"

MAX_UPLOAD_SIZE = 500 * 1024 * 1024

ALLOWED_VIDEO = {
    ".mp4", ".mov", ".mkv", ".avi", ".webm"
}

ALLOWED_AUDIO = {
    ".mp3", ".wav", ".m4a", ".aac"
}

ALLOWED_IMAGE = {
    ".jpg", ".jpeg", ".png", ".webp"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(APP_NAME)

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "replace-this-secret-before-production"
)


# ============================================================
# 2. DEFAULT SETTINGS
# ============================================================

LANGUAGES = {
    "Hindi": "hi",
    "English": "en",
    "Punjabi": "pa",
    "Bengali": "bn",
    "Tamil": "ta",
    "Telugu": "te",
    "Marathi": "mr"
}

VOICE_OPTIONS = {
    "Hindi Male": "hi-IN-MadhurNeural",
    "Hindi Female": "hi-IN-SwaraNeural",
    "English Male": "en-US-GuyNeural",
    "English Female": "en-US-JennyNeural",
    "British Male": "en-GB-RyanNeural",
    "British Female": "en-GB-SoniaNeural"
}

DURATION_OPTIONS = {
    "1 Minute": 60,
    "3 Minutes": 180,
    "5 Minutes": 300,
    "10 Minutes": 600
}

DEFAULT_SETTINGS = {
    "language": "Hindi",
    "voice": "Hindi Male",
    "duration": "1 Minute",
    "aspect_ratio": "16:9",
    "resolution": "1080p",
    "fps": 30,
    "subtitles": True,
    "background_music": True,
    "auto_save": True
}


# ============================================================
# 3. COMMON HELPER FUNCTIONS
# ============================================================

def current_time():
    return datetime.utcnow().isoformat()


def generate_id():
    return str(uuid.uuid4())


def clean_text(value, limit=10000):
    if value is None:
        return ""

    value = str(value)
    value = value.replace("\x00", "")
    return value.strip()[:limit]


def safe_filename(value):
    value = clean_text(value, 150)
    value = re.sub(
        r"[^a-zA-Z0-9_-]+",
        "_",
        value
    )
    return value.strip("_") or "file"


def load_json(value, default=None):
    if default is None:
        default = {}

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def save_json(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        indent=2
    )


def success_response(data=None, message="Success"):
    return jsonify({
        "success": True,
        "message": message,
        "data": data or {}
    })


def error_response(message, status=400):
    return jsonify({
        "success": False,
        "message": message
    }), status


def project_path(project_id):
    return PROJECT_DIR / safe_filename(project_id)


def create_project_directories(project_id):
    root = project_path(project_id)

    folders = [
        root,
        root / "scripts",
        root / "scenes",
        root / "audio",
        root / "videos",
        root / "images",
        root / "exports",
        root / "backups"
    ]

    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)

    return root


# ============================================================
# 4. DATABASE CONNECTION
# ============================================================

def get_db():
    db = sqlite3.connect(
        str(DB_PATH),
        timeout=30
    )

    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA journal_mode = WAL")

    return db


# ============================================================
# 5. DATABASE TABLES
# ============================================================

def init_database():
    db = get_db()

    try:
        db.executescript("""

        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            topic TEXT DEFAULT '',
            language TEXT DEFAULT 'Hindi',
            duration TEXT DEFAULT '1 Minute',
            voice TEXT DEFAULT 'Hindi Male',
            status TEXT DEFAULT 'created',
            settings TEXT DEFAULT '{}',
            created_at TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS scenes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT NOT NULL,
            scene_number INTEGER NOT NULL,
            title TEXT DEFAULT '',
            narration TEXT DEFAULT '',
            visual_prompt TEXT DEFAULT '',
            duration INTEGER DEFAULT 10,
            audio_file TEXT DEFAULT '',
            video_file TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            FOREIGN KEY(project_id)
                REFERENCES projects(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS uploads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            original_name TEXT DEFAULT '',
            file_type TEXT DEFAULT '',
            file_size INTEGER DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY(project_id)
                REFERENCES projects(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT NOT NULL,
            note TEXT NOT NULL,
            created_at TEXT,
            FOREIGN KEY(project_id)
                REFERENCES projects(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT NOT NULL,
            asset_type TEXT NOT NULL,
            filename TEXT DEFAULT '',
            content TEXT DEFAULT '',
            created_at TEXT,
            FOREIGN KEY(project_id)
                REFERENCES projects(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT DEFAULT '',
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_at TEXT
        );

        """)

        db.commit()
        logger.info("Database initialized.")

    except Exception:
        db.rollback()
        logger.exception("Database initialization error.")
        raise

    finally:
        db.close()


# ============================================================
# 6. ACTIVITY LOGS
# ============================================================

def log_activity(action, project_id="", details=""):
    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO activity_logs
            (project_id, action, details, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                clean_text(action, 200),
                clean_text(project_id, 100),
                clean_text(details, 2000),
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()


# ============================================================
# 7. PROJECT CREATION
# ============================================================

def create_project(
    name,
    topic,
    language="Hindi",
    duration="1 Minute",
    voice="Hindi Male"
):
    project_id = generate_id()

    name = clean_text(name, 150)
    topic = clean_text(topic, 2000)

    if not name:
        name = "New YouTube Project"

    if not topic:
        topic = name

    if language not in LANGUAGES:
        language = "Hindi"

    if duration not in DURATION_OPTIONS:
        duration = "1 Minute"

    if voice not in VOICE_OPTIONS:
        voice = "Hindi Male"

    settings = dict(DEFAULT_SETTINGS)

    settings.update({
        "language": language,
        "duration": duration,
        "voice": voice
    })

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO projects (
                id,
                name,
                topic,
                language,
                duration,
                voice,
                status,
                settings,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                name,
                topic,
                language,
                duration,
                voice,
                "created",
                save_json(settings),
                current_time(),
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()

    create_project_directories(project_id)

    log_activity(
        "project_created",
        project_id,
        name
    )

    return get_project(project_id)


# ============================================================
# 8. GET PROJECT DETAILS
# ============================================================

def get_project(project_id):
    db = get_db()

    try:
        project = db.execute(
            """
            SELECT * FROM projects
            WHERE id = ?
            """,
            (project_id,)
        ).fetchone()

        if project is None:
            return None

        scenes = db.execute(
            """
            SELECT * FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,)
        ).fetchall()

        result = dict(project)

        result["settings"] = load_json(
            result.get("settings")
        )

        result["scenes"] = [
            dict(scene) for scene in scenes
        ]

        return result

    finally:
        db.close()


# ============================================================
# 9. LIST ALL PROJECTS
# ============================================================

def list_projects():
    db = get_db()

    try:
        rows = db.execute(
            """
            SELECT * FROM projects
            ORDER BY created_at DESC
            """
        ).fetchall()

        return [
            dict(row) for row in rows
        ]

    finally:
        db.close()


# ============================================================
# 10. UPDATE PROJECT
# ============================================================

def update_project(project_id, updates):
    allowed_fields = {
        "name",
        "topic",
        "language",
        "duration",
        "voice",
        "status"
    }

    clean_updates = {}

    for key, value in updates.items():
        if key in allowed_fields:
            clean_updates[key] = clean_text(
                value,
                2000
            )

    if not clean_updates:
        return False

    clean_updates["updated_at"] = current_time()

    fields = ", ".join(
        f"{key} = ?" for key in clean_updates
    )

    values = list(clean_updates.values())
    values.append(project_id)

    db = get_db()

    try:
        cursor = db.execute(
            f"""
            UPDATE projects
            SET {fields}
            WHERE id = ?
            """,
            values
        )

        db.commit()
        return cursor.rowcount > 0

    finally:
        db.close()


# ============================================================
# 11. DELETE PROJECT
# ============================================================

def delete_project(project_id):
    db = get_db()

    try:
        cursor = db.execute(
            """
            DELETE FROM projects
            WHERE id = ?
            """,
            (project_id,)
        )

        db.commit()

        deleted = cursor.rowcount > 0

    finally:
        db.close()

    if deleted:
        folder = project_path(project_id)

        if folder.exists():
            shutil.rmtree(folder)

        log_activity(
            "project_deleted",
            project_id,
            "Project deleted"
        )

    return deleted


# ============================================================
# 12. PROJECT NOTES
# ============================================================

def add_project_note(project_id, note):
    note = clean_text(note, 5000)

    if not note:
        return False

    if not get_project(project_id):
        return False

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO notes
            (project_id, note, created_at)
            VALUES (?, ?, ?)
            """,
            (
                project_id,
                note,
                current_time()
            )
        )

        db.commit()
        return True

    finally:
        db.close()


def get_project_notes(project_id):
    db = get_db()

    try:
        rows = db.execute(
            """
            SELECT * FROM notes
            WHERE project_id = ?
            ORDER BY id DESC
            """,
            (project_id,)
        ).fetchall()

        return [
            dict(row) for row in rows
        ]

    finally:
        db.close()


# ============================================================
# 13. PROJECT STATUS
# ============================================================

def update_project_status(project_id, status):
    allowed = {
        "created",
        "script_ready",
        "audio_ready",
        "clips_uploaded",
        "merged",
        "completed",
        "error"
    }

    if status not in allowed:
        return False

    return update_project(
        project_id,
        {"status": status}
    )


# ============================================================
# 14. SYSTEM INFORMATION
# ============================================================

def get_system_info():
    return {
        "app_name": APP_NAME,
        "version": APP_VERSION,
        "python_version": __import__("sys").version,
        "database_exists": DB_PATH.exists(),
        "edge_tts_available": EDGE_TTS_AVAILABLE,
        "data_directory": str(DATA_DIR),
        "project_count": len(list_projects())
    }


# ============================================================
# END OF PART 1
# NEXT: PART 2 - SCRIPT, SCENES, VOICE, AUDIO, VIDEO
# ============================================================
