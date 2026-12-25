# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER BACKUP
# VERSION: 1.0
# BACKUP DATE: 25-12-2026
# PART 1: CORE SYSTEM + DATABASE + PROJECT MANAGEMENT
# ============================================================

import os
import io
import re
import json
import uuid
import time
import shutil
import zipfile
import sqlite3
import asyncio
import logging
import tempfile
import subprocess
from datetime import datetime, date, timedelta
from pathlib import Path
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

# Optional voice engine
try:
    import edge_tts
    EDGE_TTS_AVAILABLE = True
except ImportError:
    edge_tts = None
    EDGE_TTS_AVAILABLE = False


# ============================================================
# 1. APPLICATION CONFIGURATION
# ============================================================

APP_NAME = "YouTube AI Studio PRO"
APP_VERSION = "1.0 MASTER"
APP_MODE = os.environ.get("APP_MODE", "production")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "studio_data"))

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

DB_PATH = DATABASE_DIR / "youtube_ai_studio.db"

MAX_UPLOAD_SIZE = 500 * 1024 * 1024

ALLOWED_VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".mkv", ".webm", ".avi"
}

ALLOWED_AUDIO_EXTENSIONS = {
    ".mp3", ".wav", ".m4a", ".aac"
}

ALLOWED_IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(APP_NAME)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "change-this-secret-before-production"
)


# ============================================================
# 2. APPLICATION CONSTANTS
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
    "English British Male": "en-GB-RyanNeural",
    "English British Female": "en-GB-SoniaNeural"
}

DURATION_OPTIONS = {
    "1 Minute": 6,
    "3 Minutes": 18,
    "5 Minutes": 30,
    "10 Minutes": 60
}

PROJECT_STATUSES = [
    "created",
    "script_ready",
    "audio_ready",
    "clips_uploaded",
    "merged",
    "completed"
]

DEFAULT_PROJECT_SETTINGS = {
    "language": "Hindi",
    "voice": "Hindi Male",
    "duration": "1 Minute",
    "aspect_ratio": "16:9",
    "video_quality": "1080p",
    "fps": 30,
    "subtitle_enabled": True,
    "music_enabled": True
}


# ============================================================
# 3. BASIC HELPER FUNCTIONS
# ============================================================

def current_time():
    return datetime.utcnow().isoformat()


def make_id():
    return str(uuid.uuid4())


def clean_text(value, limit=10000):
    if value is None:
        return ""

    value = str(value)
    value = value.replace("\x00", "")
    return value.strip()[:limit]


def safe_filename(value):
    value = clean_text(value, 150)
    value = re.sub(r"[^a-zA-Z0-9_-]+", "_", value)
    return value.strip("_") or "file"


def safe_json_load(value, default=None):
    if default is None:
        default = {}

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def json_dump(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":")
    )


def project_folder(project_id):
    return PROJECT_DIR / safe_filename(project_id)


def create_project_folders(project_id):
    root = project_folder(project_id)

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


def allowed_file(filename, extensions):
    if not filename:
        return False

    return Path(filename).suffix.lower() in extensions


def response_success(data=None, message="Success"):
    return jsonify({
        "success": True,
        "message": message,
        "data": data or {}
    })


def response_error(message, status=400):
    return jsonify({
        "success": False,
        "message": message
    }), status


# ============================================================
# 4. SQLITE DATABASE CONNECTION
# ============================================================

