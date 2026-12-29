# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 1 OF 15
# BASE SETUP + DATABASE + SECURITY + COMMON HELPERS
# ============================================================
# IMPORTANT:
# Paste PART 1 first.
# PART 2 to PART 15 will be added BELOW this code.
# Do not create separate Python files for each part.
# ============================================================

import os
import re
import io
import json
import uuid
import time
import math
import sqlite3
import zipfile
import shutil
import logging
import secrets
import hashlib
import mimetypes
import subprocess
import threading

from pathlib import Path
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from functools import wraps

from flask import (
    Flask,
    request,
    jsonify,
    render_template_string,
    redirect,
    url_for,
    send_file,
    send_from_directory,
    session,
    abort
)

# ============================================================
# 1. APPLICATION CONFIGURATION
# ============================================================

APP_NAME = "Village AI Video Studio PRO"
APP_VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
VIDEO_DIR = BASE_DIR / "video"
IMAGE_DIR = BASE_DIR / "images"
OUTPUT_DIR = BASE_DIR / "output"
BACKUP_DIR = BASE_DIR / "backups"
TEMP_DIR = BASE_DIR / "temp"
UPLOAD_DIR = BASE_DIR / "uploads"

for folder in (
    DATA_DIR,
    AUDIO_DIR,
    VIDEO_DIR,
    IMAGE_DIR,
    OUTPUT_DIR,
    BACKUP_DIR,
    TEMP_DIR,
    UPLOAD_DIR
):
    folder.mkdir(parents=True, exist_ok=True)

DATABASE_PATH = DATA_DIR / "village_ai_studio.db"

SECRET_KEY = os.environ.get("SECRET_KEY")

if not SECRET_KEY:
    SECRET_KEY = secrets.token_hex(32)

MAX_CONTENT_LENGTH = 100 * 1024 * 1024

ALLOWED_LANGUAGES = ("Hindi", "English")

ALLOWED_DURATIONS = (1, 3, 5, 10)

ALLOWED_ASPECT_RATIOS = ("16:9", "9:16")

# ============================================================
# 2. FLASK APPLICATION
# ============================================================

app = Flask(__name__)

app.config.update(
    SECRET_KEY=SECRET_KEY,
    MAX_CONTENT_LENGTH=MAX_CONTENT_LENGTH,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(
        os.environ.get("COOKIE_SECURE", "1") == "1"
    ),
    JSON_SORT_KEYS=False,
    SEND_FILE_MAX_AGE_DEFAULT=0
)

app.config["APP_NAME"] = APP_NAME
app.config["APP_VERSION"] = APP_VERSION

# ============================================================
# 3. LOGGING
# ============================================================

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(APP_NAME)

# ============================================================
# 4. VOICE CONFIGURATION
# ============================================================

VOICE_OPTIONS = {
    "Hindi": {
        "Male": {
            "name": "Hindi Male",
            "voice_id": "hi-IN-MadhurNeural"
        },
        "Female": {
            "name": "Hindi Female",
            "voice_id": "hi-IN-SwaraNeural"
        }
    },
    "English": {
        "Male": {
            "name": "English Male",
            "voice_id": "en-US-GuyNeural"
        },
        "Female": {
            "name": "English Female",
            "voice_id": "en-US-JennyNeural"
        }
    }
}

DEFAULT_LANGUAGE = "Hindi"
DEFAULT_GENDER = "Male"

# ============================================================
# 5. PROVIDER CONFIGURATION
# ============================================================

PROVIDER_CONFIG = {
    "text_provider": os.environ.get(
        "TEXT_PROVIDER", "template"
    ),
    "image_provider": os.environ.get(
        "IMAGE_PROVIDER", "not_configured"
    ),
    "video_provider": os.environ.get(
        "VIDEO_PROVIDER", "not_configured"
    ),
    "music_provider": os.environ.get(
        "MUSIC_PROVIDER", "not_configured"
    )
}

# ============================================================
# 6. COMMON HELPERS
# ============================================================

def utc_now():
    """Return current UTC time in ISO format."""
    return datetime.now(timezone.utc).isoformat()


def make_id(length=24):
    """Create a unique identifier."""
    return uuid.uuid4().hex[:length]


def clean_text(value, max_length=5000):
    """Safely normalize user-provided text."""
    if value is None:
        return ""

    value = str(value)
    value = value.replace("\x00", "")
    value = value.strip()

    return value[:max_length]


def safe_filename(value, default="file"):
    """Create a safe filename."""
    value = clean_text(value, 150)
    value = re.sub(r"[^a-zA-Z0-9._-]+", "_", value)
    value = value.strip("._-")

    return value or default


def safe_json_loads(value, default=None):
    """Load JSON without crashing the application."""
    if default is None:
        default = {}

    try:
        if not value:
            return default

        return json.loads(value)

    except (ValueError, TypeError, json.JSONDecodeError):
        return default


def json_text(value):
    """Convert Python data to safe JSON text."""
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":")
        )
    except (TypeError, ValueError):
        return "{}"


def file_exists(path):
    try:
        return Path(path).is_file()
    except (TypeError, OSError):
        return False


def get_file_size(path):
    try:
        return Path(path).stat().st_size
    except (OSError, TypeError):
        return 0


def get_voice_id(language, gender):
    """Return one of the four supported voice IDs."""
    language = clean_text(language, 30).title()
    gender = clean_text(gender, 30).title()

    if language not in VOICE_OPTIONS:
        language = DEFAULT_LANGUAGE

    if gender not in VOICE_OPTIONS[language]:
        gender = DEFAULT_GENDER

    return VOICE_OPTIONS[language][gender]["voice_id"]


def make_project_folder(project_id):
    """Create folders for one project."""
    project_id = safe_filename(project_id)

    paths = {
        "root": DATA_DIR / "projects" / project_id,
        "audio": AUDIO_DIR / project_id,
        "video": VIDEO_DIR / project_id,
        "images": IMAGE_DIR / project_id,
        "output": OUTPUT_DIR / project_id
    }

    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)

    return paths


# ============================================================
# 7. DATABASE CONNECTION
# ============================================================