def get_db():
    connection = sqlite3.connect(
        str(DB_PATH),
        timeout=30
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")

    return connection


# ============================================================
# 5. DATABASE INITIALIZATION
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

        CREATE TABLE IF NOT EXISTS generated_assets (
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
        logger.info("Database initialized successfully.")

    except Exception:
        db.rollback()
        logger.exception("Database initialization failed.")
        raise

    finally:
        db.close()


# ============================================================
# 6. ACTIVITY LOGGING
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
                clean_text(project_id, 100),
                clean_text(action, 200),
                clean_text(details, 2000),
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()


# ============================================================
# 7. PROJECT MANAGEMENT
# ============================================================

def create_project(
    name,
    topic,
    language="Hindi",
    duration="1 Minute",
    voice="Hindi Male"
):
    project_id = make_id()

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

    settings = dict(DEFAULT_PROJECT_SETTINGS)
    settings["language"] = language
    settings["duration"] = duration
    settings["voice"] = voice

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO projects (
                id, name, topic, language,
                duration, voice, status,
                settings, created_at, updated_at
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
                json_dump(settings),
                current_time(),
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()

    create_project_folders(project_id)

    log_activity(
        "project_created",
        project_id,
        name
    )

    return get_project(project_id)


def get_project(project_id):
    db = get_db()

    try:
        project = db.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if not project:
            return None

        scenes = db.execute(
            """
            SELECT * FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,)
        ).fetchall()

        uploads = db.execute(
            """
            SELECT * FROM uploads
            WHERE project_id = ?
            ORDER BY id ASC
            """,
            (project_id,)
        ).fetchall()

        result = dict(project)

        result["settings"] = safe_json_load(
            result.get("settings"),
            {}
        )

        result["scenes"] = [
            dict(scene) for scene in scenes
        ]

        result["uploads"] = [
            dict(upload) for upload in uploads
        ]

        return result

    finally:
        db.close()


def list_projects(limit=100):
    db = get_db()

    try:
        rows = db.execute(
            """
            SELECT * FROM projects
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (int(limit),)
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        db.close()


def update_project_status(project_id, status):
    if status not in PROJECT_STATUSES:
        return False

    db = get_db()

    try:
        cursor = db.execute(
            """
            UPDATE projects
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                current_time(),
                project_id
            )
        )

        db.commit()
        return cursor.rowcount > 0

    finally:
        db.close()


def delete_project(project_id):
    db = get_db()

    try:
        cursor = db.execute(
            "DELETE FROM projects WHERE id = ?",
            (project_id,)
        )

        db.commit()

    finally:
        db.close()

    root = project_folder(project_id)

    if root.exists():
        shutil.rmtree(root, ignore_errors=True)

    log_activity(
        "project_deleted",
        project_id,
        "Project and its local files deleted"
    )

    return cursor.rowcount > 0


# ============================================================
# 8. PROJECT SETTINGS
# ============================================================

def update_project_settings(project_id, new_settings):
    project = get_project(project_id)

    if not project:
        return False

    settings = dict(project.get("settings", {}))

    if not isinstance(new_settings, dict):
        return False

    allowed_keys = set(DEFAULT_PROJECT_SETTINGS.keys())

    for key, value in new_settings.items():
        if key in allowed_keys:
            settings[key] = value

    db = get_db()

    try:
        db.execute(
            """
            UPDATE projects
            SET settings = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                json_dump(settings),
                current_time(),
                project_id
            )
        )

        db.commit()
        return True

    finally:
        db.close()


# ============================================================
# 9. SCENE DATABASE FUNCTIONS
# ============================================================

def save_scenes(project_id, scenes):
    if not get_project(project_id):
        return False

    db = get_db()

    try:
        db.execute(
            "DELETE FROM scenes WHERE project_id = ?",
            (project_id,)
        )

        for index, scene in enumerate(scenes, start=1):
            db.execute(
                """
                INSERT INTO scenes (
                    project_id,
                    scene_number,
                    title,
                    narration,
                    visual_prompt,
                    duration,
                    audio_file,
                    video_file,
                    status,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    index,
                    clean_text(scene.get("title", ""), 300),
                    clean_text(scene.get("narration", ""), 10000),
                    clean_text(scene.get("visual_prompt", ""), 5000),
                    int(scene.get("duration", 10)),
                    clean_text(scene.get("audio_file", ""), 500),
                    clean_text(scene.get("video_file", ""), 500),
                    clean_text(scene.get("status", "pending"), 50),
                    current_time()
                )
            )

        db.commit()
        return True

    except Exception:
        db.rollback()
        logger.exception("Scene saving failed.")
        return False

    finally:
        db.close()


def get_scenes(project_id):
    project = get_project(project_id)

    if not project:
        return []

    return project.get("scenes", [])


# ============================================================
# 10. PROJECT NOTES
# ============================================================

def add_project_note(project_id, note):
    if not get_project(project_id):
        return False

    note = clean_text(note, 5000)

    if not note:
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

        return [dict(row) for row in rows]

    finally:
        db.close()


# ============================================================
# 11. GENERATED ASSET MANAGEMENT
# ============================================================

def save_asset(
    project_id,
    asset_type,
    filename="",
    content=""
):
    if not get_project(project_id):
        return False

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO generated_assets (
                project_id,
                asset_type,
                filename,
                content,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                project_id,
                clean_text(asset_type, 100),
                clean_text(filename, 500),
                clean_text(content, 20000),
                current_time()
            )
        )

        db.commit()
        return True

    finally:
        db.close()


def get_assets(project_id):
    db = get_db()

    try:
        rows = db.execute(
            """
            SELECT * FROM generated_assets
            WHERE project_id = ?
            ORDER BY id DESC
            """,
            (project_id,)
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        db.close()


# ============================================================
# 12. INITIALIZE APPLICATION
# ============================================================

init_database()

logger.info("%s started.", APP_NAME)
logger.info("Version: %s", APP_VERSION)
logger.info("Database: %s", DB_PATH)

# END OF PART 1
# NEXT: SCRIPT GENERATOR + SCENE PLANNER + AI CREATOR TOOLS