def get_db():
    """Open a SQLite connection."""
    connection = sqlite3.connect(
        str(DATABASE_PATH),
        timeout=30,
        check_same_thread=False
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")

    return connection


@contextmanager
def database_connection():
    """Database connection with automatic commit/rollback."""
    connection = get_db()

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ============================================================
# 8. DATABASE TABLES
# ============================================================

def init_database():
    """Create all core database tables safely."""

    with database_connection() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                channel_name TEXT DEFAULT '',
                title TEXT DEFAULT '',
                topic TEXT DEFAULT '',
                language TEXT DEFAULT 'Hindi',
                voice_gender TEXT DEFAULT 'Male',
                voice_id TEXT DEFAULT 'hi-IN-MadhurNeural',
                duration INTEGER DEFAULT 1,
                aspect_ratio TEXT DEFAULT '16:9',
                audience TEXT DEFAULT 'India',
                studio_mode TEXT DEFAULT 'general',
                status TEXT DEFAULT 'draft',
                script TEXT DEFAULT '',
                metadata_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS scenes (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                scene_number INTEGER NOT NULL,
                title TEXT DEFAULT '',
                narration TEXT DEFAULT '',
                image_prompt TEXT DEFAULT '',
                video_prompt TEXT DEFAULT '',
                image_path TEXT DEFAULT '',
                video_path TEXT DEFAULT '',
                audio_path TEXT DEFAULT '',
                duration_seconds REAL DEFAULT 6,
                status TEXT DEFAULT 'pending',
                metadata_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS approvals (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                platform TEXT DEFAULT '',
                action TEXT DEFAULT '',
                approved INTEGER DEFAULT 0,
                approved_at TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS agent_tasks (
                id TEXT PRIMARY KEY,
                project_id TEXT DEFAULT '',
                agent_name TEXT DEFAULT '',
                task_name TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                input_json TEXT DEFAULT '{}',
                output_json TEXT DEFAULT '{}',
                error_message TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS media_files (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                media_type TEXT DEFAULT '',
                file_name TEXT DEFAULT '',
                file_path TEXT DEFAULT '',
                file_size INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_scenes_project
            ON scenes(project_id, scene_number)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_projects_updated
            ON projects(updated_at)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_project
            ON agent_tasks(project_id)
        """)

    logger.info("Database initialized successfully.")


# ============================================================
# 9. DATABASE STARTUP
# ============================================================

try:
    init_database()
except Exception as exc:
    logger.exception("Database initialization failed: %s", exc)
    raise


# ============================================================
# 10. PROJECT DATABASE HELPERS
# ============================================================

def get_project(project_id):
    """Get one project by ID."""
    project_id = clean_text(project_id, 100)

    with database_connection() as db:
        row = db.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

    return dict(row) if row else None


def list_projects(limit=100):
    """Return recent projects."""
    limit = max(1, min(int(limit), 500))

    with database_connection() as db:
        rows = db.execute(
            """
            SELECT * FROM projects
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (limit,)
        ).fetchall()

    return [dict(row) for row in rows]


def update_project_timestamp(project_id):
    """Update a project's modified time."""
    with database_connection() as db:
        db.execute(
            """
            UPDATE projects
            SET updated_at = ?
            WHERE id = ?
            """,
            (utc_now(), clean_text(project_id, 100))
        )


# ============================================================
# 11. SECURITY HELPERS
# ============================================================

def get_csrf_token():
    """Create or retrieve a session CSRF token."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    return session["csrf_token"]


def csrf_protected(func):
    """Protect state-changing requests against CSRF."""

    @wraps(func)
    def wrapper(*args, **kwargs):

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):

            supplied_token = (
                request.headers.get("X-CSRF-Token")
                or request.form.get("csrf_token")
            )

            session_token = session.get("csrf_token")

            if (
                not supplied_token
                or not session_token
                or not secrets.compare_digest(
                    str(supplied_token),
                    str(session_token)
                )
            ):
                return jsonify({
                    "success": False,
                    "error": "Security token missing or invalid."
                }), 403

        return func(*args, **kwargs)

    return wrapper


def require_project(project_id):
    """Return a project or raise a 404 error."""
    project = get_project(project_id)

    if not project:
        abort(404, description="Project not found.")

    return project


# ============================================================
# 12. BASIC APP INFORMATION
# ============================================================

def app_information():
    return {
        "app_name": APP_NAME,
        "version": APP_VERSION,
        "database": DATABASE_PATH.name,
        "languages": list(ALLOWED_LANGUAGES),
        "durations": list(ALLOWED_DURATIONS),
        "aspect_ratios": list(ALLOWED_ASPECT_RATIOS),
        "voice_options": VOICE_OPTIONS,
        "providers": PROVIDER_CONFIG
    }


logger.info("%s Part 1 loaded.", APP_NAME)

# ============================================================
# END OF PART 1
# PART 2 STARTS BELOW THIS LINE
# ============================================================# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 2 OF 15
# PROJECT MANAGEMENT + SCENE DATABASE + BACKUP HELPERS
# ============================================================

# ============================================================
# 1. PROJECT VALIDATION
# ============================================================

def validate_project_data(data):
    if not isinstance(data, dict):
        raise ValueError("Project data must be an object.")

    channel_name = clean_text(
        data.get("channel_name", ""),
        150
    )

    topic = clean_text(
        data.get("topic", ""),
        1000
    )

    title = clean_text(
        data.get("title", topic),
        200
    )

    language = clean_text(
        data.get("language", DEFAULT_LANGUAGE),
        30
    ).title()

    gender = clean_text(
        data.get("voice_gender", DEFAULT_GENDER),
        30
    ).title()

    if language not in ALLOWED_LANGUAGES:
        raise ValueError("Language must be Hindi or English.")

    if gender not in ("Male", "Female"):
        raise ValueError("Voice gender must be Male or Female.")

    try:
        duration = int(data.get("duration", 1))
    except (ValueError, TypeError):
        duration = 1

    if duration not in ALLOWED_DURATIONS:
        raise ValueError("Duration must be 1, 3, 5, or 10 minutes.")

    aspect_ratio = clean_text(
        data.get("aspect_ratio", "16:9"),
        10
    )

    if aspect_ratio not in ALLOWED_ASPECT_RATIOS:
        raise ValueError("Aspect ratio must be 16:9 or 9:16.")

    audience = clean_text(
        data.get("audience", "India"),
        50
    )

    studio_mode = clean_text(
        data.get("studio_mode", "general"),
        50
    ).lower()

    allowed_modes = (
        "general",
        "village",
        "farming",
        "tractor",
        "culture",
        "festival",
        "childhood"
    )

    if studio_mode not in allowed_modes:
        studio_mode = "general"

    return {
        "channel_name": channel_name,
        "topic": topic,
        "title": title,
        "language": language,
        "voice_gender": gender,
        "voice_id": get_voice_id(language, gender),
        "duration": duration,
        "aspect_ratio": aspect_ratio,
        "audience": audience,
        "studio_mode": studio_mode
    }


# ============================================================
# 2. CREATE PROJECT
# ============================================================

def create_project(data):
    data = validate_project_data(data)

    project_id = make_id(32)
    now = utc_now()

    with database_connection() as db:
        db.execute(
            """
            INSERT INTO projects (
                id,
                channel_name,
                title,
                topic,
                language,
                voice_gender,
                voice_id,
                duration,
                aspect_ratio,
                audience,
                studio_mode,
                status,
                script,
                metadata_json,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                data["channel_name"],
                data["title"],
                data["topic"],
                data["language"],
                data["voice_gender"],
                data["voice_id"],
                data["duration"],
                data["aspect_ratio"],
                data["audience"],
                data["studio_mode"],
                "draft",
                "",
                "{}",
                now,
                now
            )
        )

    make_project_folder(project_id)

    logger.info("Project created: %s", project_id)

    return get_project(project_id)


# ============================================================
# 3. UPDATE PROJECT
# ============================================================

def update_project(project_id, updates):
    project_id = clean_text(project_id, 100)

    current = get_project(project_id)

    if not current:
        return None

    if not isinstance(updates, dict):
        raise ValueError("Updates must be an object.")

    merged = {
        "channel_name": current["channel_name"],
        "title": current["title"],
        "topic": current["topic"],
        "language": current["language"],
        "voice_gender": current["voice_gender"],
        "duration": current["duration"],
        "aspect_ratio": current["aspect_ratio"],
        "audience": current["audience"],
        "studio_mode": current["studio_mode"]
    }

    allowed_fields = set(merged.keys())

    for key, value in updates.items():
        if key in allowed_fields:
            merged[key] = value

    validated = validate_project_data(merged)

    with database_connection() as db:
        db.execute(
            """
            UPDATE projects
            SET channel_name = ?,
                title = ?,
                topic = ?,
                language = ?,
                voice_gender = ?,
                voice_id = ?,
                duration = ?,
                aspect_ratio = ?,
                audience = ?,
                studio_mode = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                validated["channel_name"],
                validated["title"],
                validated["topic"],
                validated["language"],
                validated["voice_gender"],
                validated["voice_id"],
                validated["duration"],
                validated["aspect_ratio"],
                validated["audience"],
                validated["studio_mode"],
                utc_now(),
                project_id
            )
        )

    return get_project(project_id)


# ============================================================
# 4. SAVE PROJECT SCRIPT
# ============================================================

def save_project_script(project_id, script):
    project_id = clean_text(project_id, 100)
    script = clean_text(script, 200000)

    with database_connection() as db:
        cursor = db.execute(
            """
            UPDATE projects
            SET script = ?, updated_at = ?
            WHERE id = ?
            """,
            (script, utc_now(), project_id)
        )

    return cursor.rowcount > 0


# ============================================================
# 5. DELETE PROJECT
# ============================================================

def delete_project(project_id):
    project_id = clean_text(project_id, 100)

    project = get_project(project_id)

    if not project:
        return False

    with database_connection() as db:
        db.execute(
            "DELETE FROM projects WHERE id = ?",
            (project_id,)
        )

    folders = [
        DATA_DIR / "projects" / project_id,
        AUDIO_DIR / project_id,
        VIDEO_DIR / project_id,
        IMAGE_DIR / project_id,
        OUTPUT_DIR / project_id
    ]

    for folder in folders:
        try:
            if folder.exists():
                shutil.rmtree(folder)
        except OSError as exc:
            logger.warning(
                "Could not remove folder %s: %s",
                folder,
                exc
            )

    logger.info("Project deleted: %s", project_id)

    return True


# ============================================================
# 6. SCENE VALIDATION
# ============================================================

def validate_scene_data(data):
    if not isinstance(data, dict):
        raise ValueError("Scene data must be an object.")

    title = clean_text(data.get("title", ""), 200)
    narration = clean_text(data.get("narration", ""), 20000)
    image_prompt = clean_text(data.get("image_prompt", ""), 5000)
    video_prompt = clean_text(data.get("video_prompt", ""), 5000)

    try:
        scene_number = int(data.get("scene_number", 1))
    except (ValueError, TypeError):
        scene_number = 1

    if scene_number < 1 or scene_number > 100:
        raise ValueError("Scene number must be between 1 and 100.")

    try:
        duration = float(data.get("duration_seconds", 6))
    except (ValueError, TypeError):
        duration = 6

    duration = max(1, min(duration, 600))

    return {
        "scene_number": scene_number,
        "title": title,
        "narration": narration,
        "image_prompt": image_prompt,
        "video_prompt": video_prompt,
        "duration_seconds": duration
    }


# ============================================================
# 7. CREATE SCENE
# ============================================================

def create_scene(project_id, data):
    project_id = clean_text(project_id, 100)

    if not get_project(project_id):
        raise ValueError("Project not found.")

    scene = validate_scene_data(data)

    scene_id = make_id(32)
    now = utc_now()

    with database_connection() as db:
        db.execute(
            """
            INSERT INTO scenes (
                id,
                project_id,
                scene_number,
                title,
                narration,
                image_prompt,
                video_prompt,
                image_path,
                video_path,
                audio_path,
                duration_seconds,
                status,
                metadata_json,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                scene_id,
                project_id,
                scene["scene_number"],
                scene["title"],
                scene["narration"],
                scene["image_prompt"],
                scene["video_prompt"],
                "",
                "",
                "",
                scene["duration_seconds"],
                "pending",
                "{}",
                now,
                now
            )
        )

    update_project_timestamp(project_id)

    return get_scene(scene_id)


# ============================================================
# 8. GET SCENE
# ============================================================

def get_scene(scene_id):
    scene_id = clean_text(scene_id, 100)

    with database_connection() as db:
        row = db.execute(
            "SELECT * FROM scenes WHERE id = ?",
            (scene_id,)
        ).fetchone()

    return dict(row) if row else None


# ============================================================
# 9. LIST PROJECT SCENES
# ============================================================

def list_scenes(project_id):
    project_id = clean_text(project_id, 100)

    with database_connection() as db:
        rows = db.execute(
            """
            SELECT * FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,)
        ).fetchall()

    return [dict(row) for row in rows]


# ============================================================
# 10. UPDATE SCENE
# ============================================================

def update_scene(scene_id, updates):
    scene_id = clean_text(scene_id, 100)

    current = get_scene(scene_id)

    if not current:
        return None

    if not isinstance(updates, dict):
        raise ValueError("Scene updates must be an object.")

    merged = {
        "scene_number": current["scene_number"],
        "title": current["title"],
        "narration": current["narration"],
        "image_prompt": current["image_prompt"],
        "video_prompt": current["video_prompt"],
        "duration_seconds": current["duration_seconds"]
    }

    for key in merged:
        if key in updates:
            merged[key] = updates[key]

    validated = validate_scene_data(merged)

    with database_connection() as db:
        db.execute(
            """
            UPDATE scenes
            SET scene_number = ?,
                title = ?,
                narration = ?,
                image_prompt = ?,
                video_prompt = ?,
                duration_seconds = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                validated["scene_number"],
                validated["title"],
                validated["narration"],
                validated["image_prompt"],
                validated["video_prompt"],
                validated["duration_seconds"],
                utc_now(),
                scene_id
            )
        )

    update_project_timestamp(current["project_id"])

    return get_scene(scene_id)


# ============================================================
# 11. UPDATE SCENE MEDIA PATH
# ============================================================

def update_scene_media(
    scene_id,
    media_type,
    file_path
):
    scene_id = clean_text(scene_id, 100)
    media_type = clean_text(media_type, 30).lower()
    file_path = clean_text(file_path, 1000)

    column_map = {
        "image": "image_path",
        "video": "video_path",
        "audio": "audio_path"
    }

    if media_type not in column_map:
        raise ValueError("Invalid media type.")

    column = column_map[media_type]

    scene = get_scene(scene_id)

    if not scene:
        return False

    query = (
        "UPDATE scenes SET "
        + column
        + " = ?, updated_at = ? WHERE id = ?"
    )

    with database_connection() as db:
        db.execute(
            query,
            (file_path, utc_now(), scene_id)
        )

    update_project_timestamp(scene["project_id"])

    return True


# ============================================================
# 12. DELETE SCENE
# ============================================================

def delete_scene(scene_id):
    scene = get_scene(scene_id)

    if not scene:
        return False

    with database_connection() as db:
        db.execute(
            "DELETE FROM scenes WHERE id = ?",
            (scene_id,)
        )

    update_project_timestamp(scene["project_id"])

    return True


# ============================================================
# 13. PROJECT SUMMARY
# ============================================================

def project_summary(project_id):
    project = get_project(project_id)

    if not project:
        return None

    scenes = list_scenes(project_id)

    return {
        "project": project,
        "scene_count": len(scenes),
        "scenes": scenes,
        "has_script": bool(project.get("script")),
        "created_at": project["created_at"],
        "updated_at": project["updated_at"]
    }


# ============================================================
# 14. PROJECT BACKUP DATA
# ============================================================

def build_project_backup(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = list_scenes(project_id)

    return {
        "app": APP_NAME,
        "app_version": APP_VERSION,
        "backup_created_at": utc_now(),
        "project": project,
        "scenes": scenes
    }


# ============================================================
# 15. EXPORT PROJECT JSON
# ============================================================

def export_project_json(project_id):
    backup = build_project_backup(project_id)

    filename = safe_filename(
        backup["project"]["title"],
        "project"
    )

    filename += "_" + project_id[:8] + ".json"

    output_path = (
        BACKUP_DIR / filename
    )

    output_path.write_text(
        json_text(backup),
        encoding="utf-8"
    )

    return output_path


# ============================================================
# 16. PROJECT RESTORE
# ============================================================

def restore_project_backup(backup_data):
    if not isinstance(backup_data, dict):
        raise ValueError("Invalid backup data.")

    project_data = backup_data.get("project")

    if not isinstance(project_data, dict):
        raise ValueError("Backup has no project information.")

    restored_project = create_project({
        "channel_name": project_data.get("channel_name", ""),
        "title": project_data.get("title", ""),
        "topic": project_data.get("topic", ""),
        "language": project_data.get("language", "Hindi"),
        "voice_gender": project_data.get("voice_gender", "Male"),
        "duration": project_data.get("duration", 1),
        "aspect_ratio": project_data.get("aspect_ratio", "16:9"),
        "audience": project_data.get("audience", "India"),
        "studio_mode": project_data.get("studio_mode", "general")
    })

    new_project_id = restored_project["id"]

    save_project_script(
        new_project_id,
        project_data.get("script", "")
    )

    for scene in backup_data.get("scenes", []):
        if not isinstance(scene, dict):
            continue

        create_scene(
            new_project_id,
            {
                "scene_number": scene.get("scene_number", 1),
                "title": scene.get("title", ""),
                "narration": scene.get("narration", ""),
                "image_prompt": scene.get("image_prompt", ""),
                "video_prompt": scene.get("video_prompt", ""),
                "duration_seconds": scene.get(
                    "duration_seconds", 6
                )
            }
        )

    return get_project(new_project_id)


# ============================================================
# END OF PART 2
# PART 3 STARTS BELOW THIS LINE
# ============================================================# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 3 OF 15
# MAIN PROJECT GENERATOR + PROJECT API
# ============================================================

# ============================================================
# 1. PROJECT GENERATOR HELPERS
# ============================================================

def estimate_scene_count(duration, studio_mode="general"):
    """Estimate a useful scene count for the requested duration."""

    try:
        duration = int(duration)
    except (ValueError, TypeError):
        duration = 1

    duration = max(1, min(duration, 10))

    if studio_mode == "village":
        return min(30, duration * 3)

    return min(30, duration * 3)


def estimate_scene_duration(duration, scene_count):
    """Calculate average scene duration in seconds."""

    total_seconds = max(60, int(duration) * 60)

    if scene_count <= 0:
        return 6

    return round(total_seconds / scene_count, 2)


def split_text_into_paragraphs(text, count):
    """Split a script into approximately equal scene sections."""

    text = clean_text(text, 200000)

    if not text:
        return []

    paragraphs = [
        item.strip()
        for item in re.split(r"\n+", text)
        if item.strip()
    ]

    if not paragraphs:
        return []

    if len(paragraphs) >= count:
        return paragraphs[:count]

    words = text.split()

    if not words:
        return []

    chunk_size = max(1, math.ceil(len(words) / count))

    result = []

    for index in range(0, len(words), chunk_size):
        result.append(
            " ".join(words[index:index + chunk_size])
        )

    return result[:count]


# ============================================================
# 2. DEFAULT SCRIPT BUILDER
# ============================================================

def build_basic_script(project):
    """
    Create a clearly labeled starter script.
    This is a template, not a claim of AI-generated research.
    """

    topic = clean_text(project.get("topic", "My Village"), 1000)
    channel = clean_text(
        project.get("channel_name", APP_NAME),
        150
    )

    language = project.get("language", "Hindi")
    mode = project.get("studio_mode", "general")

    if language == "English":
        opening = (
            f"Welcome to {channel}. Today we are exploring "
            f"{topic}. Let's begin this journey together."
        )

        middle = (
            f"In this story, we will discover more about {topic}. "
            "We will explore the people, places, experiences, "
            "and small details that make this subject meaningful."
        )

        ending = (
            "Thank you for watching. If you enjoyed this video, "
            "consider subscribing and sharing your thoughts."
        )

    else:
        opening = (
            f"नमस्कार दोस्तों! आपका स्वागत है {channel} में। "
            f"आज हम बात करेंगे: {topic}।"
        )

        middle = (
            f"इस कहानी में हम {topic} से जुड़ी बातें जानेंगे। "
            "यह सफर हमें लोगों, जगहों, अनुभवों और यादगार पलों "
            "से परिचित कराएगा।"
        )

        ending = (
            "वीडियो देखने के लिए आपका बहुत-बहुत धन्यवाद। "
            "अगर आपको यह वीडियो अच्छा लगा तो अपनी राय जरूर बताएं।"
        )

    if mode in ("village", "farming", "tractor", "culture",
                "festival", "childhood"):

        if language == "English":
            middle += (
                " We will also explore the village atmosphere, "
                "local traditions, everyday work, and community life."
            )
        else:
            middle += (
                " इसमें गाँव का वातावरण, स्थानीय परंपराएँ, "
                "रोजमर्रा का काम और गाँव के लोगों का जीवन भी शामिल होगा।"
            )

    return "\n\n".join([
        opening,
        middle,
        middle,
        ending
    ])


# ============================================================
# 3. SCENE TITLE BUILDER
# ============================================================

def build_scene_title(index, language, mode):
    if language == "English":
        if mode == "village":
            titles = [
                "Village Introduction",
                "Morning in the Village",
                "People and Daily Life",
                "Village Surroundings",
                "Traditions and Memories",
                "A Day in Village Life"
            ]
        elif mode == "farming":
            titles = [
                "Introduction to Farming",
                "Preparing the Fields",
                "Crops and Agriculture",
                "Farmers at Work",
                "Village Agriculture",
                "The Harvest Story"
            ]
        else:
            titles = [
                "Introduction",
                "Background",
                "Main Story",
                "Important Moments",
                "Key Details",
                "Conclusion"
            ]

    else:
        if mode == "village":
            titles = [
                "गाँव का परिचय",
                "गाँव की सुबह",
                "लोग और रोजमर्रा का जीवन",
                "गाँव का वातावरण",
                "परंपराएँ और यादें",
                "गाँव का एक दिन"
            ]
        elif mode == "farming":
            titles = [
                "खेती का परिचय",
                "खेत की तैयारी",
                "फसल और कृषि",
                "किसानों की मेहनत",
                "गाँव की खेती",
                "फसल की कहानी"
            ]
        else:
            titles = [
                "शुरुआत",
                "पृष्ठभूमि",
                "मुख्य कहानी",
                "खास पल",
                "जरूरी बातें",
                "समापन"
            ]

    return titles[(index - 1) % len(titles)]


# ============================================================
# 4. IMAGE PROMPT BUILDER
# ============================================================

def build_scene_image_prompt(project, scene_title, narration):
    topic = clean_text(project.get("topic", ""), 500)
    language = project.get("language", "Hindi")
    mode = project.get("studio_mode", "general")

    style = (
        "cinematic documentary photography, realistic lighting, "
        "natural colors, detailed environment, high quality, "
        "no watermark, no captions, no text"
    )

    if mode == "village":
        visual = (
            "Authentic Indian village environment, rural homes, "
            "natural surroundings, realistic village atmosphere"
        )
    elif mode == "farming":
        visual = (
            "Indian agricultural fields, crops, rural landscape, "
            "realistic farming environment"
        )
    elif mode == "tractor":
        visual = (
            "Indian rural farm environment, tractor and agricultural "
            "work, realistic documentary photography"
        )
    elif mode == "culture":
        visual = (
            "Indian village culture, traditional surroundings, "
            "community life, respectful documentary photography"
        )
    elif mode == "festival":
        visual = (
            "Indian village festival atmosphere, decorations, "
            "community gathering, colorful traditional setting"
        )
    else:
        visual = (
            "Realistic cinematic environment related to the topic"
        )

    return (
        f"{visual}. Topic: {topic}. "
        f"Scene: {scene_title}. "
        f"Scene context: {clean_text(narration, 700)}. "
        f"{style}"
    )


# ============================================================
# 5. GENERATE PROJECT SCENES
# ============================================================

def generate_project_scenes(project_id, script=None):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if script is None:
        script = project.get("script", "")

    script = clean_text(script, 200000)

    if not script:
        script = build_basic_script(project)
        save_project_script(project_id, script)

    mode = project.get("studio_mode", "general")
    language = project.get("language", "Hindi")

    scene_count = estimate_scene_count(
        project.get("duration", 1),
        mode
    )

    sections = split_text_into_paragraphs(
        script,
        scene_count
    )

    if not sections:
        sections = [script]

    # Avoid duplicating old scenes when regenerating.
    with database_connection() as db:
        db.execute(
            "DELETE FROM scenes WHERE project_id = ?",
            (project_id,)
        )

    scene_duration = estimate_scene_duration(
        project.get("duration", 1),
        len(sections)
    )

    created = []

    for index, narration in enumerate(sections, start=1):

        title = build_scene_title(
            index,
            language,
            mode
        )

        image_prompt = build_scene_image_prompt(
            project,
            title,
            narration
        )

        scene = create_scene(
            project_id,
            {
                "scene_number": index,
                "title": title,
                "narration": narration,
                "image_prompt": image_prompt,
                "video_prompt": (
                    "Create a natural cinematic scene based on: "
                    + image_prompt
                ),
                "duration_seconds": scene_duration
            }
        )

        created.append(scene)

    logger.info(
        "Generated %s starter scenes for project %s",
        len(created),
        project_id
    )

    return {
        "success": True,
        "project_id": project_id,
        "scene_count": len(created),
        "scenes": created,
        "script": script,
        "message": (
            "Starter scenes and prompts created. "
            "Actual AI media generation requires a configured provider."
        )
    }


# ============================================================
# 6. PROJECT CREATION API
# ============================================================

@app.route("/api/projects", methods=["POST"])
@csrf_protected
def api_create_project():
    try:
        data = request.get_json(silent=True) or {}

        project = create_project(data)

        return jsonify({
            "success": True,
            "project": project,
            "message": "Project created successfully."
        }), 201

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception as exc:
        logger.exception("Project creation failed")

        return jsonify({
            "success": False,
            "error": "Project could not be created."
        }), 500


# ============================================================
# 7. PROJECT LIST API
# ============================================================

@app.route("/api/projects", methods=["GET"])
def api_list_projects():
    try:
        projects = list_projects()

        return jsonify({
            "success": True,
            "count": len(projects),
            "projects": projects
        })

    except Exception:
        logger.exception("Project list failed")

        return jsonify({
            "success": False,
            "error": "Could not load projects."
        }), 500


# ============================================================
# 8. PROJECT DETAILS API
# ============================================================

@app.route("/api/projects/<project_id>", methods=["GET"])
def api_project_details(project_id):
    try:
        summary = project_summary(project_id)

        if not summary:
            return jsonify({
                "success": False,
                "error": "Project not found."
            }), 404

        return jsonify({
            "success": True,
            **summary
        })

    except Exception:
        logger.exception("Project details failed")

        return jsonify({
            "success": False,
            "error": "Could not load project details."
        }), 500


# ============================================================
# 9. PROJECT UPDATE API
# ============================================================

@app.route("/api/projects/<project_id>", methods=["PUT"])
@csrf_protected
def api_update_project(project_id):
    try:
        data = request.get_json(silent=True) or {}

        project = update_project(
            project_id,
            data
        )

        if not project:
            return jsonify({
                "success": False,
                "error": "Project not found."
            }), 404

        return jsonify({
            "success": True,
            "project": project,
            "message": "Project updated."
        })

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception:
        logger.exception("Project update failed")

        return jsonify({
            "success": False,
            "error": "Project update failed."
        }), 500


# ============================================================
# 10. PROJECT DELETE API
# ============================================================

@app.route("/api/projects/<project_id>", methods=["DELETE"])
@csrf_protected
def api_delete_project(project_id):
    try:
        deleted = delete_project(project_id)

        if not deleted:
            return jsonify({
                "success": False,
                "error": "Project not found."
            }), 404

        return jsonify({
            "success": True,
            "message": "Project deleted."
        })

    except Exception:
        logger.exception("Project deletion failed")

        return jsonify({
            "success": False,
            "error": "Project deletion failed."
        }), 500


# ============================================================
# 11. GENERATE PROJECT API
# ============================================================

@app.route("/api/projects/<project_id>/generate", methods=["POST"])
@csrf_protected
def api_generate_project(project_id):
    try:
        data = request.get_json(silent=True) or {}

        project = get_project(project_id)

        if not project:
            return jsonify({
                "success": False,
                "error": "Project not found."
            }), 404

        script = data.get("script")

        if script is not None:
            script = clean_text(script, 200000)
            save_project_script(project_id, script)

        result = generate_project_scenes(
            project_id,
            script
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception:
        logger.exception("Project generation failed")

        return jsonify({
            "success": False,
            "error": "Project generation failed."
        }), 500


# ============================================================
# 12. PROJECT SCRIPT API
# ============================================================

@app.route("/api/projects/<project_id>/script", methods=["GET"])
def api_get_project_script(project_id):
    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    return jsonify({
        "success": True,
        "project_id": project_id,
        "script": project.get("script", "")
    })


@app.route("/api/projects/<project_id>/script", methods=["POST"])
@csrf_protected
def api_save_project_script(project_id):
    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    data = request.get_json(silent=True) or {}

    script = clean_text(
        data.get("script", ""),
        200000
    )

    saved = save_project_script(
        project_id,
        script
    )

    return jsonify({
        "success": saved,
        "message": (
            "Script saved."
            if saved
            else "Script could not be saved."
        )
    })


# ============================================================
# 13. SCENE LIST API
# ============================================================

@app.route("/api/projects/<project_id>/scenes", methods=["GET"])
def api_list_project_scenes(project_id):
    if not get_project(project_id):
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    scenes = list_scenes(project_id)

    return jsonify({
        "success": True,
        "count": len(scenes),
        "scenes": scenes
    })


# ============================================================
# 14. CREATE SCENE API
# ============================================================

@app.route("/api/projects/<project_id>/scenes", methods=["POST"])
@csrf_protected
def api_create_scene(project_id):
    try:
        data = request.get_json(silent=True) or {}

        scene = create_scene(
            project_id,
            data
        )

        return jsonify({
            "success": True,
            "scene": scene
        }), 201

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception:
        logger.exception("Scene creation failed")

        return jsonify({
            "success": False,
            "error": "Scene creation failed."
        }), 500


# ============================================================
# 15. UPDATE SCENE API
# ============================================================

@app.route(
    "/api/scenes/<scene_id>",
    methods=["PUT"]
)
@csrf_protected
def api_update_scene(scene_id):
    try:
        data = request.get_json(silent=True) or {}

        scene = update_scene(
            scene_id,
            data
        )

        if not scene:
            return jsonify({
                "success": False,
                "error": "Scene not found."
            }), 404

        return jsonify({
            "success": True,
            "scene": scene
        })

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception:
        logger.exception("Scene update failed")

        return jsonify({
            "success": False,
            "error": "Scene update failed."
        }), 500


# ============================================================
# 16. DELETE SCENE API
# ============================================================

@app.route(
    "/api/scenes/<scene_id>",
    methods=["DELETE"]
)
@csrf_protected
def api_delete_scene(scene_id):
    try:
        deleted = delete_scene(scene_id)

        if not deleted:
            return jsonify({
                "success": False,
                "error": "Scene not found."
            }), 404

        return jsonify({
            "success": True,
            "message": "Scene deleted."
        })

    except Exception:
        logger.exception("Scene deletion failed")

        return jsonify({
            "success": False,
            "error": "Scene deletion failed."
        }), 500


# ============================================================
# END OF PART 3
# PART 4 STARTS BELOW THIS LINE
# ============================================================# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 4 OF 15
# VILLAGE STUDIO + STORY MODES + SCENE PLANNING
# ============================================================

# ============================================================
# 1. VILLAGE STUDIO MODES
# ============================================================

VILLAGE_STUDIO_MODES = {
    "village": {
        "name": "Village Life Stories",
        "description": "Indian village life and everyday stories",
        "topics_hi": [
            "गाँव की खूबसूरत सुबह",
            "गाँव का पुराना घर",
            "गाँव की गलियाँ और यादें",
            "गाँव के लोगों का जीवन",
            "गाँव में एक दिन",
            "गाँव की सादगी और अपनापन",
            "शहर से दूर गाँव की जिंदगी",
            "गाँव की शाम का सुंदर नजारा"
        ],
        "topics_en": [
            "A Beautiful Morning in an Indian Village",
            "Life in an Old Indian Village",
            "Memories of Village Streets",
            "A Day in Village Life",
            "The Simplicity of Rural Life",
            "An Evening in an Indian Village"
        ]
    },

    "farming": {
        "name": "Farming & Agriculture",
        "description": "Farming, crops, fields and farmers",
        "topics_hi": [
            "किसान की मेहनत और फसल",
            "खेतों में गेहूँ की खेती",
            "धान की खेती का सफर",
            "गाँव में खेती की तैयारी",
            "फसल की बुवाई से कटाई तक",
            "किसान की रोजमर्रा की जिंदगी",
            "खेतों में मेहनत का एक दिन",
            "भारतीय कृषि और गाँव"
        ],
        "topics_en": [
            "A Farmer's Daily Life",
            "Wheat Farming in India",
            "The Journey of Rice Farming",
            "Preparing Fields for Crops",
            "From Sowing to Harvest",
            "A Day in an Indian Farm"
        ]
    },

    "tractor": {
        "name": "Tractor & Village Work",
        "description": "Tractors and rural agricultural activities",
        "topics_hi": [
            "गाँव में ट्रैक्टर का महत्व",
            "खेतों में ट्रैक्टर से काम",
            "किसान और उसका ट्रैक्टर",
            "गाँव के रास्तों पर ट्रैक्टर",
            "खेती में आधुनिक मशीनें",
            "ट्रैक्टर से खेत की तैयारी",
            "गाँव में खेती के बदलते तरीके"
        ],
        "topics_en": [
            "The Importance of Tractors in Villages",
            "A Tractor Working in the Fields",
            "A Farmer and His Tractor",
            "Modern Farming Machines",
            "How Tractors Help Agriculture"
        ]
    },

    "culture": {
        "name": "Village Culture & Traditions",
        "description": "Traditional village culture and community",
        "topics_hi": [
            "भारतीय गाँव की परंपराएँ",
            "गाँव का आपसी भाईचारा",
            "पुराने समय का गाँव",
            "गाँव के रीति-रिवाज",
            "गाँव की चौपाल",
            "गाँव के बुजुर्गों की सीख",
            "गाँव की पारंपरिक जिंदगी"
        ],
        "topics_en": [
            "Traditional Indian Village Culture",
            "Community Life in Indian Villages",
            "The Old Village Lifestyle",
            "Village Traditions and Customs",
            "Stories from the Village Courtyard"
        ]
    },

    "festival": {
        "name": "Village Festivals & Celebrations",
        "description": "Village festivals, fairs and celebrations",
        "topics_hi": [
            "गाँव में दिवाली की रौनक",
            "गाँव की होली का उत्सव",
            "गाँव का पारंपरिक मेला",
            "त्योहारों में गाँव की खुशियाँ",
            "गाँव में शादी का माहौल",
            "गाँव के मेले की यादें",
            "फसल के बाद गाँव का उत्सव"
        ],
        "topics_en": [
            "Diwali Celebrations in an Indian Village",
            "Holi Festival in Village Life",
            "A Traditional Indian Village Fair",
            "Wedding Celebrations in a Village",
            "Festival Memories from Rural India"
        ]
    },

    "childhood": {
        "name": "Village Childhood Memories",
        "description": "Nostalgic childhood and family stories",
        "topics_hi": [
            "गाँव में बचपन की यादें",
            "नानी के घर की गर्मियों की छुट्टियाँ",
            "दोस्तों के साथ गाँव में खेलना",
            "स्कूल जाने वाले गाँव के बच्चे",
            "बचपन की प्यारी गलियाँ",
            "पुराने घर और बचपन की यादें",
            "गाँव के बचपन की मासूम खुशियाँ"
        ],
        "topics_en": [
            "Childhood Memories in an Indian Village",
            "Summer Holidays at Grandparents' Home",
            "Playing with Friends in the Village",
            "School Days in Rural India",
            "The Innocence of Village Childhood"
        ]
    }
}


# ============================================================
# 2. GET VILLAGE MODES
# ============================================================

def get_village_modes(language="Hindi"):
    language = clean_text(language, 30).title()

    result = []

    for mode_id, mode in VILLAGE_STUDIO_MODES.items():

        topics = (
            mode["topics_en"]
            if language == "English"
            else mode["topics_hi"]
        )

        result.append({
            "id": mode_id,
            "name": mode["name"],
            "description": mode["description"],
            "topics": topics
        })

    return result


# ============================================================
# 3. VILLAGE STORY OPENING
# ============================================================

def village_story_opening(topic, language, mode):
    topic = clean_text(topic, 1000)

    if language == "English":
        openings = {
            "village": (
                f"Far away from the busy city streets, "
                f"there is a beautiful world of village life. "
                f"Today, our story is about {topic}."
            ),
            "farming": (
                f"Every crop carries the hard work of a farmer. "
                f"Today, we explore {topic}."
            ),
            "tractor": (
                f"Tractors play an important role in modern rural "
                f"agriculture. Our story today is about {topic}."
            ),
            "culture": (
                f"Every village has traditions, memories and stories. "
                f"Today, we explore {topic}."
            ),
            "festival": (
                f"Festivals bring families and communities together. "
                f"Today, we celebrate the story of {topic}."
            ),
            "childhood": (
                f"Some childhood memories stay with us forever. "
                f"Today, we remember {topic}."
            )
        }

        return openings.get(mode, f"Today, our story is about {topic}.")

    openings = {
        "village": (
            f"शहर की भागदौड़ से दूर बसा होता है एक खूबसूरत गाँव। "
            f"आज की हमारी कहानी है {topic}।"
        ),
        "farming": (
            f"किसान की मेहनत से ही खेतों में फसल लहलहाती है। "
            f"आज हम जानेंगे {topic} के बारे में।"
        ),
        "tractor": (
            f"गाँव की खेती और मेहनत में ट्रैक्टर की अहम भूमिका होती है। "
            f"आज की कहानी है {topic}।"
        ),
        "culture": (
            f"हर गाँव की अपनी परंपराएँ और अपनी पहचान होती है। "
            f"आज हम बात करेंगे {topic} की।"
        ),
        "festival": (
            f"त्योहार गाँव के लोगों को खुशियों के साथ जोड़ते हैं। "
            f"आज की कहानी है {topic}।"
        ),
        "childhood": (
            f"बचपन की कुछ यादें जिंदगी भर दिल में रहती हैं। "
            f"आज हम याद करेंगे {topic}।"
        )
    }

    return openings.get(mode, f"आज की हमारी कहानी है {topic}।")


# ============================================================
# 4. VILLAGE STORY BODY
# ============================================================

def village_story_body(topic, language, mode):
    topic = clean_text(topic, 1000)

    if language == "English":

        bodies = {
            "village": (
                "The village wakes up with the sounds of everyday life. "
                "People begin their work, families prepare for the day, "
                "and the surroundings slowly become lively. "
                "Every corner has its own character and memories."
            ),
            "farming": (
                "Agriculture is closely connected with rural life. "
                "Farmers prepare their fields, look after their crops, "
                "and work through changing seasons. "
                "Every stage of farming requires patience and effort."
            ),
            "tractor": (
                "A tractor can support many agricultural activities. "
                "It is used for field preparation and other farm work. "
                "Modern machines have changed several parts of farming."
            ),
            "culture": (
                "Village culture is shaped by family traditions, "
                "community relationships and local customs. "
                "Stories and knowledge are passed from one generation "
                "to another."
            ),
            "festival": (
                "During festivals, homes and streets become lively. "
                "Families prepare together, people meet their neighbors, "
                "and local traditions bring the community together."
            ),
            "childhood": (
                "Childhood in a village can be full of simple memories. "
                "School days, family visits, friends and outdoor games "
                "often become stories remembered for many years."
            )
        }

        return bodies.get(mode, f"Our story explores {topic}.")

    bodies = {
        "village": (
            "गाँव में सुबह होते ही रोजमर्रा की जिंदगी शुरू हो जाती है। "
            "लोग अपने काम में लग जाते हैं और घरों में दिन की तैयारी "
            "होने लगती है। गाँव का हर कोना अपनी अलग पहचान और यादें "
            "समेटे रहता है।"
        ),
        "farming": (
            "खेती गाँव के जीवन का एक महत्वपूर्ण हिस्सा है। "
            "किसान खेत तैयार करते हैं, फसलों की देखभाल करते हैं "
            "और मौसम के अनुसार काम करते हैं। खेती के हर चरण में "
            "धैर्य और मेहनत की जरूरत होती है।"
        ),
        "tractor": (
            "ट्रैक्टर खेती के कई कामों में मदद करता है। "
            "इसका इस्तेमाल खेत तैयार करने और कृषि के दूसरे कामों "
            "में किया जाता है। आधुनिक मशीनों ने खेती के तरीकों "
            "में कई बदलाव किए हैं।"
        ),
        "culture": (
            "गाँव की संस्कृति परिवार, परंपराओं और आपसी रिश्तों "
            "से मिलकर बनती है। यहाँ की कहानियाँ और अनुभव "
            "एक पीढ़ी से दूसरी पीढ़ी तक पहुँचते रहते हैं।"
        ),
        "festival": (
            "त्योहारों के समय गाँव में खास रौनक दिखाई देती है। "
            "लोग घर सजाते हैं, परिवार मिलते हैं और परंपराओं "
            "के साथ खुशियाँ मनाते हैं।"
        ),
        "childhood": (
            "गाँव का बचपन कई छोटी-छोटी यादों से भरा हो सकता है। "
            "स्कूल के दिन, परिवार के साथ समय, दोस्तों के साथ खेल "
            "और छुट्टियों के अनुभव लंबे समय तक याद रहते हैं।"
        )
    }

    return bodies.get(mode, f"हमारी कहानी {topic} के बारे में है।")


# ============================================================
# 5. VILLAGE STORY ENDING
# ============================================================

def village_story_ending(language):
    if language == "English":
        return (
            "Village life reminds us of the value of community, "
            "hard work and simple moments. Thank you for watching. "
            "Share your own village memories in the comments."
        )

    return (
        "गाँव की जिंदगी हमें अपनापन, मेहनत और छोटी-छोटी खुशियों "
        "की अहमियत सिखाती है। वीडियो देखने के लिए धन्यवाद। "
        "आपकी गाँव की कोई प्यारी याद हो तो कमेंट में जरूर बताएं।"
    )


# ============================================================
# 6. BUILD COMPLETE VILLAGE SCRIPT
# ============================================================

def build_village_script(project):
    topic = clean_text(
        project.get("topic", "गाँव की जिंदगी"),
        1000
    )

    language = project.get("language", "Hindi")
    mode = project.get("studio_mode", "village")

    if mode not in VILLAGE_STUDIO_MODES:
        mode = "village"

    opening = village_story_opening(
        topic,
        language,
        mode
    )

    body = village_story_body(
        topic,
        language,
        mode
    )

    ending = village_story_ending(language)

    if language == "English":
        sections = [
            ("Introduction", opening),
            ("Village Story", body),
            ("More About the Topic", body),
            ("Conclusion", ending)
        ]
    else:
        sections = [
            ("शुरुआत", opening),
            ("मुख्य कहानी", body),
            ("कहानी का अगला भाग", body),
            ("समापन", ending)
        ]

    return "\n\n".join(
        content for _, content in sections
    )


# ============================================================
# 7. VILLAGE SCENE PLANNER
# ============================================================

def build_village_scene_plan(project, script=None):
    language = project.get("language", "Hindi")
    mode = project.get("studio_mode", "village")

    if mode not in VILLAGE_STUDIO_MODES:
        mode = "village"

    if not script:
        script = build_village_script(project)

    scene_count = estimate_scene_count(
        project.get("duration", 1),
        mode
    )

    sections = split_text_into_paragraphs(
        script,
        scene_count
    )

    if not sections:
        sections = [script]

    plan = []

    for index, narration in enumerate(sections, start=1):

        title = build_scene_title(
            index,
            language,
            mode
        )

        prompt = build_scene_image_prompt(
            {
                **project,
                "studio_mode": mode
            },
            title,
            narration
        )

        plan.append({
            "scene_number": index,
            "title": title,
            "narration": narration,
            "image_prompt": prompt,
            "video_prompt": (
                "Create a realistic cinematic village scene: "
                + prompt
            ),
            "duration_seconds": estimate_scene_duration(
                project.get("duration", 1),
                len(sections)
            ),
            "aspect_ratio": project.get(
                "aspect_ratio",
                "16:9"
            )
        })

    return plan


# ============================================================
# 8. GENERATE VILLAGE PROJECT
# ============================================================

def generate_village_project(project_id, script=None):
    project = get_project(project_id)

    if not project:
        raise ValueError("Village project not found.")

    mode = project.get("studio_mode", "village")

    if mode not in VILLAGE_STUDIO_MODES:
        raise ValueError("Invalid Village Studio mode.")

    if script:
        script = clean_text(script, 200000)
    else:
        script = build_village_script(project)

    save_project_script(project_id, script)

    plan = build_village_scene_plan(
        project,
        script
    )

    with database_connection() as db:
        db.execute(
            "DELETE FROM scenes WHERE project_id = ?",
            (project_id,)
        )

    created_scenes = []

    for item in plan:
        scene = create_scene(
            project_id,
            item
        )

        created_scenes.append(scene)

    return {
        "success": True,
        "project_id": project_id,
        "studio_mode": mode,
        "studio_name": VILLAGE_STUDIO_MODES[mode]["name"],
        "script": script,
        "scene_count": len(created_scenes),
        "scenes": created_scenes,
        "message": (
            "Village story and scene plan created. "
            "Image and video prompts are ready. "
            "Actual AI media generation needs a configured provider."
        )
    }


# ============================================================
# 9. VILLAGE STUDIO MODES API
# ============================================================

@app.route("/api/village/modes", methods=["GET"])
def api_village_modes():
    language = request.args.get(
        "language",
        "Hindi"
    )

    return jsonify({
        "success": True,
        "modes": get_village_modes(language)
    })


# ============================================================
# 10. VILLAGE TOPIC SUGGESTIONS API
# ============================================================

@app.route("/api/village/topics", methods=["GET"])
def api_village_topics():
    mode = clean_text(
        request.args.get("mode", "village"),
        50
    ).lower()

    language = clean_text(
        request.args.get("language", "Hindi"),
        30
    ).title()

    if mode not in VILLAGE_STUDIO_MODES:
        return jsonify({
            "success": False,
            "error": "Unknown Village Studio mode."
        }), 400

    if language not in ALLOWED_LANGUAGES:
        language = "Hindi"

    key = (
        "topics_en"
        if language == "English"
        else "topics_hi"
    )

    return jsonify({
        "success": True,
        "mode": mode,
        "topics": VILLAGE_STUDIO_MODES[mode][key]
    })


# ============================================================
# 11. CREATE VILLAGE PROJECT API
# ============================================================

@app.route(
    "/api/village/projects",
    methods=["POST"]
)
@csrf_protected
def api_create_village_project():
    try:
        data = request.get_json(silent=True) or {}

        data["studio_mode"] = clean_text(
            data.get("studio_mode", "village"),
            50
        ).lower()

        if data["studio_mode"] not in VILLAGE_STUDIO_MODES:
            return jsonify({
                "success": False,
                "error": "Select a valid Village Studio mode."
            }), 400

        project = create_project(data)

        return jsonify({
            "success": True,
            "project": project,
            "message": "Village Studio project created."
        }), 201

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception:
        logger.exception("Village project creation failed")

        return jsonify({
            "success": False,
            "error": "Could not create Village Studio project."
        }), 500


# ============================================================
# 12. GENERATE VILLAGE STORY API
# ============================================================

@app.route(
    "/api/village/projects/<project_id>/generate",
    methods=["POST"]
)
@csrf_protected
def api_generate_village_project(project_id):
    try:
        data = request.get_json(silent=True) or {}

        project = get_project(project_id)

        if not project:
            return jsonify({
                "success": False,
                "error": "Village project not found."
            }), 404

        if project.get("studio_mode") not in VILLAGE_STUDIO_MODES:
            return jsonify({
                "success": False,
                "error": "This project is not a Village Studio project."
            }), 400

        script = data.get("script")

        result = generate_village_project(
            project_id,
            script
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception:
        logger.exception("Village story generation failed")

        return jsonify({
            "success": False,
            "error": "Village story generation failed."
        }), 500


# ============================================================
# 13. VILLAGE STORY PREVIEW API
# ============================================================

@app.route(
    "/api/village/preview",
    methods=["POST"]
)
@csrf_protected
def api_village_preview():
    try:
        data = request.get_json(silent=True) or {}

        topic = clean_text(
            data.get("topic", ""),
            1000
        )

        if not topic:
            return jsonify({
                "success": False,
                "error": "Please enter a village story topic."
            }), 400

        language = clean_text(
            data.get("language", "Hindi"),
            30
        ).title()

        mode = clean_text(
            data.get("studio_mode", "village"),
            50
        ).lower()

        if language not in ALLOWED_LANGUAGES:
            language = "Hindi"

        if mode not in VILLAGE_STUDIO_MODES:
            mode = "village"

        temporary_project = {
            "topic": topic,
            "language": language,
            "studio_mode": mode,
            "duration": data.get("duration", 1),
            "aspect_ratio": data.get("aspect_ratio", "16:9")
        }

        script = build_village_script(
            temporary_project
        )

        return jsonify({
            "success": True,
            "topic": topic,
            "studio_mode": mode,
            "script_preview": script
        })

    except Exception:
        logger.exception("Village preview failed")

        return jsonify({
            "success": False,
            "error": "Could not create story preview."
        }), 500


# ============================================================
# 14. VILLAGE STUDIO STATUS
# ============================================================

def village_studio_status():
    return {
        "available": True,
        "modes": list(VILLAGE_STUDIO_MODES.keys()),
        "languages": list(ALLOWED_LANGUAGES),
        "aspect_ratios": list(ALLOWED_ASPECT_RATIOS),
        "maximum_scene_count": 30,
        "image_provider": PROVIDER_CONFIG["image_provider"],
        "video_provider": PROVIDER_CONFIG["video_provider"]
    }


# ============================================================
# END OF PART 4
# PART 5 STARTS BELOW THIS LINE
# ============================================================# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 5 OF 15
# ADVANCED SCRIPT STUDIO + LONG STORY BUILDER
# ============================================================

# ============================================================
# 1. SCRIPT CONFIGURATION
# ============================================================

SCRIPT_STYLES = {
    "documentary": "Documentary",
    "emotional": "Emotional Story",
    "informative": "Informative",
    "cinematic": "Cinematic",
    "storytelling": "Storytelling",
    "educational": "Educational"
}

SCRIPT_STRUCTURES = {
    "short": {
        "opening": 1,
        "main": 2,
        "ending": 1
    },
    "standard": {
        "opening": 2,
        "main": 4,
        "ending": 1
    },
    "detailed": {
        "opening": 3,
        "main": 8,
        "ending": 2
    }
}


# ============================================================
# 2. SCRIPT LENGTH ESTIMATOR
# ============================================================

def estimate_script_words(duration, language="Hindi"):
    try:
        duration = int(duration)
    except (ValueError, TypeError):
        duration = 1

    duration = max(1, min(duration, 10))

    # Planning estimates only; actual speech speed varies.
    words_per_minute = 110 if language == "Hindi" else 135

    return duration * words_per_minute


# ============================================================
# 3. SCRIPT TEXT NORMALIZER
# ============================================================

def normalize_script_text(text):
    text = clean_text(text, 200000)

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


# ============================================================
# 4. SCRIPT OPENING BUILDER
# ============================================================

def build_script_opening(topic, language, style, channel_name):
    topic = clean_text(topic, 1000)
    channel_name = clean_text(channel_name, 150)

    if language == "English":
        openings = {
            "documentary": (
                f"Welcome to {channel_name}. "
                f"In this documentary, we explore {topic}. "
                "We will look at the background, important details "
                "and real-life context behind this subject."
            ),
            "emotional": (
                f"Some stories stay with us for a long time. "
                f"Today, we bring you a story about {topic}. "
                "Let's explore the moments and memories behind it."
            ),
            "informative": (
                f"Today we are exploring {topic}. "
                "This video explains the key ideas, important facts "
                "and useful background in a simple way."
            ),
            "cinematic": (
                f"Every journey begins with a moment. "
                f"Today, that journey takes us into the world of {topic}. "
                "Let's begin."
            ),
            "storytelling": (
                f"Once upon a time, a story began around {topic}. "
                "Let's discover how the story unfolds."
            ),
            "educational": (
                f"Welcome. In this lesson, we will understand {topic}. "
                "We will move step by step through the main ideas."
            )
        }
    else:
        openings = {
            "documentary": (
                f"नमस्कार दोस्तों! {channel_name} में आपका स्वागत है। "
                f"आज की इस डॉक्यूमेंट्री में हम {topic} को समझेंगे। "
                "इस विषय की पृष्ठभूमि, महत्वपूर्ण बातें और वास्तविक "
                "जानकारी को आसान भाषा में जानेंगे।"
            ),
            "emotional": (
                "कुछ कहानियाँ ऐसी होती हैं जो लंबे समय तक याद रहती हैं। "
                f"आज हम आपके लिए लेकर आए हैं {topic} से जुड़ी एक कहानी। "
                "आइए इसके अनुभवों और यादों को समझते हैं।"
            ),
            "informative": (
                f"आज हम जानेंगे {topic} के बारे में। "
                "इस वीडियो में आपको इस विषय की मुख्य बातें, "
                "जरूरी जानकारी और आसान उदाहरण मिलेंगे।"
            ),
            "cinematic": (
                "हर खूबसूरत सफर की शुरुआत एक छोटे से पल से होती है। "
                f"आज हमारा सफर है {topic} की दुनिया में। "
                "तो चलिए शुरू करते हैं।"
            ),
            "storytelling": (
                f"एक कहानी शुरू होती है {topic} से। "
                "आइए इस कहानी के हर खास पल को महसूस करते हैं।"
            ),
            "educational": (
                "नमस्कार! आज हम एक नए विषय को आसान तरीके से समझेंगे। "
                f"हमारा विषय है {topic}। "
                "चलिए इसे एक-एक करके सीखते हैं।"
            )
        }

    return openings.get(
        style,
        openings["storytelling"]
    )


# ============================================================
# 5. SCRIPT MAIN BODY BUILDER
# ============================================================

def build_script_main_body(topic, language, style, mode):
    topic = clean_text(topic, 1000)

    if language == "English":
        if mode in VILLAGE_STUDIO_MODES:
            body = (
                f"Our story focuses on {topic}. "
                "Village life is shaped by people, work, traditions "
                "and the surrounding environment. "
                "Each day brings its own experiences and responsibilities. "
                "Families, farmers and local communities all contribute "
                "to the character of rural life."
            )
        else:
            body = (
                f"Let's take a closer look at {topic}. "
                "Understanding the background helps us see why "
                "this subject matters. We can examine its main features, "
                "different perspectives and practical examples."
            )

        if style == "documentary":
            body += (
                " A documentary approach helps us organize the subject "
                "clearly and distinguish general information from "
                "details that need further verification."
            )

        elif style == "emotional":
            body += (
                " The personal experiences connected with this subject "
                "can help us understand its human side."
            )

        elif style == "educational":
            body += (
                " We can understand the subject better by breaking it "
                "into smaller steps and reviewing each important idea."
            )

    else:
        if mode in VILLAGE_STUDIO_MODES:
            body = (
                f"हमारी कहानी का विषय है {topic}। "
                "गाँव की जिंदगी लोगों, मेहनत, परंपराओं और "
                "आसपास के वातावरण से मिलकर बनती है। "
                "हर दिन अपने साथ नए अनुभव और जिम्मेदारियाँ लेकर आता है। "
                "परिवार, किसान और गाँव के लोग मिलकर ग्रामीण जीवन "
                "की पहचान बनाते हैं।"
            )
        else:
            body = (
                f"आइए {topic} को थोड़ा विस्तार से समझते हैं। "
                "किसी भी विषय की पृष्ठभूमि जानने से हमें उसकी "
                "महत्ता समझने में मदद मिलती है। "
                "हम इसकी मुख्य विशेषताओं, अलग-अलग पहलुओं "
                "और उपयोगी उदाहरणों को देखेंगे।"
            )

        if style == "documentary":
            body += (
                " डॉक्यूमेंट्री के तरीके में जानकारी को साफ-साफ "
                "रखना जरूरी है। सामान्य जानकारी और सत्यापन की "
                "जरूरत वाली बातों में अंतर समझना चाहिए।"
            )

        elif style == "emotional":
            body += (
                " इस विषय से जुड़े लोगों के अनुभव हमें इसकी "
                "भावनात्मक और मानवीय पहलू को समझने में मदद करते हैं।"
            )

        elif style == "educational":
            body += (
                " इस विषय को छोटे-छोटे हिस्सों में बाँटकर "
                "समझना आसान हो जाता है। हर जरूरी बात को "
                "उदाहरण के साथ समझना उपयोगी होता है।"
            )

    return body


# ============================================================
# 6. SCRIPT ENDING BUILDER
# ============================================================

def build_script_ending(language, channel_name):
    channel_name = clean_text(channel_name, 150)

    if language == "English":
        return (
            f"Thank you for watching {channel_name}. "
            "We hope this video helped you understand the topic. "
            "Share your thoughts and experiences in the comments. "
            "See you in the next video."
        )

    return (
        f"{channel_name} का यह वीडियो देखने के लिए आपका धन्यवाद। "
        "उम्मीद है कि आपको यह जानकारी और कहानी पसंद आई होगी। "
        "अपनी राय और अनुभव कमेंट में जरूर साझा करें। "
        "फिर मिलेंगे एक नए वीडियो के साथ।"
    )


# ============================================================
# 7. BUILD LONG SCRIPT
# ============================================================

def build_long_script(
    topic,
    language="Hindi",
    duration=3,
    style="storytelling",
    channel_name=APP_NAME,
    studio_mode="general",
    extra_details=""
):
    topic = clean_text(topic, 1000)
    language = clean_text(language, 30).title()
    style = clean_text(style, 50).lower()
    channel_name = clean_text(channel_name, 150)
    extra_details = clean_text(extra_details, 5000)

    if not topic:
        raise ValueError("Please enter a video topic.")

    if language not in ALLOWED_LANGUAGES:
        language = "Hindi"

    if style not in SCRIPT_STYLES:
        style = "storytelling"

    if studio_mode not in VILLAGE_STUDIO_MODES:
        studio_mode = "general"

    opening = build_script_opening(
        topic,
        language,
        style,
        channel_name
    )

    body = build_script_main_body(
        topic,
        language,
        style,
        studio_mode
    )

    ending = build_script_ending(
        language,
        channel_name
    )

    sections = [
        opening,
        body,
        body
    ]

    if extra_details:
        sections.append(extra_details)

    target_words = estimate_script_words(
        duration,
        language
    )

    # Repeatable sections are used as a starter structure.
    # They are not presented as independently researched facts.
    current_text = " ".join(sections)

    words = current_text.split()

    if len(words) < target_words:
        while len(words) < target_words:
            words.extend(body.split())

    final_body = " ".join(words[:target_words])

    script = (
        opening
        + "\n\n"
        + final_body
        + "\n\n"
        + ending
    )

    return normalize_script_text(script)


# ============================================================
# 8. SCRIPT SECTION PLANNER
# ============================================================

def build_script_sections(script, language="Hindi"):
    script = normalize_script_text(script)

    paragraphs = [
        item.strip()
        for item in re.split(r"\n+", script)
        if item.strip()
    ]

    if not paragraphs:
        return []

    sections = []

    for index, paragraph in enumerate(paragraphs, start=1):

        if language == "English":
            title = f"Section {index}"
        else:
            title = f"भाग {index}"

        sections.append({
            "section_number": index,
            "title": title,
            "content": paragraph,
            "word_count": len(paragraph.split())
        })

    return sections


# ============================================================
# 9. SCENE NARRATION PLANNER
# ============================================================

def build_narration_plan(script, project):
    language = project.get("language", "Hindi")

    sections = build_script_sections(
        script,
        language
    )

    duration = project.get("duration", 1)

    total_seconds = int(duration) * 60

    if not sections:
        return []

    seconds_per_section = max(
        1,
        round(total_seconds / len(sections))
    )

    plan = []

    for index, section in enumerate(sections, start=1):
        plan.append({
            "scene_number": index,
            "title": section["title"],
            "narration": section["content"],
            "word_count": section["word_count"],
            "estimated_seconds": seconds_per_section
        })

    return plan


# ============================================================
# 10. SCRIPT VALIDATION
# ============================================================

def validate_generated_script(script):
    script = normalize_script_text(script)

    if not script:
        return {
            "valid": False,
            "error": "Script is empty.",
            "word_count": 0,
            "character_count": 0
        }

    words = script.split()

    return {
        "valid": True,
        "word_count": len(words),
        "character_count": len(script),
        "paragraph_count": len(
            [p for p in script.split("\n") if p.strip()]
        )
    }


# ============================================================
# 11. SCRIPT STUDIO STATUS
# ============================================================

def script_studio_status():
    return {
        "available": True,
        "styles": SCRIPT_STYLES,
        "languages": list(ALLOWED_LANGUAGES),
        "durations": list(ALLOWED_DURATIONS),
        "maximum_characters": 200000,
        "provider": PROVIDER_CONFIG["text_provider"],
        "provider_note": (
            "Template mode is active unless an AI text provider "
            "is configured."
        )
    }


# ============================================================
# 12. SCRIPT GENERATION API
# ============================================================

@app.route(
    "/api/script/generate",
    methods=["POST"]
)
@csrf_protected
def api_script_generate():
    try:
        data = request.get_json(silent=True) or {}

        script = build_long_script(
            topic=data.get("topic", ""),
            language=data.get("language", "Hindi"),
            duration=data.get("duration", 3),
            style=data.get("style", "storytelling"),
            channel_name=data.get(
                "channel_name",
                APP_NAME
            ),
            studio_mode=data.get(
                "studio_mode",
                "general"
            ),
            extra_details=data.get(
                "extra_details",
                ""
            )
        )

        validation = validate_generated_script(script)

        return jsonify({
            "success": True,
            "script": script,
            "validation": validation,
            "sections": build_script_sections(
                script,
                data.get("language", "Hindi")
            ),
            "message": (
                "Script template created successfully."
            )
        })

    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception:
        logger.exception("Script generation failed")

        return jsonify({
            "success": False,
            "error": "Could not generate script."
        }), 500


# ============================================================
# 13. SCRIPT SECTION API
# ============================================================

@app.route(
    "/api/script/sections",
    methods=["POST"]
)
@csrf_protected
def api_script_sections():
    data = request.get_json(silent=True) or {}

    script = data.get("script", "")
    language = data.get("language", "Hindi")

    if not clean_text(script, 200000):
        return jsonify({
            "success": False,
            "error": "Please provide a script."
        }), 400

    sections = build_script_sections(
        script,
        language
    )

    return jsonify({
        "success": True,
        "sections": sections,
        "count": len(sections)
    })


# ============================================================
# 14. NARRATION PLAN API
# ============================================================

@app.route(
    "/api/script/narration-plan",
    methods=["POST"]
)
@csrf_protected
def api_script_narration_plan():
    data = request.get_json(silent=True) or {}

    project_id = clean_text(
        data.get("project_id", ""),
        100
    )

    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    script = data.get(
        "script",
        project.get("script", "")
    )

    if not clean_text(script, 200000):
        return jsonify({
            "success": False,
            "error": "Script is empty."
        }), 400

    plan = build_narration_plan(
        script,
        project
    )

    return jsonify({
        "success": True,
        "project_id": project_id,
        "narration_plan": plan,
        "scene_count": len(plan)
    })


# ============================================================
# 15. SCRIPT STUDIO STATUS API
# ============================================================

@app.route(
    "/api/script/status",
    methods=["GET"]
)
def api_script_status():
    return jsonify({
        "success": True,
        "script_studio": script_studio_status()
    })


# ============================================================
# END OF PART 5
# PART 6 STARTS BELOW THIS LINE
# ============================================================
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 6 OF 15
# SCENE ORGANIZER - SCENE 01 TO 30
# ============================================================

MAX_SCENES_PER_PROJECT = 30


def scene_organizer_status():
    return {
        "module": "Scene Organizer",
        "version": "1.0",
        "max_scenes": MAX_SCENES_PER_PROJECT,
        "features": [
            "Scene numbering 01 to 30",
            "Individual scene titles",
            "Individual scene scripts",
            "Individual image prompts",
            "Scene duration",
            "Scene media tracking",
            "Scene ordering"
        ]
    }


def validate_scene_number(scene_number):
    try:
        number = int(scene_number)
    except (TypeError, ValueError):
        raise ValueError("Scene number must be a number.")

    if number < 1 or number > MAX_SCENES_PER_PROJECT:
        raise ValueError("Scene number must be between 1 and 30.")

    return number


def build_scene_filename(scene_number, extension):
    number = validate_scene_number(scene_number)
    extension = str(extension).lower().strip().lstrip(".")

    allowed = {"mp4", "mp3", "wav", "jpg", "jpeg", "png", "webp"}

    if extension not in allowed:
        raise ValueError("Unsupported scene file type.")

    return f"Scene_{number:02d}.{extension}"


def create_scene_organizer_item(
    project_id,
    scene_number,
    title="",
    script="",
    image_prompt="",
    duration=8
):
    number = validate_scene_number(scene_number)

    project = get_project(project_id)
    if not project:
        raise ValueError("Project not found.")

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        duration = 8

    duration = max(1, min(duration, 600))

    title = clean_text(title, 200)
    script = clean_text(script, 12000)
    image_prompt = clean_text(image_prompt, 3000)

    existing = get_project_scenes(project_id)

    for item in existing:
        if int(item.get("scene_number", 0)) == number:
            raise ValueError(
                f"Scene {number:02d} already exists."
            )

    return create_scene(
        project_id=project_id,
        scene_number=number,
        title=title or f"Scene {number:02d}",
        script=script,
        image_prompt=image_prompt,
        duration=duration
    )


def get_project_scenes(project_id):
    project = get_project(project_id)
    if not project:
        raise ValueError("Project not found.")

    return list_scenes(project_id)


def organize_project_scenes(project_id):
    scenes = get_project_scenes(project_id)

    scenes = sorted(
        scenes,
        key=lambda item: int(item.get("scene_number", 0))
    )

    result = []

    for scene in scenes:
        number = int(scene.get("scene_number", 0))

        result.append({
            "scene_id": scene.get("id"),
            "scene_number": number,
            "scene_label": f"Scene {number:02d}",
            "title": scene.get("title", ""),
            "script": scene.get("script", ""),
            "image_prompt": scene.get("image_prompt", ""),
            "duration": scene.get("duration", 8),
            "video_path": scene.get("video_path"),
            "audio_path": scene.get("audio_path"),
            "image_path": scene.get("image_path"),
            "video_filename": build_scene_filename(number, "mp4"),
            "audio_filename": build_scene_filename(number, "mp3"),
            "image_filename": build_scene_filename(number, "jpg")
        })

    return result


def scene_organizer_summary(project_id):
    scenes = organize_project_scenes(project_id)

    total_duration = sum(
        int(scene.get("duration", 0) or 0)
        for scene in scenes
    )

    return {
        "project_id": project_id,
        "total_scenes": len(scenes),
        "maximum_scenes": MAX_SCENES_PER_PROJECT,
        "remaining_slots": max(
            0, MAX_SCENES_PER_PROJECT - len(scenes)
        ),
        "total_duration_seconds": total_duration,
        "scenes": scenes
    }


def update_scene_organizer_item(scene_id, data):
    if not isinstance(data, dict):
        raise ValueError("Scene data must be an object.")

    allowed_fields = {
        "title",
        "script",
        "image_prompt",
        "duration",
        "scene_number"
    }

    updates = {
        key: value
        for key, value in data.items()
        if key in allowed_fields
    }

    if "scene_number" in updates:
        updates["scene_number"] = validate_scene_number(
            updates["scene_number"]
        )

    if "title" in updates:
        updates["title"] = clean_text(updates["title"], 200)

    if "script" in updates:
        updates["script"] = clean_text(updates["script"], 12000)

    if "image_prompt" in updates:
        updates["image_prompt"] = clean_text(
            updates["image_prompt"], 3000
        )

    if "duration" in updates:
        try:
            updates["duration"] = max(
                1, min(int(updates["duration"]), 600)
            )
        except (TypeError, ValueError):
            raise ValueError("Invalid scene duration.")

    if not updates:
        raise ValueError("No valid scene fields provided.")

    return update_scene(scene_id, updates)


def create_scene_organizer_from_script(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    script = project.get("script", "")

    if not script:
        raise ValueError("Generate or save a script first.")

    sections = build_script_sections(script)

    if not sections:
        raise ValueError("No script sections were created.")

    if len(sections) > MAX_SCENES_PER_PROJECT:
        sections = sections[:MAX_SCENES_PER_PROJECT]

    existing = get_project_scenes(project_id)

    if existing:
        raise ValueError(
            "Scenes already exist. Remove them before creating "
            "a new scene plan."
        )

    created = []

    for index, section in enumerate(sections, start=1):
        if index > MAX_SCENES_PER_PROJECT:
            break

        title = section.get(
            "title", f"Scene {index:02d}"
        )

        scene_script = section.get("text", "")

        image_prompt = build_scene_image_prompt(
            title,
            scene_script,
            project.get("language", "English")
        )

        scene = create_scene(
            project_id=project_id,
            scene_number=index,
            title=title,
            script=scene_script,
            image_prompt=image_prompt,
            duration=estimate_scene_duration(scene_script)
        )

        created.append(scene)

    return {
        "project_id": project_id,
        "created_count": len(created),
        "scenes": created
    }


@app.get("/api/scene-organizer/status")
def api_scene_organizer_status():
    return jsonify(scene_organizer_status())


@app.get("/api/projects/<project_id>/scene-organizer")
def api_get_scene_organizer(project_id):
    try:
        return jsonify(scene_organizer_summary(project_id))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.post("/api/projects/<project_id>/scene-organizer")
@csrf_protected
def api_create_scene_organizer_item(project_id):
    data = request.get_json(silent=True) or {}

    try:
        scene = create_scene_organizer_item(
            project_id=project_id,
            scene_number=data.get("scene_number"),
            title=data.get("title", ""),
            script=data.get("script", ""),
            image_prompt=data.get("image_prompt", ""),
            duration=data.get("duration", 8)
        )

        return jsonify({
            "success": True,
            "scene": scene
        }), 201

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.put("/api/scene-organizer/<scene_id>")
@csrf_protected
def api_update_scene_organizer_item(scene_id):
    data = request.get_json(silent=True) or {}

    try:
        scene = update_scene_organizer_item(scene_id, data)

        if not scene:
            return jsonify({"error": "Scene not found."}), 404

        return jsonify({
            "success": True,
            "scene": scene
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/projects/<project_id>/scene-organizer/from-script")
@csrf_protected
def api_create_scene_organizer_from_script(project_id):
    try:
        result = create_scene_organizer_from_script(project_id)
        return jsonify({
            "success": True,
            **result
        }), 201

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


# END PART 6

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 7 OF 15
# VOICE STUDIO - HINDI / ENGLISH - MALE / FEMALE
# ============================================================

import edge_tts


VOICE_STUDIO_OPTIONS = {
    "hindi_male": {
        "language": "Hindi",
        "gender": "Male",
        "voice": "hi-IN-MadhurNeural"
    },
    "hindi_female": {
        "language": "Hindi",
        "gender": "Female",
        "voice": "hi-IN-SwaraNeural"
    },
    "english_male": {
        "language": "English",
        "gender": "Male",
        "voice": "en-US-GuyNeural"
    },
    "english_female": {
        "language": "English",
        "gender": "Female",
        "voice": "en-US-JennyNeural"
    }
}


def get_voice_studio_options():
    return {
        key: {
            "language": value["language"],
            "gender": value["gender"],
            "voice": value["voice"]
        }
        for key, value in VOICE_STUDIO_OPTIONS.items()
    }


def normalize_voice_choice(language="Hindi", gender="Male"):
    language = str(language).strip().lower()
    gender = str(gender).strip().lower()

    if language not in ("hindi", "english"):
        raise ValueError("Language must be Hindi or English.")

    if gender not in ("male", "female"):
        raise ValueError("Gender must be Male or Female.")

    key = f"{language}_{gender}"

    if key not in VOICE_STUDIO_OPTIONS:
        raise ValueError("Selected voice is not available.")

    return VOICE_STUDIO_OPTIONS[key]["voice"]


def get_voice_studio_path(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    folder = AUDIO_DIR / safe_filename(project_id)
    folder.mkdir(parents=True, exist_ok=True)

    return folder


async def generate_voice_file(
    text,
    output_path,
    voice_id,
    rate="+0%",
    volume="+0%"
):
    text = str(text or "").strip()

    if not text:
        raise ValueError("Voice text is empty.")

    if len(text) > 12000:
        raise ValueError("Text is too long for one audio request.")

    if voice_id not in [
        item["voice"] for item in VOICE_STUDIO_OPTIONS.values()
    ]:
        raise ValueError("Unsupported voice selection.")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    communicator = edge_tts.Communicate(
        text=text,
        voice=voice_id,
        rate=rate,
        volume=volume
    )

    await communicator.save(str(output_path))

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Audio generation failed.")

    return str(output_path)


def generate_voice_file_sync(
    text,
    output_path,
    voice_id,
    rate="+0%",
    volume="+0%"
):
    return asyncio.run(
        generate_voice_file(
            text=text,
            output_path=output_path,
            voice_id=voice_id,
            rate=rate,
            volume=volume
        )
    )


def get_scene_voice_text(scene):
    return str(
        scene.get("script")
        or scene.get("narration")
        or ""
    ).strip()


def generate_project_scene_audio(
    project_id,
    language="Hindi",
    gender="Male",
    overwrite=False
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    voice_id = normalize_voice_choice(language, gender)
    scenes = get_project_scenes(project_id)

    if not scenes:
        raise ValueError("No scenes found in this project.")

    audio_folder = get_voice_studio_path(project_id)
    generated = []
    skipped = []
    errors = []

    for scene in sorted(
        scenes,
        key=lambda item: int(item.get("scene_number", 0))
    ):
        scene_id = scene.get("id")
        number = int(scene.get("scene_number", 0))

        if number < 1 or number > MAX_SCENES_PER_PROJECT:
            errors.append({
                "scene": number,
                "error": "Invalid scene number."
            })
            continue

        narration = get_scene_voice_text(scene)

        if not narration:
            skipped.append({
                "scene": number,
                "reason": "Scene script is empty."
            })
            continue

        audio_path = audio_folder / f"Scene_{number:02d}.mp3"

        if audio_path.exists() and not overwrite:
            skipped.append({
                "scene": number,
                "reason": "Audio already exists."
            })
            continue

        try:
            saved_path = generate_voice_file_sync(
                text=narration,
                output_path=audio_path,
                voice_id=voice_id
            )

            update_scene_media_path(
                scene_id,
                "audio_path",
                saved_path
            )

            generated.append({
                "scene": number,
                "filename": audio_path.name,
                "path": saved_path,
                "size": audio_path.stat().st_size
            })

        except Exception as exc:
            errors.append({
                "scene": number,
                "error": str(exc)[:300]
            })

    return {
        "success": len(generated) > 0,
        "project_id": project_id,
        "voice": voice_id,
        "generated_count": len(generated),
        "skipped_count": len(skipped),
        "error_count": len(errors),
        "generated": generated,
        "skipped": skipped,
        "errors": errors
    }


def generate_full_project_voice(
    project_id,
    language="Hindi",
    gender="Male",
    overwrite=False
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    script = str(project.get("script") or "").strip()

    if not script:
        raise ValueError("Project script is empty.")

    voice_id = normalize_voice_choice(language, gender)

    audio_folder = get_voice_studio_path(project_id)
    output_path = audio_folder / "Full_Voice.mp3"

    if output_path.exists() and not overwrite:
        raise ValueError(
            "Full voice already exists. Enable overwrite to replace it."
        )

    saved_path = generate_voice_file_sync(
        text=script[:12000],
        output_path=output_path,
        voice_id=voice_id
    )

    return {
        "success": True,
        "project_id": project_id,
        "voice": voice_id,
        "filename": output_path.name,
        "path": saved_path,
        "size": output_path.stat().st_size,
        "note": (
            "Long scripts above 12000 characters are currently "
            "limited in this version."
        )
    }


def voice_studio_status():
    return {
        "module": "Voice Studio",
        "provider": "Edge TTS",
        "available_voices": get_voice_studio_options(),
        "features": [
            "Hindi Male",
            "Hindi Female",
            "English Male",
            "English Female",
            "Scene audio generation",
            "Full project voice generation",
            "MP3 output"
        ]
    }


@app.get("/api/voice/options")
def api_voice_options():
    return jsonify({
        "success": True,
        "voices": get_voice_studio_options()
    })


@app.get("/api/voice/status")
def api_voice_status():
    return jsonify(voice_studio_status())


@app.post("/api/projects/<project_id>/voice/scenes")
@csrf_protected
def api_generate_scene_voices(project_id):
    data = request.get_json(silent=True) or {}

    language = data.get("language", "Hindi")
    gender = data.get("gender", "Male")
    overwrite = bool(data.get("overwrite", False))

    try:
        result = generate_project_scene_audio(
            project_id=project_id,
            language=language,
            gender=gender,
            overwrite=overwrite
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    except Exception as exc:
        app.logger.exception("Scene voice generation failed.")
        return jsonify({
            "error": "Voice generation failed.",
            "details": str(exc)[:300]
        }), 500


@app.post("/api/projects/<project_id>/voice/full")
@csrf_protected
def api_generate_full_voice(project_id):
    data = request.get_json(silent=True) or {}

    language = data.get("language", "Hindi")
    gender = data.get("gender", "Male")
    overwrite = bool(data.get("overwrite", False))

    try:
        result = generate_full_project_voice(
            project_id=project_id,
            language=language,
            gender=gender,
            overwrite=overwrite
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    except Exception as exc:
        app.logger.exception("Full voice generation failed.")
        return jsonify({
            "error": "Full voice generation failed.",
            "details": str(exc)[:300]
        }), 500


# END PART 7

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 8 OF 15
# YOUTUBE SEO STUDIO
# TITLE / DESCRIPTION / TAGS / HASHTAGS / KEYWORDS
# ============================================================

import re


def seo_clean_keyword(value, max_length=80):
    value = str(value or "").strip()
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"[<>\"']", "", value)
    return value[:max_length]


def seo_unique_list(items, limit=30):
    output = []
    seen = set()

    for item in items:
        item = seo_clean_keyword(item)

        if not item:
            continue

        key = item.lower()

        if key not in seen:
            seen.add(key)
            output.append(item)

        if len(output) >= limit:
            break

    return output


def seo_extract_keywords(topic, channel_name="", language="English"):
    topic = seo_clean_keyword(topic, 250)
    channel_name = seo_clean_keyword(channel_name, 100)

    if not topic:
        raise ValueError("Video topic is required.")

    words = re.findall(r"[\w]+", topic.lower(), flags=re.UNICODE)

    stop_words = {
        "the", "and", "for", "with", "from", "this",
        "that", "your", "you", "are", "was", "will",
        "में", "का", "की", "के", "और", "है", "हैं",
        "एक", "यह", "वह", "से", "पर", "को"
    }

    important = [
        word for word in words
        if word not in stop_words and len(word) > 1
    ]

    phrases = [topic]

    if important:
        phrases.append(" ".join(important[:4]))
        phrases.append(" ".join(important[:2]))

    if language.lower() == "hindi":
        phrases.extend([
            topic + " कहानी",
            topic + " जानकारी",
            topic + " वीडियो"
        ])
    else:
        phrases.extend([
            topic + " explained",
            topic + " video",
            topic + " guide"
        ])

    if channel_name:
        phrases.append(channel_name)

    return seo_unique_list(phrases, 15)


def build_seo_title(topic, language="English", style="curiosity"):
    topic = seo_clean_keyword(topic, 250)

    if not topic:
        raise ValueError("Video topic is required.")

    language = str(language).lower()
    style = str(style).lower()

    if language == "hindi":
        templates = {
            "curiosity": f"{topic} की अनसुनी कहानी | जानिए पूरी बात",
            "emotional": f"{topic} से जुड़ी एक दिल छू लेने वाली कहानी",
            "educational": f"{topic}: पूरी जानकारी आसान हिंदी में",
            "simple": topic
        }
    else:
        templates = {
            "curiosity": f"The Story of {topic} | What You Should Know",
            "emotional": f"An Inspiring Story About {topic}",
            "educational": f"{topic} Explained: A Simple Guide",
            "simple": topic
        }

    return templates.get(style, templates["curiosity"])[:100]


def build_seo_description(
    topic,
    channel_name="",
    language="English",
    keywords=None
):
    topic = seo_clean_keyword(topic, 250)
    channel_name = seo_clean_keyword(channel_name, 100)
    keywords = keywords or []

    if language.lower() == "hindi":
        description = (
            f"इस वीडियो में हम {topic} के बारे में विस्तार से जानेंगे।\n\n"
            "वीडियो को अंत तक देखें और अपनी राय कमेंट में जरूर बताएं।\n\n"
            f"मुख्य विषय: {topic}\n\n"
            "वीडियो पसंद आए तो Like और Subscribe करें।"
        )
    else:
        description = (
            f"In this video, we explore {topic} in a clear and engaging way.\n\n"
            "Watch until the end and share your thoughts in the comments.\n\n"
            f"Main topic: {topic}\n\n"
            "If you enjoy the video, like and subscribe for more content."
        )

    if channel_name:
        description += f"\n\nChannel: {channel_name}"

    if keywords:
        description += (
            "\n\nRelated topics: "
            + ", ".join(keywords[:8])
        )

    return description[:5000]


def build_seo_tags(topic, language="English", channel_name=""):
    keywords = seo_extract_keywords(
        topic,
        channel_name,
        language
    )

    tags = list(keywords)

    if language.lower() == "hindi":
        tags.extend([
            "Hindi video",
            "Hindi story",
            "Hindi information",
            "हिंदी वीडियो",
            "हिंदी कहानी"
        ])
    else:
        tags.extend([
            "YouTube video",
            "English video",
            "explained",
            "educational content"
        ])

    return seo_unique_list(tags, 25)


def build_seo_hashtags(topic, language="English"):
    keywords = seo_extract_keywords(topic, language=language)

    hashtags = []

    for keyword in keywords[:5]:
        cleaned = re.sub(r"[^\w]", "", keyword, flags=re.UNICODE)

        if cleaned:
            hashtags.append("#" + cleaned)

    if language.lower() == "hindi":
        hashtags.extend(["#HindiVideo", "#HindiStory"])
    else:
        hashtags.extend(["#YouTube", "#Video"])

    return seo_unique_list(hashtags, 8)


def generate_seo_package(
    topic,
    channel_name="",
    language="English",
    title_style="curiosity"
):
    topic = seo_clean_keyword(topic, 250)

    if not topic:
        raise ValueError("Video topic is required.")

    language = (
        "Hindi" if str(language).lower() == "hindi"
        else "English"
    )

    keywords = seo_extract_keywords(
        topic,
        channel_name,
        language
    )

    return {
        "success": True,
        "topic": topic,
        "language": language,
        "title": build_seo_title(
            topic,
            language,
            title_style
        ),
        "description": build_seo_description(
            topic,
            channel_name,
            language,
            keywords
        ),
        "tags": build_seo_tags(
            topic,
            language,
            channel_name
        ),
        "hashtags": build_seo_hashtags(
            topic,
            language
        ),
        "keywords": keywords,
        "provider": "built_in_template",
        "note": (
            "These are template-based SEO suggestions. "
            "They are not live YouTube search-volume or ranking data."
        )
    }


def save_project_seo(project_id, seo_data):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if not isinstance(seo_data, dict):
        raise ValueError("SEO data must be an object.")

    allowed = {
        "title",
        "description",
        "tags",
        "hashtags",
        "keywords"
    }

    clean_data = {}

    for key in allowed:
        if key not in seo_data:
            continue

        value = seo_data[key]

        if key == "title":
            clean_data[key] = seo_clean_keyword(value, 100)

        elif key == "description":
            clean_data[key] = str(value or "")[:5000]

        else:
            if not isinstance(value, list):
                raise ValueError(f"{key} must be a list.")

            clean_data[key] = seo_unique_list(
                value,
                30
            )

    current_metadata = project.get("metadata", {})

    if not isinstance(current_metadata, dict):
        current_metadata = {}

    current_metadata["seo"] = clean_data

    updated = update_project(
        project_id,
        {"metadata": current_metadata}
    )

    if not updated:
        raise ValueError("Could not save SEO information.")

    return clean_data


def get_project_seo(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    return metadata.get("seo", {})


@app.post("/api/seo/generate")
@csrf_protected
def api_generate_seo():
    data = request.get_json(silent=True) or {}

    try:
        result = generate_seo_package(
            topic=data.get("topic", ""),
            channel_name=data.get("channel_name", ""),
            language=data.get("language", "English"),
            title_style=data.get("title_style", "curiosity")
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/projects/<project_id>/seo")
@csrf_protected
def api_save_project_seo(project_id):
    data = request.get_json(silent=True) or {}

    try:
        saved = save_project_seo(project_id, data)

        return jsonify({
            "success": True,
            "seo": saved
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/projects/<project_id>/seo")
def api_get_project_seo(project_id):
    try:
        return jsonify({
            "success": True,
            "seo": get_project_seo(project_id)
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.get("/api/seo/status")
def api_seo_status():
    return jsonify({
        "module": "YouTube SEO Studio",
        "provider": "built_in_template",
        "features": [
            "Title suggestions",
            "Description generation",
            "Tags",
            "Hashtags",
            "Keywords",
            "Project SEO saving"
        ],
        "live_keyword_research": False,
        "live_rank_tracking": False
    })


# END PART 8

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 9 OF 15
# THUMBNAIL STUDIO + IMAGE PROMPT GENERATOR
# ============================================================

THUMBNAIL_STYLES = {
    "cinematic": "cinematic lighting, dramatic composition, realistic details",
    "realistic": "photorealistic, natural lighting, realistic environment",
    "documentary": "documentary photography, authentic environment, natural colors",
    "colorful": "vibrant colors, rich details, visually engaging composition",
    "technology": "futuristic technology, modern digital environment, cinematic lighting",
    "village": "authentic Indian village atmosphere, rural landscape, natural colors"
}


def normalize_image_ratio(ratio="16:9"):
    ratio = str(ratio).strip()

    allowed = {
        "16:9": "16:9",
        "9:16": "9:16",
        "1:1": "1:1"
    }

    if ratio not in allowed:
        raise ValueError("Ratio must be 16:9, 9:16 or 1:1.")

    return allowed[ratio]


def normalize_thumbnail_style(style="cinematic"):
    style = str(style or "cinematic").strip().lower()

    if style not in THUMBNAIL_STYLES:
        raise ValueError("Unsupported thumbnail style.")

    return style


def build_thumbnail_prompt(
    topic,
    style="cinematic",
    ratio="16:9",
    language="English",
    include_text=False
):
    topic = clean_text(topic, 250)

    if not topic:
        raise ValueError("Thumbnail topic is required.")

    ratio = normalize_image_ratio(ratio)
    style = normalize_thumbnail_style(style)

    style_description = THUMBNAIL_STYLES[style]

    text_instruction = (
        "Include short, readable title text related to the topic."
        if include_text
        else "No text, no letters, no captions, no watermark, no logo."
    )

    if ratio == "16:9":
        composition = (
            "wide horizontal YouTube thumbnail, 16:9 composition, "
            "clear central subject, strong visual hierarchy"
        )
    elif ratio == "9:16":
        composition = (
            "vertical 9:16 composition for YouTube Shorts, "
            "subject clearly visible in the center"
        )
    else:
        composition = (
            "square 1:1 composition, balanced framing"
        )

    return (
        f"Create an original image about: {topic}. "
        f"Visual style: {style_description}. "
        f"Composition: {composition}. "
        f"{text_instruction} "
        "High visual quality, detailed environment, "
        "professional composition, no copied artwork."
    )


def build_scene_image_prompt(
    scene_title,
    scene_script,
    language="English",
    style="realistic",
    ratio="16:9"
):
    scene_title = clean_text(scene_title, 200)
    scene_script = clean_text(scene_script, 1500)

    if not scene_title and not scene_script:
        raise ValueError("Scene title or script is required.")

    style = normalize_thumbnail_style(style)
    ratio = normalize_image_ratio(ratio)

    subject = scene_title or scene_script[:180]

    return (
        f"Original visual scene: {subject}. "
        f"Scene context: {scene_script[:700]}. "
        f"Visual treatment: {THUMBNAIL_STYLES[style]}. "
        f"Aspect ratio: {ratio}. "
        "Keep the scene coherent and realistic. "
        "No watermark, no logo, no unwanted text. "
        "Do not duplicate characters or objects."
    )


def generate_thumbnail_package(
    topic,
    channel_name="",
    style="cinematic",
    language="English"
):
    topic = clean_text(topic, 250)
    channel_name = clean_text(channel_name, 100)

    if not topic:
        raise ValueError("Topic is required.")

    horizontal_prompt = build_thumbnail_prompt(
        topic=topic,
        style=style,
        ratio="16:9",
        language=language,
        include_text=False
    )

    vertical_prompt = build_thumbnail_prompt(
        topic=topic,
        style=style,
        ratio="9:16",
        language=language,
        include_text=False
    )

    return {
        "success": True,
        "topic": topic,
        "channel_name": channel_name,
        "style": style,
        "youtube_thumbnail": {
            "ratio": "16:9",
            "recommended_size": "1280x720",
            "prompt": horizontal_prompt
        },
        "shorts_cover": {
            "ratio": "9:16",
            "recommended_size": "1080x1920",
            "prompt": vertical_prompt
        },
        "provider": "prompt_only",
        "image_generated": False,
        "note": (
            "This module creates image prompts only. "
            "An image provider must be configured to generate images."
        )
    }


def save_project_thumbnail_data(project_id, data):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if not isinstance(data, dict):
        raise ValueError("Thumbnail data must be an object.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    allowed = {
        "style",
        "youtube_thumbnail",
        "shorts_cover",
        "image_prompts"
    }

    clean_data = {}

    for key in allowed:
        if key not in data:
            continue

        value = data[key]

        if isinstance(value, str):
            clean_data[key] = value[:5000]
        elif isinstance(value, dict):
            clean_data[key] = value
        elif isinstance(value, list):
            clean_data[key] = value[:30]
        else:
            raise ValueError(f"Invalid value for {key}.")

    metadata["thumbnail_studio"] = clean_data

    updated = update_project(
        project_id,
        {"metadata": metadata}
    )

    if not updated:
        raise ValueError("Could not save thumbnail data.")

    return clean_data


def get_project_thumbnail_data(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    return metadata.get("thumbnail_studio", {})


def generate_project_scene_image_prompts(
    project_id,
    style="realistic",
    ratio="16:9"
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = get_project_scenes(project_id)

    if not scenes:
        raise ValueError("No scenes found.")

    prompts = []

    for scene in sorted(
        scenes,
        key=lambda item: int(item.get("scene_number", 0))
    ):
        number = int(scene.get("scene_number", 0))

        prompt = build_scene_image_prompt(
            scene_title=scene.get("title", ""),
            scene_script=scene.get("script", ""),
            language=project.get("language", "English"),
            style=style,
            ratio=ratio
        )

        prompts.append({
            "scene_number": number,
            "scene_label": f"Scene {number:02d}",
            "prompt": prompt
        })

    return {
        "success": True,
        "project_id": project_id,
        "count": len(prompts),
        "ratio": normalize_image_ratio(ratio),
        "prompts": prompts,
        "provider": "prompt_only"
    }


@app.get("/api/thumbnail/styles")
def api_thumbnail_styles():
    return jsonify({
        "success": True,
        "styles": THUMBNAIL_STYLES,
        "ratios": ["16:9", "9:16", "1:1"]
    })


@app.post("/api/thumbnail/generate")
@csrf_protected
def api_generate_thumbnail():
    data = request.get_json(silent=True) or {}

    try:
        result = generate_thumbnail_package(
            topic=data.get("topic", ""),
            channel_name=data.get("channel_name", ""),
            style=data.get("style", "cinematic"),
            language=data.get("language", "English")
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/projects/<project_id>/thumbnail")
@csrf_protected
def api_save_project_thumbnail(project_id):
    data = request.get_json(silent=True) or {}

    try:
        saved = save_project_thumbnail_data(project_id, data)

        return jsonify({
            "success": True,
            "thumbnail_studio": saved
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/projects/<project_id>/thumbnail")
def api_get_project_thumbnail(project_id):
    try:
        return jsonify({
            "success": True,
            "thumbnail_studio": get_project_thumbnail_data(project_id)
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.post("/api/projects/<project_id>/image-prompts")
@csrf_protected
def api_generate_project_image_prompts(project_id):
    data = request.get_json(silent=True) or {}

    try:
        result = generate_project_scene_image_prompts(
            project_id=project_id,
            style=data.get("style", "realistic"),
            ratio=data.get("ratio", "16:9")
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/thumbnail/status")
def api_thumbnail_status():
    return jsonify({
        "module": "Thumbnail and Image Prompt Studio",
        "provider": "prompt_only",
        "image_generation_available": False,
        "features": [
            "16:9 YouTube thumbnail prompts",
            "9:16 Shorts cover prompts",
            "1:1 image prompts",
            "Multiple visual styles",
            "Individual scene image prompts",
            "Project thumbnail data saving"
        ]
    })


# END PART 9

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 10 OF 15
# SHORTS + REELS + SOCIAL MEDIA CONTENT STUDIO
# ============================================================

SOCIAL_PLATFORMS = {
    "youtube_shorts": {
        "name": "YouTube Shorts",
        "ratio": "9:16",
        "max_duration": 180
    },
    "instagram_reels": {
        "name": "Instagram Reels",
        "ratio": "9:16",
        "max_duration": 180
    },
    "facebook_reels": {
        "name": "Facebook Reels",
        "ratio": "9:16",
        "max_duration": 90
    }
}


def normalize_social_platform(platform):
    platform = str(platform or "").strip().lower()

    if platform not in SOCIAL_PLATFORMS:
        raise ValueError("Unsupported social media platform.")

    return SOCIAL_PLATFORMS[platform]


def split_short_script(text, max_words=90):
    text = normalize_script_text(text)

    if not text:
        return []

    try:
        max_words = int(max_words)
    except (TypeError, ValueError):
        max_words = 90

    max_words = max(20, min(max_words, 250))

    words = text.split()
    chunks = []

    for start in range(0, len(words), max_words):
        chunk = " ".join(words[start:start + max_words])
        if chunk:
            chunks.append(chunk)

    return chunks


def build_short_video_script(
    topic,
    language="English",
    style="curiosity",
    max_words=90
):
    topic = clean_text(topic, 250)

    if not topic:
        raise ValueError("Short video topic is required.")

    language = str(language).lower()
    style = str(style).lower()

    if language == "hindi":
        openings = {
            "curiosity": f"क्या आप जानते हैं? {topic} के बारे में एक खास बात जानिए।",
            "emotional": f"आज की यह कहानी {topic} से जुड़ी है।",
            "educational": f"आइए आसान भाषा में समझते हैं {topic}।",
            "story": f"एक दिन की बात है, {topic} से जुड़ी एक दिलचस्प घटना हुई।"
        }

        endings = [
            "आपकी इस बारे में क्या राय है? कमेंट में बताइए।",
            "ऐसी और जानकारी के लिए चैनल को सब्सक्राइब करें।"
        ]
    else:
        openings = {
            "curiosity": f"Did you know this about {topic}? Here is something interesting.",
            "emotional": f"Here is a meaningful story about {topic}.",
            "educational": f"Let's understand {topic} in a simple way.",
            "story": f"Imagine a day when something interesting happened around {topic}."
        }

        endings = [
            "What do you think? Share your thoughts in the comments.",
            "Subscribe for more interesting videos."
        ]

    opening = openings.get(style, openings["curiosity"])

    body = (
        f"{topic} is an interesting subject worth exploring. "
        "There are important details and lessons that can help us "
        "understand it better."
    )

    ending = endings[0]

    script = f"{opening}\n\n{body}\n\n{ending}"

    words = script.split()

    if len(words) > max_words:
        script = " ".join(words[:max_words])

    return script


def build_social_caption(
    topic,
    platform="youtube_shorts",
    language="English"
):
    platform_info = normalize_social_platform(platform)

    topic = clean_text(topic, 250)

    if not topic:
        raise ValueError("Topic is required.")

    if language.lower() == "hindi":
        caption = (
            f"{topic} पर यह छोटा वीडियो जरूर देखें। "
            "अपनी राय कमेंट में बताएं।"
        )
    else:
        caption = (
            f"Watch this short video about {topic}. "
            "Share your thoughts in the comments!"
        )

    return {
        "platform": platform_info["name"],
        "caption": caption,
        "ratio": platform_info["ratio"],
        "recommended_max_duration": platform_info["max_duration"]
    }


def build_social_hashtags(topic, language="English"):
    topic = clean_text(topic, 250)

    words = re.findall(
        r"[\w]+",
        topic,
        flags=re.UNICODE
    )

    tags = []

    for word in words[:5]:
        if len(word) > 1:
            tags.append("#" + word)

    if language.lower() == "hindi":
        tags.extend([
            "#HindiShorts",
            "#HindiVideo",
            "#ShortStory"
        ])
    else:
        tags.extend([
            "#Shorts",
            "#Reels",
            "#Video"
        ])

    return seo_unique_list(tags, 10)


def generate_social_content_package(
    topic,
    channel_name="",
    language="English",
    platform="youtube_shorts",
    style="curiosity"
):
    topic = clean_text(topic, 250)
    channel_name = clean_text(channel_name, 100)

    if not topic:
        raise ValueError("Topic is required.")

    platform_info = normalize_social_platform(platform)

    script = build_short_video_script(
        topic=topic,
        language=language,
        style=style,
        max_words=90
    )

    caption = build_social_caption(
        topic=topic,
        platform=platform,
        language=language
    )

    hashtags = build_social_hashtags(
        topic,
        language
    )

    title = build_seo_title(
        topic,
        language,
        style="curiosity"
    )

    return {
        "success": True,
        "topic": topic,
        "channel_name": channel_name,
        "platform": platform,
        "platform_name": platform_info["name"],
        "format": "vertical",
        "aspect_ratio": "9:16",
        "script": script,
        "title": title,
        "caption": caption["caption"],
        "hashtags": hashtags,
        "estimated_word_count": len(script.split()),
        "provider": "built_in_template",
        "video_created": False
    }


def generate_project_shorts(project_id, limit=10):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = get_project_scenes(project_id)

    if not scenes:
        raise ValueError("No scenes found for Shorts creation.")

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 10

    limit = max(1, min(limit, 30))

    results = []

    for scene in sorted(
        scenes,
        key=lambda item: int(item.get("scene_number", 0))
    )[:limit]:

        topic = (
            scene.get("title")
            or scene.get("script", "")[:150]
        )

        package = generate_social_content_package(
            topic=topic,
            channel_name=project.get("channel_name", ""),
            language=project.get("language", "English"),
            platform="youtube_shorts"
        )

        results.append({
            "scene_number": scene.get("scene_number"),
            "title": package["title"],
            "script": package["script"],
            "hashtags": package["hashtags"],
            "aspect_ratio": "9:16"
        })

    return {
        "success": True,
        "project_id": project_id,
        "shorts_count": len(results),
        "shorts": results
    }


def save_project_social_content(project_id, data):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if not isinstance(data, dict):
        raise ValueError("Social content must be an object.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    metadata["social_content"] = data

    updated = update_project(
        project_id,
        {"metadata": metadata}
    )

    if not updated:
        raise ValueError("Could not save social content.")

    return data


def get_project_social_content(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    return metadata.get("social_content", {})


@app.get("/api/social/platforms")
def api_social_platforms():
    return jsonify({
        "success": True,
        "platforms": SOCIAL_PLATFORMS
    })


@app.post("/api/social/generate")
@csrf_protected
def api_generate_social_content():
    data = request.get_json(silent=True) or {}

    try:
        result = generate_social_content_package(
            topic=data.get("topic", ""),
            channel_name=data.get("channel_name", ""),
            language=data.get("language", "English"),
            platform=data.get("platform", "youtube_shorts"),
            style=data.get("style", "curiosity")
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/projects/<project_id>/shorts/generate")
@csrf_protected
def api_generate_project_shorts(project_id):
    data = request.get_json(silent=True) or {}

    try:
        result = generate_project_shorts(
            project_id,
            data.get("limit", 10)
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/projects/<project_id>/social-content")
@csrf_protected
def api_save_project_social_content(project_id):
    data = request.get_json(silent=True) or {}

    try:
        saved = save_project_social_content(
            project_id,
            data
        )

        return jsonify({
            "success": True,
            "social_content": saved
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/projects/<project_id>/social-content")
def api_get_project_social_content(project_id):
    try:
        return jsonify({
            "success": True,
            "social_content": get_project_social_content(project_id)
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.get("/api/social/status")
def api_social_status():
    return jsonify({
        "module": "Shorts and Social Media Studio",
        "provider": "built_in_template",
        "video_generation_available": False,
        "features": [
            "YouTube Shorts scripts",
            "Instagram Reels captions",
            "Facebook Reels captions",
            "Vertical 9:16 prompts",
            "Hashtag suggestions",
            "Project Shorts planning"
        ]
    })


# END PART 10

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 11 OF 15
# USA + INDIA AUDIENCE PLANNER
# 30-DAY CONTENT CALENDAR
# ============================================================

from datetime import date, timedelta


AUDIENCE_MARKETS = {
    "usa": {
        "name": "United States",
        "timezone": "America/New_York",
        "language": "English",
        "audience_style": "clear, engaging, informative",
        "shorts_days": [1, 3, 5, 7],
        "long_video_days": [2, 6]
    },
    "india": {
        "name": "India",
        "timezone": "Asia/Kolkata",
        "language": "Hindi",
        "audience_style": "simple, relatable, engaging",
        "shorts_days": [1, 3, 5, 7],
        "long_video_days": [2, 6]
    }
}


CONTENT_CATEGORIES = {
    "ai_technology": {
        "name": "AI and Future Technology",
        "usa_topics": [
            "How AI May Change Everyday Life",
            "AI Tools for Everyday Productivity",
            "The Future of Smart Homes",
            "How Robots Could Help People",
            "Technology Trends to Watch"
        ],
        "india_topics": [
            "आर्टिफिशियल इंटेलिजेंस क्या है",
            "AI से बदलती रोजमर्रा की जिंदगी",
            "भविष्य की स्मार्ट टेक्नोलॉजी",
            "रोबोट कैसे काम करते हैं",
            "भारत में AI का भविष्य"
        ]
    },
    "village_life": {
        "name": "Village Life",
        "usa_topics": [
            "A Peaceful Day in an Indian Village",
            "Traditional Village Life and Culture",
            "The Beauty of Rural India",
            "A Day with an Indian Farmer",
            "Village Traditions Explained"
        ],
        "india_topics": [
            "भारतीय गांव की खूबसूरत सुबह",
            "गांव के बचपन की यादें",
            "किसान की मेहनत की कहानी",
            "गांव की पुरानी परंपराएं",
            "गांव का सादा जीवन"
        ]
    },
    "farming": {
        "name": "Farming and Agriculture",
        "usa_topics": [
            "How Indian Farmers Grow Crops",
            "Modern Farming Technology",
            "A Day on an Indian Farm",
            "Agriculture and Rural Innovation",
            "Traditional Farming Methods"
        ],
        "india_topics": [
            "खेती की आसान जानकारी",
            "भारतीय किसान की मेहनत",
            "आधुनिक खेती के तरीके",
            "खेतों में एक दिन",
            "कृषि में नई तकनीक"
        ]
    },
    "stories": {
        "name": "Stories and Education",
        "usa_topics": [
            "An Inspiring Story from Rural India",
            "A Lesson About Hard Work",
            "A Story About Family Values",
            "The Importance of Community",
            "A Simple Story with a Big Lesson"
        ],
        "india_topics": [
            "मेहनत की प्रेरणादायक कहानी",
            "परिवार के महत्व की कहानी",
            "बचपन की प्यारी यादें",
            "एक छोटी सी सीख",
            "गांव की दिल छू लेने वाली कहानी"
        ]
    }
}


def normalize_audience_market(market):
    market = str(market or "").strip().lower()

    if market not in AUDIENCE_MARKETS:
        raise ValueError("Market must be USA or India.")

    return AUDIENCE_MARKETS[market]


def get_audience_category(category):
    category = str(category or "").strip().lower()

    if category not in CONTENT_CATEGORIES:
        raise ValueError("Unsupported content category.")

    return CONTENT_CATEGORIES[category]


def get_audience_topics(market, category):
    market_info = normalize_audience_market(market)
    category_info = get_audience_category(category)

    topic_key = (
        "usa_topics"
        if market.lower() == "usa"
        else "india_topics"
    )

    return {
        "market": market_info["name"],
        "language": market_info["language"],
        "category": category_info["name"],
        "topics": category_info[topic_key]
    }


def build_calendar_video_item(
    day_number,
    topic,
    content_type,
    market_info,
    publish_date
):
    language = market_info["language"]

    if content_type == "shorts":
        script = build_short_video_script(
            topic=topic,
            language=language,
            style="curiosity",
            max_words=90
        )

        duration = "30-60 seconds"
        ratio = "9:16"
    else:
        script = build_long_script(
            topic=topic,
            language=language,
            duration_minutes=3,
            style="educational"
        )

        duration = "3 minutes"
        ratio = "16:9"

    seo = generate_seo_package(
        topic=topic,
        channel_name="",
        language=language
    )

    return {
        "day": day_number,
        "date": publish_date.isoformat(),
        "market": market_info["name"],
        "language": language,
        "content_type": content_type,
        "topic": topic,
        "title": seo["title"],
        "description": seo["description"],
        "hashtags": seo["hashtags"],
        "duration": duration,
        "aspect_ratio": ratio,
        "script": script,
        "status": "planned",
        "publishing_mode": "manual_approval_required"
    }


def generate_content_calendar(
    market="usa",
    category="ai_technology",
    days=30,
    start_date=None
):
    market_info = normalize_audience_market(market)
    category_info = get_audience_category(category)

    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 30

    days = max(1, min(days, 30))

    if start_date:
        try:
            start = date.fromisoformat(str(start_date))
        except ValueError:
            raise ValueError("Start date must use YYYY-MM-DD.")
    else:
        start = date.today()

    topic_key = (
        "usa_topics"
        if market.lower() == "usa"
        else "india_topics"
    )

    topics = category_info[topic_key]

    shorts_days = market_info["shorts_days"]
    long_days = market_info["long_video_days"]

    calendar = []

    for day_number in range(1, days + 1):
        current_date = start + timedelta(days=day_number - 1)

        if day_number % 7 in shorts_days:
            content_type = "shorts"
        elif day_number % 7 in long_days:
            content_type = "long_video"
        else:
            content_type = "community_post"

        topic = topics[(day_number - 1) % len(topics)]

        if content_type == "community_post":
            calendar.append({
                "day": day_number,
                "date": current_date.isoformat(),
                "market": market_info["name"],
                "content_type": "community_post",
                "topic": topic,
                "status": "planned",
                "publishing_mode": "manual_approval_required"
            })
        else:
            calendar.append(
                build_calendar_video_item(
                    day_number=day_number,
                    topic=topic,
                    content_type=content_type,
                    market_info=market_info,
                    publish_date=current_date
                )
            )

    return {
        "success": True,
        "market": market_info["name"],
        "category": category_info["name"],
        "language": market_info["language"],
        "start_date": start.isoformat(),
        "total_days": days,
        "calendar": calendar,
        "automatic_publishing": False
    }


def save_project_calendar(project_id, calendar_data):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if not isinstance(calendar_data, dict):
        raise ValueError("Calendar data must be an object.")

    calendar = calendar_data.get("calendar")

    if not isinstance(calendar, list):
        raise ValueError("Calendar must be a list.")

    if len(calendar) > 30:
        raise ValueError("Calendar cannot contain more than 30 days.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    metadata["content_calendar"] = calendar_data

    updated = update_project(
        project_id,
        {"metadata": metadata}
    )

    if not updated:
        raise ValueError("Could not save calendar.")

    return calendar_data


def get_project_calendar(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    return metadata.get("content_calendar", {})


@app.get("/api/audience/markets")
def api_audience_markets():
    return jsonify({
        "success": True,
        "markets": AUDIENCE_MARKETS
    })


@app.get("/api/audience/categories")
def api_audience_categories():
    return jsonify({
        "success": True,
        "categories": CONTENT_CATEGORIES
    })


@app.get("/api/audience/topics")
def api_audience_topics():
    market = request.args.get("market", "usa")
    category = request.args.get("category", "ai_technology")

    try:
        result = get_audience_topics(market, category)
        return jsonify({"success": True, **result})

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/calendar/generate")
@csrf_protected
def api_generate_content_calendar():
    data = request.get_json(silent=True) or {}

    try:
        result = generate_content_calendar(
            market=data.get("market", "usa"),
            category=data.get("category", "ai_technology"),
            days=data.get("days", 30),
            start_date=data.get("start_date")
        )

        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/projects/<project_id>/calendar")
@csrf_protected
def api_save_project_calendar(project_id):
    data = request.get_json(silent=True) or {}

    try:
        saved = save_project_calendar(project_id, data)

        return jsonify({
            "success": True,
            "calendar": saved
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/projects/<project_id>/calendar")
def api_get_project_calendar(project_id):
    try:
        return jsonify({
            "success": True,
            "calendar": get_project_calendar(project_id)
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.get("/api/calendar/status")
def api_calendar_status():
    return jsonify({
        "module": "USA and India Audience Planner",
        "calendar_max_days": 30,
        "markets": ["USA", "India"],
        "categories": list(CONTENT_CATEGORIES.keys()),
        "automatic_publishing": False,
        "manual_approval_required": True
    })


# END PART 11

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 12 OF 15
# MEDIA UPLOAD + BACKGROUND MUSIC STUDIO
# ============================================================

import mimetypes
from werkzeug.utils import secure_filename


MEDIA_ALLOWED_EXTENSIONS = {
    "mp4", "mov", "webm",
    "mp3", "wav", "m4a", "ogg",
    "jpg", "jpeg", "png", "webp"
}

MEDIA_TYPE_EXTENSIONS = {
    "video": {"mp4", "mov", "webm"},
    "audio": {"mp3", "wav", "m4a", "ogg"},
    "image": {"jpg", "jpeg", "png", "webp"}
}

MAX_MEDIA_UPLOAD_BYTES = 100 * 1024 * 1024


def get_media_extension(filename):
    return Path(str(filename)).suffix.lower().lstrip(".")


def validate_media_upload(file_storage):
    if not file_storage:
        raise ValueError("No file was provided.")

    original_name = secure_filename(
        file_storage.filename or ""
    )

    if not original_name:
        raise ValueError("Invalid filename.")

    extension = get_media_extension(original_name)

    if extension not in MEDIA_ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported media file type.")

    return original_name, extension


def get_project_media_folder(project_id, media_type):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if media_type not in MEDIA_TYPE_EXTENSIONS:
        raise ValueError("Invalid media type.")

    folder = UPLOAD_DIR / safe_filename(project_id) / media_type
    folder.mkdir(parents=True, exist_ok=True)

    return folder


def save_media_record(
    project_id,
    filename,
    media_type,
    stored_path,
    file_size,
    scene_id=None
):
    media_id = make_id()

    mime_type = mimetypes.guess_type(filename)[0]

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO media_files
            (
                id,
                project_id,
                scene_id,
                filename,
                media_type,
                file_path,
                file_size,
                mime_type,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                media_id,
                project_id,
                scene_id,
                filename,
                media_type,
                str(stored_path),
                int(file_size),
                mime_type,
                utc_now()
            )
        )

    return {
        "id": media_id,
        "project_id": project_id,
        "scene_id": scene_id,
        "filename": filename,
        "media_type": media_type,
        "file_path": str(stored_path),
        "file_size": int(file_size),
        "mime_type": mime_type
    }


def upload_project_media(
    project_id,
    file_storage,
    media_type,
    scene_id=None
):
    original_name, extension = validate_media_upload(file_storage)

    if extension not in MEDIA_TYPE_EXTENSIONS.get(media_type, set()):
        raise ValueError("File extension does not match media type.")

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if scene_id:
        scene = get_scene(scene_id)

        if not scene or scene.get("project_id") != project_id:
            raise ValueError("Scene does not belong to this project.")

    folder = get_project_media_folder(project_id, media_type)

    stored_name = f"{make_id()}_{original_name}"
    destination = folder / stored_name

    file_storage.save(str(destination))

    file_size = destination.stat().st_size

    if file_size <= 0:
        destination.unlink(missing_ok=True)
        raise ValueError("Uploaded file is empty.")

    if file_size > MAX_MEDIA_UPLOAD_BYTES:
        destination.unlink(missing_ok=True)
        raise ValueError("File exceeds the 100 MB upload limit.")

    record = save_media_record(
        project_id=project_id,
        filename=original_name,
        media_type=media_type,
        stored_path=destination,
        file_size=file_size,
        scene_id=scene_id
    )

    if scene_id:
        field_map = {
            "video": "video_path",
            "audio": "audio_path",
            "image": "image_path"
        }

        update_scene_media_path(
            scene_id,
            field_map[media_type],
            str(destination)
        )

    return record


def list_project_media(project_id, media_type=None):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    with get_db() as conn:
        if media_type:
            if media_type not in MEDIA_TYPE_EXTENSIONS:
                raise ValueError("Invalid media type.")

            rows = conn.execute(
                """
                SELECT *
                FROM media_files
                WHERE project_id = ?
                AND media_type = ?
                ORDER BY created_at DESC
                """,
                (project_id, media_type)
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT *
                FROM media_files
                WHERE project_id = ?
                ORDER BY created_at DESC
                """,
                (project_id,)
            ).fetchall()

    return [dict(row) for row in rows]


def get_project_media_record(media_id):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM media_files WHERE id = ?",
            (media_id,)
        ).fetchone()

    return dict(row) if row else None


def delete_project_media(media_id):
    record = get_project_media_record(media_id)

    if not record:
        raise ValueError("Media record not found.")

    file_path = Path(record["file_path"])

    with get_db() as conn:
        conn.execute(
            "DELETE FROM media_files WHERE id = ?",
            (media_id,)
        )

    if file_path.exists():
        file_path.unlink()

    return {
        "success": True,
        "deleted_media_id": media_id
    }


def get_background_music_folder(project_id):
    folder = get_project_media_folder(
        project_id,
        "audio"
    )

    music_folder = folder / "background_music"
    music_folder.mkdir(parents=True, exist_ok=True)

    return music_folder


def register_background_music(project_id, media_record):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if media_record.get("media_type") != "audio":
        raise ValueError("Background music must be an audio file.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    music_list = metadata.get("background_music", [])

    if not isinstance(music_list, list):
        music_list = []

    music_list.append({
        "media_id": media_record["id"],
        "filename": media_record["filename"],
        "file_path": media_record["file_path"],
        "enabled": True,
        "volume": 0.15
    })

    metadata["background_music"] = music_list

    update_project(
        project_id,
        {"metadata": metadata}
    )

    return music_list


def set_background_music_settings(
    project_id,
    media_id,
    enabled=True,
    volume=0.15
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    try:
        volume = float(volume)
    except (TypeError, ValueError):
        raise ValueError("Invalid music volume.")

    volume = max(0.0, min(volume, 1.0))

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    music_list = metadata.get("background_music", [])

    if not isinstance(music_list, list):
        music_list = []

    found = False

    for item in music_list:
        if item.get("media_id") == media_id:
            item["enabled"] = bool(enabled)
            item["volume"] = volume
            found = True

    if not found:
        raise ValueError("Background music record not found.")

    metadata["background_music"] = music_list

    update_project(
        project_id,
        {"metadata": metadata}
    )

    return music_list


def get_project_background_music(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    metadata = project.get("metadata", {})

    if not isinstance(metadata, dict):
        metadata = {}

    return metadata.get("background_music", [])


def media_storage_summary(project_id):
    records = list_project_media(project_id)

    summary = {
        "project_id": project_id,
        "total_files": len(records),
        "total_size_bytes": sum(
            int(item.get("file_size", 0))
            for item in records
        ),
        "video_count": 0,
        "audio_count": 0,
        "image_count": 0
    }

    for item in records:
        key = item.get("media_type") + "_count"

        if key in summary:
            summary[key] += 1

    return summary


@app.post("/api/projects/<project_id>/media/upload")
@csrf_protected
def api_upload_project_media(project_id):
    uploaded_file = request.files.get("file")
    media_type = request.form.get("media_type", "").lower()
    scene_id = request.form.get("scene_id") or None

    try:
        record = upload_project_media(
            project_id=project_id,
            file_storage=uploaded_file,
            media_type=media_type,
            scene_id=scene_id
        )

        return jsonify({
            "success": True,
            "media": record
        }), 201

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    except Exception:
        app.logger.exception("Media upload failed.")

        return jsonify({
            "error": "Media upload failed."
        }), 500


@app.get("/api/projects/<project_id>/media")
def api_list_project_media(project_id):
    media_type = request.args.get("type")

    try:
        records = list_project_media(
            project_id,
            media_type
        )

        return jsonify({
            "success": True,
            "media": records
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.delete("/api/media/<media_id>")
@csrf_protected
def api_delete_project_media(media_id):
    try:
        result = delete_project_media(media_id)
        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.post("/api/projects/<project_id>/background-music/register")
@csrf_protected
def api_register_background_music(project_id):
    data = request.get_json(silent=True) or {}
    media_id = data.get("media_id")

    try:
        record = get_project_media_record(media_id)

        if not record or record.get("project_id") != project_id:
            raise ValueError("Audio media record not found.")

        music = register_background_music(
            project_id,
            record
        )

        return jsonify({
            "success": True,
            "background_music": music
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.put("/api/projects/<project_id>/background-music/<media_id>")
@csrf_protected
def api_update_background_music(project_id, media_id):
    data = request.get_json(silent=True) or {}

    try:
        music = set_background_music_settings(
            project_id=project_id,
            media_id=media_id,
            enabled=data.get("enabled", True),
            volume=data.get("volume", 0.15)
        )

        return jsonify({
            "success": True,
            "background_music": music
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/projects/<project_id>/background-music")
def api_get_background_music(project_id):
    try:
        return jsonify({
            "success": True,
            "background_music": get_project_background_music(project_id)
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.get("/api/projects/<project_id>/media/summary")
def api_media_storage_summary(project_id):
    try:
        return jsonify({
            "success": True,
            "summary": media_storage_summary(project_id)
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.get("/api/media/status")
def api_media_status():
    return jsonify({
        "module": "Media Upload and Background Music",
        "allowed_extensions": sorted(MEDIA_ALLOWED_EXTENSIONS),
        "maximum_upload_bytes": MAX_MEDIA_UPLOAD_BYTES,
        "maximum_upload_mb": 100,
        "features": [
            "Project media uploads",
            "Scene media linking",
            "Media listing",
            "Media deletion",
            "Background music registration",
            "Background music volume settings"
        ]
    })


# END PART 12

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 13 OF 15
# VIDEO EDITOR + FFMPEG RENDER ENGINE
# ============================================================

import math

# ---------------- VIDEO EDITOR SETTINGS ----------------

VIDEO_FPS = 30
VIDEO_WIDTH = 1920
VIDEO_HEIGHT = 1080
VIDEO_RENDER_TIMEOUT = 900


def video_editor_status():
    ffmpeg_path = os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg")

    return {
        "success": True,
        "module": "Video Editor",
        "ffmpeg_available": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path or "",
        "supported_formats": ["mp4", "mov", "webm", "jpg", "jpeg", "png", "webp"],
        "output_format": "mp4",
        "max_scenes": 30,
        "music_mixing": True,
        "scene_audio": True
    }


# ---------------- SAFE MEDIA PATH ----------------

def get_safe_video_media_path(raw_path):
    if not raw_path:
        return None

    try:
        candidate = Path(str(raw_path)).expanduser().resolve()

        allowed_roots = [
            Path(AUDIO_DIR).resolve(),
            Path(VIDEO_DIR).resolve(),
            Path(IMAGE_DIR).resolve(),
            Path(UPLOAD_DIR).resolve(),
            Path(OUTPUT_DIR).resolve()
        ]

        allowed = False

        for root in allowed_roots:
            try:
                candidate.relative_to(root)
                allowed = True
                break
            except ValueError:
                continue

        if not allowed or not candidate.is_file():
            return None

        return candidate

    except Exception:
        return None


# ---------------- SCENE HELPERS ----------------

def get_video_scene_value(scene, *keys):
    for key in keys:
        value = scene.get(key)

        if value:
            return value

    return None


def get_video_scene_duration(scene):
    value = get_video_scene_value(
        scene,
        "duration",
        "duration_seconds",
        "scene_duration"
    )

    try:
        duration = float(value)
    except (TypeError, ValueError):
        duration = 5.0

    return max(2.0, min(duration, 120.0))


def get_video_dimensions(project):
    metadata = project.get("metadata", {})

    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except Exception:
            metadata = {}

    if not isinstance(metadata, dict):
        metadata = {}

    ratio = str(
        project.get("aspect_ratio")
        or metadata.get("aspect_ratio")
        or "16:9"
    ).strip()

    if ratio in ("9:16", "vertical", "portrait"):
        return 1080, 1920

    if ratio in ("1:1", "square"):
        return 1080, 1080

    return 1920, 1080


# ---------------- BACKGROUND MUSIC LOOKUP ----------------

def find_video_music_settings(project):
    metadata = project.get("metadata", {})

    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except Exception:
            metadata = {}

    if not isinstance(metadata, dict):
        metadata = {}

    candidates = [project, metadata]

    for parent in list(candidates):
        for key in ("background_music", "music_settings", "music"):
            value = parent.get(key)

            if isinstance(value, dict):
                candidates.append(value)

    music_path = None
    music_volume = 0.12

    for item in candidates:
        if not isinstance(item, dict):
            continue

        music_path = (
            item.get("background_music_path")
            or item.get("music_path")
            or item.get("file_path")
            or music_path
        )

        volume = (
            item.get("music_volume")
            or item.get("volume")
        )

        if volume is not None:
            try:
                music_volume = float(volume)
            except (TypeError, ValueError):
                pass

    music_volume = max(0.0, min(music_volume, 1.0))

    return music_path, music_volume


# ---------------- SCENE VIDEO CREATION ----------------

def create_video_scene_clip(
    scene,
    scene_index,
    work_folder,
    width,
    height,
    ffmpeg_path
):
    video_raw = get_video_scene_value(
        scene,
        "video_path",
        "video_file"
    )

    image_raw = get_video_scene_value(
        scene,
        "image_path",
        "image_file"
    )

    audio_raw = get_video_scene_value(
        scene,
        "audio_path",
        "audio_file"
    )

    video_path = get_safe_video_media_path(video_raw)
    image_path = get_safe_video_media_path(image_raw)
    audio_path = get_safe_video_media_path(audio_raw)

    # Prefer an uploaded video; otherwise use an image.
    visual_path = video_path or image_path

    if not visual_path:
        raise ValueError(
            "Scene " + str(scene_index + 1)
            + " में कोई valid video या image नहीं मिली।"
        )

    duration = get_video_scene_duration(scene)

    clip_path = work_folder / (
        "scene_" + str(scene_index + 1).zfill(2) + ".mp4"
    )

    command = [ffmpeg_path, "-y"]

    if video_path:
        command.extend([
            "-stream_loop", "-1",
            "-i", str(video_path)
        ])
    else:
        command.extend([
            "-loop", "1",
            "-framerate", str(VIDEO_FPS),
            "-t", str(duration),
            "-i", str(image_path)
        ])

    if audio_path:
        command.extend(["-i", str(audio_path)])
        audio_input_index = 1
    else:
        command.extend([
            "-f", "lavfi",
            "-t", str(duration),
            "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"
        ])
        audio_input_index = 1

    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        f"setsar=1,fps={VIDEO_FPS},"
        f"trim=duration={duration},setpts=PTS-STARTPTS"
    )

    audio_filter = (
        "aresample=44100,"
        "aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad,atrim=duration={duration},"
        "asetpts=PTS-STARTPTS"
    )

    command.extend([
        "-filter_complex",
        f"[0:v]{video_filter}[v];"
        f"[{audio_input_index}:a]{audio_filter}[a]",
        "-map", "[v]",
        "-map", "[a]",
        "-t", str(duration),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        str(clip_path)
    ])

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=VIDEO_RENDER_TIMEOUT,
        check=False
    )

    if result.returncode != 0 or not clip_path.is_file():
        error = (result.stderr or "Unknown FFmpeg error")[-1500:]
        raise RuntimeError(
            "Scene " + str(scene_index + 1)
            + " render नहीं हुआ: " + error
        )

    return clip_path


# ---------------- FINAL VIDEO ASSEMBLY ----------------

def render_project_video(project_id):
    project = get_project(project_id)

    if not project:
        return {
            "success": False,
            "error": "Project नहीं मिला।"
        }

    ffmpeg_path = (
        os.environ.get("FFMPEG_PATH")
        or shutil.which("ffmpeg")
    )

    if not ffmpeg_path:
        return {
            "success": False,
            "error": (
                "FFmpeg उपलब्ध नहीं है। Render environment में "
                "FFmpeg install/configure करना होगा।"
            )
        }

    scenes = get_project_scenes(project_id)

    if not scenes:
        return {
            "success": False,
            "error": "इस Project में कोई Scene नहीं है।"
        }

    scenes = sorted(
        scenes,
        key=lambda item: int(item.get("scene_number") or 0)
    )

    if len(scenes) > 30:
        return {
            "success": False,
            "error": "एक Project में अधिकतम 30 Scenes की अनुमति है।"
        }

    width, height = get_video_dimensions(project)

    project_output = Path(OUTPUT_DIR) / safe_filename(project_id)
    project_output.mkdir(parents=True, exist_ok=True)

    work_folder = (
        Path(TEMP_DIR)
        / ("render_" + safe_filename(project_id))
    )

    if work_folder.exists():
        shutil.rmtree(work_folder)

    work_folder.mkdir(parents=True, exist_ok=True)

    final_path = project_output / "final_video.mp4"

    try:
        # Create one normalized video clip per scene.
        clip_paths = []

        for index, scene in enumerate(scenes):
            clip = create_video_scene_clip(
                scene,
                index,
                work_folder,
                width,
                height,
                ffmpeg_path
            )
            clip_paths.append(clip)

        # Create FFmpeg concat list.
        concat_file = work_folder / "concat_list.txt"

        with open(concat_file, "w", encoding="utf-8") as file:
            for clip in clip_paths:
                escaped_path = str(clip.resolve()).replace("'", "'\\''")
                file.write("file '" + escaped_path + "'\n")

        combined_path = work_folder / "combined.mp4"

        concat_command = [
            ffmpeg_path,
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_file),
            "-c", "copy",
            "-movflags", "+faststart",
            str(combined_path)
        ]

        concat_result = subprocess.run(
            concat_command,
            capture_output=True,
            text=True,
            timeout=VIDEO_RENDER_TIMEOUT,
            check=False
        )

        if concat_result.returncode != 0 or not combined_path.is_file():
            raise RuntimeError(
                "Scenes जोड़ने में समस्या: "
                + (concat_result.stderr or "FFmpeg error")[-1500:]
            )

        # Add optional background music.
        music_raw, music_volume = find_video_music_settings(project)
        music_path = get_safe_video_media_path(music_raw)

        if music_path and music_volume > 0:
            music_command = [
                ffmpeg_path,
                "-y",
                "-i", str(combined_path),
                "-stream_loop", "-1",
                "-i", str(music_path),
                "-filter_complex",
                (
                    "[1:a]volume=" + str(music_volume) + "[music];"
                    "[0:a][music]amix=inputs=2:duration=first:"
                    "dropout_transition=2[a]"
                ),
                "-map", "0:v",
                "-map", "[a]",
                "-c:v", "copy",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                str(final_path)
            ]

            music_result = subprocess.run(
                music_command,
                capture_output=True,
                text=True,
                timeout=VIDEO_RENDER_TIMEOUT,
                check=False
            )

            if music_result.returncode != 0 or not final_path.is_file():
                raise RuntimeError(
                    "Background music मिक्स नहीं हुआ: "
                    + (music_result.stderr or "FFmpeg error")[-1500:]
                )

        else:
            shutil.copy2(combined_path, final_path)

        if not final_path.is_file() or final_path.stat().st_size <= 0:
            raise RuntimeError("Final MP4 फाइल तैयार नहीं हुई।")

        return {
            "success": True,
            "message": "Final video तैयार है।",
            "project_id": project_id,
            "filename": "final_video.mp4",
            "format": "mp4",
            "size_bytes": final_path.stat().st_size,
            "scene_count": len(scenes),
            "resolution": str(width) + "x" + str(height),
            "music_added": bool(music_path and music_volume > 0)
        }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": "Video rendering में समय सीमा पूरी हो गई।"
        }

    except Exception as exc:
        app.logger.exception("Video rendering failed")
        return {
            "success": False,
            "error": str(exc)
        }

    finally:
        # Temporary scene clips are not needed after rendering.
        try:
            if work_folder.exists():
                shutil.rmtree(work_folder)
        except Exception:
            app.logger.warning("Temporary render folder cleanup failed")


# ---------------- VIDEO EDITOR API ----------------

@app.route("/api/video/editor/status", methods=["GET"])
def api_video_editor_status():
    return jsonify(video_editor_status())


@app.route(
    "/api/projects/<project_id>/video/render",
    methods=["POST"]
)
def api_render_project_video(project_id):
    if not get_project(project_id):
        return jsonify({
            "success": False,
            "error": "Project नहीं मिला।"
        }), 404

    result = render_project_video(project_id)

    if not result.get("success"):
        return jsonify(result), 400

    return jsonify(result), 200


# ============================================================
# END OF PART 13
# PART 14: FINAL VIDEO DOWNLOAD + PROJECT BACKUP
# ============================================================

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 14 OF 15
# FINAL VIDEO DOWNLOAD + PROJECT BACKUP
# ============================================================

from flask import send_file
from werkzeug.utils import secure_filename


# ---------------- BACKUP SETTINGS ----------------

BACKUP_VERSION = 1
MAX_BACKUP_UPLOAD_BYTES = 100 * 1024 * 1024


def get_project_output_video(project_id):
    safe_id = safe_filename(project_id)

    if not safe_id or safe_id != project_id:
        return None

    output_path = (
        Path(OUTPUT_DIR)
        / safe_id
        / "final_video.mp4"
    ).resolve()

    output_root = Path(OUTPUT_DIR).resolve()

    try:
        output_path.relative_to(output_root)
    except ValueError:
        return None

    if not output_path.is_file():
        return None

    return output_path


# ---------------- FINAL VIDEO DOWNLOAD ----------------

def get_final_video_information(project_id):
    video_path = get_project_output_video(project_id)

    if not video_path:
        return {
            "success": False,
            "error": "Final MP4 अभी उपलब्ध नहीं है। पहले Video Render करें।"
        }

    return {
        "success": True,
        "filename": "final_video.mp4",
        "size_bytes": video_path.stat().st_size,
        "format": "mp4"
    }


@app.route(
    "/api/projects/<project_id>/video/download",
    methods=["GET"]
)
def api_download_final_video(project_id):
    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project नहीं मिला।"
        }), 404

    video_path = get_project_output_video(project_id)

    if not video_path:
        return jsonify({
            "success": False,
            "error": "Final MP4 उपलब्ध नहीं है। पहले Video Render करें।"
        }), 404

    return send_file(
        str(video_path),
        mimetype="video/mp4",
        as_attachment=True,
        download_name="final_video.mp4",
        conditional=True
    )


@app.route(
    "/api/projects/<project_id>/video/info",
    methods=["GET"]
)
def api_final_video_info(project_id):
    if not get_project(project_id):
        return jsonify({
            "success": False,
            "error": "Project नहीं मिला।"
        }), 404

    result = get_final_video_information(project_id)

    if not result.get("success"):
        return jsonify(result), 404

    return jsonify(result)


# ---------------- BACKUP DATA BUILDER ----------------

def build_downloadable_backup_data(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project नहीं मिला।")

    scenes = get_project_scenes(project_id)

    return {
        "backup_version": BACKUP_VERSION,
        "app_name": "Village AI Video Studio PRO",
        "exported_at": utc_now(),
        "project": project,
        "scenes": scenes
    }


# ---------------- BACKUP FILE CREATOR ----------------

def create_downloadable_project_backup(project_id):
    project = get_project(project_id)

    if not project:
        return {
            "success": False,
            "error": "Project नहीं मिला।"
        }

    safe_id = safe_filename(project_id)

    backup_folder = (
        Path(BACKUP_DIR) / safe_id
    )
    backup_folder.mkdir(parents=True, exist_ok=True)

    backup_path = (
        backup_folder / (safe_id + "_backup.zip")
    )

    try:
        backup_data = build_downloadable_backup_data(project_id)

        manifest_path = backup_folder / "project_backup.json"

        with open(
            manifest_path,
            "w",
            encoding="utf-8"
        ) as file:
            json.dump(
                backup_data,
                file,
                ensure_ascii=False,
                indent=2,
                default=str
            )

        included_files = []
        missing_files = []

        # Collect scene media using only safe local paths.
        for scene in backup_data.get("scenes", []):
            for field in (
                "video_path",
                "image_path",
                "audio_path"
            ):
                raw_path = scene.get(field)

                if not raw_path:
                    continue

                media_path = get_safe_video_media_path(raw_path)

                if not media_path:
                    missing_files.append(str(field))
                    continue

                included_files.append(media_path)

        # Include the final MP4 if it exists.
        final_video = get_project_output_video(project_id)

        if final_video:
            included_files.append(final_video)

        # Remove duplicate file paths.
        unique_files = list({
            str(path.resolve()): path
            for path in included_files
        }.values())

        with zipfile.ZipFile(
            backup_path,
            "w",
            compression=zipfile.ZIP_DEFLATED
        ) as archive:

            archive.write(
                manifest_path,
                arcname="project_backup.json"
            )

            for index, media_path in enumerate(unique_files):
                archive_name = (
                    "media/"
                    + str(index + 1).zfill(3)
                    + "_"
                    + secure_filename(media_path.name)
                )

                archive.write(
                    media_path,
                    arcname=archive_name
                )

        return {
            "success": True,
            "filename": backup_path.name,
            "size_bytes": backup_path.stat().st_size,
            "media_files_included": len(unique_files),
            "missing_media_count": len(missing_files)
        }

    except Exception as exc:
        app.logger.exception("Project backup creation failed")

        return {
            "success": False,
            "error": str(exc)
        }


# ---------------- BACKUP DOWNLOAD API ----------------

@app.route(
    "/api/projects/<project_id>/backup",
    methods=["POST"]
)
def api_create_project_backup(project_id):
    result = create_downloadable_project_backup(project_id)

    if not result.get("success"):
        return jsonify(result), 400

    return jsonify({
        "success": True,
        "message": "Project backup तैयार है।",
        "filename": result["filename"],
        "size_bytes": result["size_bytes"],
        "media_files_included": result["media_files_included"],
        "missing_media_count": result["missing_media_count"],
        "download_url": (
            "/api/projects/"
            + project_id
            + "/backup/download"
        )
    })


@app.route(
    "/api/projects/<project_id>/backup/download",
    methods=["GET"]
)
def api_download_project_backup(project_id):
    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project नहीं मिला।"
        }), 404

    safe_id = safe_filename(project_id)

    backup_path = (
        Path(BACKUP_DIR)
        / safe_id
        / (safe_id + "_backup.zip")
    ).resolve()

    backup_root = Path(BACKUP_DIR).resolve()

    try:
        backup_path.relative_to(backup_root)
    except ValueError:
        return jsonify({
            "success": False,
            "error": "Invalid backup path।"
        }), 400

    if not backup_path.is_file():
        return jsonify({
            "success": False,
            "error": "पहले Project Backup बनाएँ।"
        }), 404

    return send_file(
        str(backup_path),
        mimetype="application/zip",
        as_attachment=True,
        download_name=safe_id + "_backup.zip"
    )


# ---------------- BACKUP RESTORE API ----------------

@app.route(
    "/api/projects/backup/restore",
    methods=["POST"]
)
def api_restore_project_backup():
    if not request.is_json:
        return jsonify({
            "success": False,
            "error": "JSON backup data भेजें।"
        }), 400

    backup_data = request.get_json(silent=True)

    if not isinstance(backup_data, dict):
        return jsonify({
            "success": False,
            "error": "Invalid backup data।"
        }), 400

    if backup_data.get("backup_version") != BACKUP_VERSION:
        return jsonify({
            "success": False,
            "error": "Backup version supported नहीं है।"
        }), 400

    if not isinstance(backup_data.get("project"), dict):
        return jsonify({
            "success": False,
            "error": "Backup में project data नहीं है।"
        }), 400

    if not isinstance(backup_data.get("scenes"), list):
        return jsonify({
            "success": False,
            "error": "Backup में scenes की जानकारी सही नहीं है।"
        }), 400

    if len(backup_data["scenes"]) > 30:
        return jsonify({
            "success": False,
            "error": "Backup में 30 से अधिक scenes हैं।"
        }), 400

    try:
        # Existing Part 2 restore helper restores project metadata
        # and scene records. Media files are not reconstructed here.
        restored = restore_project_backup(backup_data)

        return jsonify({
            "success": True,
            "message": (
                "Project metadata restore हो गया। "
                "Media files को अलग से upload करना पड़ सकता है।"
            ),
            "result": restored
        })

    except Exception as exc:
        app.logger.exception("Project restore failed")

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400


# ---------------- BACKUP STATUS ----------------

@app.route(
    "/api/backup/status",
    methods=["GET"]
)
def api_backup_status():
    return jsonify({
        "success": True,
        "backup_format": "ZIP + JSON",
        "backup_version": BACKUP_VERSION,
        "includes_project_data": True,
        "includes_scene_data": True,
        "includes_available_scene_media": True,
        "includes_final_mp4_when_available": True,
        "restore_media_automatically": False
    })


# ============================================================
# END OF PART 14
# PART 15: MOBILE DASHBOARD + FINAL CHECKS
# ============================================================

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 15 OF 15
# MOBILE DASHBOARD + SYSTEM CHECKS
# ============================================================

from flask import render_template_string


# ---------------- FINAL APP CONFIGURATION ----------------

app.config["MAX_CONTENT_LENGTH"] = MAX_MEDIA_UPLOAD_BYTES

app.config["JSON_AS_ASCII"] = False


# ---------------- SYSTEM STATUS ----------------

def get_complete_system_status():
    ffmpeg_status = video_editor_status()

    return {
        "success": True,
        "app_name": "Village AI Video Studio PRO",
        "app_version": "1.0",
        "database": "configured",
        "project_generator": True,
        "village_studio": True,
        "script_studio": True,
        "scene_organizer": True,
        "voice_studio": True,
        "seo_studio": True,
        "thumbnail_prompts": True,
        "shorts_studio": True,
        "audience_planner": True,
        "media_upload": True,
        "video_editor": True,
        "backup_system": True,
        "ffmpeg_available": ffmpeg_status.get("ffmpeg_available", False),
        "text_provider": os.environ.get("TEXT_PROVIDER", "template"),
"image_provider": os.environ.get("IMAGE_PROVIDER", "not_configured"),
"video_provider": os.environ.get("VIDEO_PROVIDER", "not_configured"),
"music_provider": os.environ.get("MUSIC_PROVIDER", "not_configured"),
    }


@app.route("/api/system/status", methods=["GET"])
def api_complete_system_status():
    return jsonify(get_complete_system_status())


@app.route("/api/system/check", methods=["GET"])
def api_system_check():
    checks = get_complete_system_status()

    checks["checks"] = {
        "database": True,
        "ffmpeg": checks["ffmpeg_available"],
        "voice_package": True,
        "project_folder": Path(DATA_DIR).exists(),
        "output_folder": Path(OUTPUT_DIR).exists(),
        "backup_folder": Path(BACKUP_DIR).exists()
    }

    checks["ready_for_video_render"] = bool(
        checks["checks"]["database"]
        and checks["checks"]["ffmpeg"]
        and checks["checks"]["output_folder"]
    )

    return jsonify(checks)


# ---------------- MOBILE DASHBOARD HTML ----------------

MOBILE_DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#101827">
<title>Village AI Video Studio PRO</title>

<style>
* {
    box-sizing: border-box;
}

body {
    margin: 0;
    padding: 14px;
    background: #101827;
    color: #f8fafc;
    font-family: Arial, sans-serif;
}

.container {
    max-width: 850px;
    margin: auto;
}

.header {
    padding: 20px 15px;
    background: #1d2b42;
    border-radius: 16px;
    margin-bottom: 15px;
}

h1 {
    font-size: 23px;
    margin: 0 0 8px;
}

.subtitle {
    color: #cbd5e1;
    font-size: 13px;
}

.card {
    background: #1d2b42;
    border: 1px solid #34445e;
    padding: 16px;
    border-radius: 14px;
    margin-bottom: 14px;
}

h2 {
    font-size: 17px;
    margin-top: 0;
}

label {
    display: block;
    margin: 12px 0 6px;
    font-size: 13px;
    color: #dbeafe;
}

input, select, textarea {
    width: 100%;
    padding: 12px;
    border-radius: 9px;
    border: 1px solid #64748b;
    background: #0f172a;
    color: white;
    font-size: 15px;
}

textarea {
    min-height: 90px;
    resize: vertical;
}

button, .download-link {
    display: block;
    width: 100%;
    padding: 13px;
    border: 0;
    border-radius: 9px;
    background: #2563eb;
    color: white;
    font-size: 15px;
    font-weight: bold;
    text-align: center;
    text-decoration: none;
    margin-top: 12px;
    cursor: pointer;
}

button.secondary {
    background: #475569;
}

button.green {
    background: #15803d;
}

button:disabled {
    opacity: .55;
    cursor: wait;
}

.status {
    padding: 12px;
    border-radius: 9px;
    background: #0f172a;
    margin-top: 12px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 13px;
}

.small {
    color: #cbd5e1;
    font-size: 12px;
    line-height: 1.5;
}

.grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 9px;
}

.stat {
    padding: 12px;
    background: #0f172a;
    border-radius: 10px;
    font-size: 13px;
}

@media(max-width: 420px) {
    .grid {
        grid-template-columns: 1fr;
    }
}
</style>
</head>

<body>
<div class="container">

<div class="header">
    <h1>Village AI Video Studio PRO</h1>
    <div class="subtitle">
        Script • Scenes • Voice • SEO • Video • Export
    </div>
</div>

<div class="card">
    <h2>System Status</h2>
    <div class="grid">
        <div class="stat" id="serverStatus">Server: Checking...</div>
        <div class="stat" id="ffmpegStatus">FFmpeg: Checking...</div>
    </div>
    <button class="secondary" onclick="checkSystem()">
        Refresh System Status
    </button>
    <div class="status" id="systemResult">
        Checking system...
    </div>
</div>

<div class="card">
    <h2>Create New Project</h2>

    <label>Channel Name</label>
    <input id="channelName" placeholder="Your YouTube Channel Name">

    <label>Video Topic</label>
    <textarea id="videoTopic"
        placeholder="Enter your video topic"></textarea>

    <label>Language</label>
    <select id="language">
        <option value="Hindi">Hindi</option>
        <option value="English">English</option>
    </select>

    <label>Video Duration</label>
    <select id="duration">
        <option value="1">1 Minute</option>
        <option value="3">3 Minutes</option>
        <option value="5" selected>5 Minutes</option>
        <option value="10">10 Minutes</option>
    </select>

    <label>Voice</label>
    <select id="voice">
        <option value="hi-IN-MadhurNeural">Hindi Male</option>
        <option value="hi-IN-SwaraNeural">Hindi Female</option>
        <option value="en-US-GuyNeural">English Male</option>
        <option value="en-US-JennyNeural">English Female</option>
    </select>

    <label>Video Ratio</label>
    <select id="ratio">
        <option value="16:9">YouTube Landscape 16:9</option>
        <option value="9:16">Shorts Vertical 9:16</option>
        <option value="1:1">Square 1:1</option>
    </select>

    <button onclick="createNewProject()" id="createButton">
        Create Project
    </button>

    <div class="status" id="createResult">
        Enter your topic to create a project.
    </div>
</div>

<div class="card">
    <h2>My Projects</h2>
    <button class="secondary" onclick="loadProjects()">
        Refresh Projects
    </button>
    <div class="status" id="projectsResult">
        Load your saved projects.
    </div>
</div>

<div class="card">
    <h2>Final Video Studio</h2>

    <label>Project ID</label>
    <input id="activeProjectId" placeholder="Paste your Project ID">

    <button onclick="renderVideo()" id="renderButton">
        Render Final MP4
    </button>

    <button class="green" onclick="downloadVideo()">
        Download Final Video
    </button>

    <button class="secondary" onclick="createBackup()">
        Create Project Backup
    </button>

    <div class="status" id="videoResult">
        Select a Project ID to continue.
    </div>

    <a id="videoDownloadLink"
       class="download-link"
       style="display:none"
       href="#">
       Download MP4
    </a>

    <a id="backupDownloadLink"
       class="download-link"
       style="display:none"
       href="#">
       Download Project Backup ZIP
    </a>
</div>

<div class="card">
    <h2>Publishing Control</h2>
    <p class="small">
        This studio does not automatically publish or upload videos.
        Review your final video and upload it manually when you choose.
    </p>
</div>

<div class="card">
    <div class="small">
        Village AI Video Studio PRO<br>
        Mobile Dashboard • Manual Publishing Control
    </div>
</div>

</div>

<script>
async function apiRequest(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...(options.headers || {})
        }
    });

    let data;

    try {
        data = await response.json();
    } catch (error) {
        throw new Error("Server ने valid JSON response नहीं दिया।");
    }

    if (!response.ok) {
        throw new Error(data.error || "Request failed.");
    }

    return data;
}


function showResult(elementId, value) {
    document.getElementById(elementId).textContent =
        typeof value === "string"
        ? value
        : JSON.stringify(value, null, 2);
}


async function checkSystem() {
    showResult("systemResult", "Checking...");

    try {
        const data = await apiRequest("/api/system/check");

        document.getElementById("serverStatus").textContent =
            "Server: Online";

        document.getElementById("ffmpegStatus").textContent =
            "FFmpeg: " +
            (data.ffmpeg_available ? "Available" : "Not Available");

        showResult("systemResult", data);

    } catch (error) {
        document.getElementById("serverStatus").textContent =
            "Server: Error";

        showResult("systemResult", error.message);
    }
}


async function createNewProject() {
    const button = document.getElementById("createButton");

    const channel = document.getElementById("channelName").value.trim();
    const topic = document.getElementById("videoTopic").value.trim();

    if (!topic) {
        showResult("createResult", "पहले Video Topic लिखें।");
        return;
    }

    button.disabled = true;
    showResult("createResult", "Creating project...");

    try {
        const payload = {
            channel_name: channel,
            topic: topic,
            title: topic,
            language: document.getElementById("language").value,
            duration: Number(document.getElementById("duration").value),
            voice: document.getElementById("voice").value,
            aspect_ratio: document.getElementById("ratio").value
        };

        const data = await apiRequest("/api/projects", {
            method: "POST",
            body: JSON.stringify(payload)
        });

        const project = data.project || data.data || data;

        const projectId =
            project.id ||
            project.project_id ||
            data.project_id;

        if (projectId) {
            document.getElementById("activeProjectId").value =
                projectId;

            showResult(
                "createResult",
                "Project created successfully.\nProject ID: " + projectId
            );
        } else {
            showResult("createResult", data);
        }

        loadProjects();

    } catch (error) {
        showResult("createResult", error.message);
    } finally {
        button.disabled = false;
    }
}


async function loadProjects() {
    showResult("projectsResult", "Loading projects...");

    try {
        const data = await apiRequest("/api/projects");

        const projects = Array.isArray(data)
            ? data
            : (data.projects || data.data || []);

        if (!projects.length) {
            showResult("projectsResult", "No projects found.");
            return;
        }

        const lines = projects.map(project => {
            const id = project.id || project.project_id || "No ID";
            const title = project.title || project.topic || "Untitled";

            return title + "\nProject ID: " + id;
        });

        showResult("projectsResult", lines.join("\n\n"));

    } catch (error) {
        showResult("projectsResult", error.message);
    }
}


function getActiveProjectId() {
    return document.getElementById("activeProjectId").value.trim();
}


async function renderVideo() {
    const projectId = getActiveProjectId();

    if (!projectId) {
        showResult("videoResult", "Project ID डालें।");
        return;
    }

    const button = document.getElementById("renderButton");
    button.disabled = true;

    showResult(
        "videoResult",
        "Rendering started. इसमें समय लग सकता है..."
    );

    document.getElementById("videoDownloadLink").style.display = "none";

    try {
        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(projectId) + "/video/render",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        showResult("videoResult", data);

        if (data.success) {
            const link = document.getElementById("videoDownloadLink");

            link.href =
                "/api/projects/" +
                encodeURIComponent(projectId) +
                "/video/download";

            link.style.display = "block";
        }

    } catch (error) {
        showResult("videoResult", error.message);
    } finally {
        button.disabled = false;
    }
}


function downloadVideo() {
    const projectId = getActiveProjectId();

    if (!projectId) {
        showResult("videoResult", "Project ID डालें।");
        return;
    }

    window.location.href =
        "/api/projects/" +
        encodeURIComponent(projectId) +
        "/video/download";
}


async function createBackup() {
    const projectId = getActiveProjectId();

    if (!projectId) {
        showResult("videoResult", "Project ID डालें।");
        return;
    }

    showResult("videoResult", "Creating backup...");

    try {
        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(projectId) + "/backup",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        showResult("videoResult", data);

        if (data.success) {
            const link = document.getElementById("backupDownloadLink");

            link.href =
                "/api/projects/" +
                encodeURIComponent(projectId) +
                "/backup/download";

            link.style.display = "block";
        }

    } catch (error) {
        showResult("videoResult", error.message);
    }
}


checkSystem();
</script>

</body>
</html>
"""


@app.route("/", methods=["GET"])
def village_ai_studio_home():
    return render_template_string(MOBILE_DASHBOARD_HTML)


@app.route("/studio", methods=["GET"])
def village_ai_studio_dashboard():
    return render_template_string(MOBILE_DASHBOARD_HTML)


# ---------------- UPLOAD ERROR HANDLER ----------------

@app.errorhandler(413)
def handle_upload_too_large(error):
    return jsonify({
        "success": False,
        "error": (
            "Upload file बहुत बड़ी है। "
            "Maximum configured upload size 100 MB है।"
        )
    }), 413


# ---------------- GENERAL SERVER ERROR HANDLER ----------------

@app.errorhandler(500)
def handle_internal_server_error(error):
    app.logger.exception("Internal server error")

    return jsonify({
        "success": False,
        "error": "Server में समस्या आई। Render logs जाँचें।"
    }), 500


# ---------------- FINAL DATABASE INITIALIZATION ----------------

try:
    init_database()
    app.logger.info("Village AI Video Studio PRO initialized.")
except Exception:
    app.logger.exception("Database initialization failed")
    raise


# ============================================================
# END OF PART 15 OF 15
# ============================================================
