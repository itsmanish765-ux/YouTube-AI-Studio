
# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 1 OF 25
# BASE SETUP + DATABASE + SECURITY + COMMON HELPERS
# ============================================================
# IMPORTANT:
# Paste Part 1 first.
# Parts 2 to 25 will be pasted BELOW this code.
# All parts belong in the SAME app.py file.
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
import tempfile
import asyncio

from pathlib import Path
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from functools import wraps

from flask import (
    Flask,
    request,
    jsonify,
    render_template_string,
    send_file,
    send_from_directory,
    session,
    abort
)

from werkzeug.utils import secure_filename

# ============================================================
# 1. APPLICATION CONFIGURATION
# ============================================================

APP_NAME = "YouTube AI Studio PRO"
APP_VERSION = "4.0.0"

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

DATABASE_PATH = DATA_DIR / "youtube_ai_studio.db"

MAX_CONTENT_LENGTH = 100 * 1024 * 1024
MAX_SCRIPT_LENGTH = 200000
MAX_TOPIC_LENGTH = 2000
MAX_SCENES_PER_PROJECT = 60
MAX_BACKUP_UPLOAD_BYTES = 100 * 1024 * 1024

ALLOWED_LANGUAGES = ("Hindi", "English")
ALLOWED_DURATIONS = (1, 3, 5, 10)
ALLOWED_ASPECT_RATIOS = ("16:9", "9:16", "1:1")

ALLOWED_VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".m4v", ".webm", ".mkv"
}

ALLOWED_IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp"
}

# ============================================================
# 2. FLASK APPLICATION
# ============================================================

app = Flask(__name__)

SECRET_KEY = os.environ.get("SECRET_KEY")

if not SECRET_KEY:
    SECRET_KEY = secrets.token_hex(32)

app.config.update(
    SECRET_KEY=SECRET_KEY,
    MAX_CONTENT_LENGTH=MAX_CONTENT_LENGTH,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(
        os.environ.get("COOKIE_SECURE", "1") == "1"
    ),
    JSON_SORT_KEYS=False,
    JSON_AS_ASCII=False,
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
    return datetime.now(timezone.utc).isoformat()


def make_id(length=32):
    return uuid.uuid4().hex[:length]


def clean_text(value, max_length=5000):
    if value is None:
        return ""

    value = str(value)
    value = value.replace("\x00", "")
    value = value.strip()

    return value[:max_length]


def safe_filename(value, default="file"):
    value = clean_text(value, 150)
    value = re.sub(
        r"[^a-zA-Z0-9._-]+",
        "_",
        value
    )
    value = value.strip("._-")

    return value or default


def safe_json_loads(value, default=None):
    if default is None:
        default = {}

    try:
        if not value:
            return default

        result = json.loads(value)

        return result

    except (ValueError, TypeError):
        return default


def json_text(value):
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
    language = clean_text(language, 30).title()
    gender = clean_text(gender, 30).title()

    if language not in VOICE_OPTIONS:
        language = DEFAULT_LANGUAGE

    if gender not in VOICE_OPTIONS[language]:
        gender = DEFAULT_GENDER

    return VOICE_OPTIONS[language][gender]["voice_id"]


def make_project_folder(project_id):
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
                    ON DELETE CASCADE,
                UNIQUE(project_id, scene_number)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS media_files (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                scene_id TEXT DEFAULT '',
                media_type TEXT DEFAULT '',
                file_name TEXT DEFAULT '',
                file_path TEXT DEFAULT '',
                mime_type TEXT DEFAULT '',
                file_size INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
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
            CREATE TABLE IF NOT EXISTS privacy_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT DEFAULT '',
                message TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT DEFAULT '',
                title TEXT DEFAULT '',
                content TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_projects_created
            ON projects(created_at)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_scenes_project
            ON scenes(project_id, scene_number)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_media_project
            ON media_files(project_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_project
            ON agent_tasks(project_id)
        """)


# Create database when application starts.
init_database()

# ============================================================
# 9. REQUEST JSON HELPERS
# ============================================================

def get_request_json():
    """
    Read only the JSON body sent by the current request.
    Never use health/status output as a topic fallback.
    """

    if not request.is_json:
        return {}

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {}

    return data


def get_topic(data):
    """
    Extract topic only from explicit topic fields.
    This prevents system-status JSON from becoming a video topic.
    """

    if not isinstance(data, dict):
        return ""

    topic = data.get("topic")

    if topic is None:
        topic = data.get("video_topic")

    if topic is None:
        topic = data.get("videoTopic")

    topic = clean_text(topic, MAX_TOPIC_LENGTH)

    return topic


def get_channel_name(data):
    if not isinstance(data, dict):
        return ""

    return clean_text(
        data.get("channel_name")
        or data.get("channel")
        or data.get("channelName")
        or "",
        200
    )


def normalize_language(value):
    value = clean_text(value, 30).title()

    if value not in ALLOWED_LANGUAGES:
        return DEFAULT_LANGUAGE

    return value


def normalize_duration(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = 1

    if value not in ALLOWED_DURATIONS:
        value = 1

    return value


def normalize_aspect_ratio(value):
    value = clean_text(value, 10)

    if value not in ALLOWED_ASPECT_RATIOS:
        return "16:9"

    return value


# ============================================================
# 10. CSRF SECURITY
# ============================================================

def get_csrf_token():
    token = session.get("csrf_token")

    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token

    return token


def csrf_protected(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if request.method in ("GET", "HEAD", "OPTIONS"):
            return function(*args, **kwargs)

        expected = session.get("csrf_token", "")
        received = request.headers.get("X-CSRF-Token", "")

        if not expected or not received:
            return jsonify({
                "success": False,
                "error": "Security token missing. Refresh the dashboard."
            }), 403

        if not secrets.compare_digest(expected, received):
            return jsonify({
                "success": False,
                "error": "Invalid security token. Refresh the dashboard."
            }), 403

        return function(*args, **kwargs)

    return wrapper


@app.get("/api/csrf-token")
def api_csrf_token():
    return jsonify({
        "success": True,
        "csrf_token": get_csrf_token()
    })


# ============================================================
# END OF PART 1 OF 25
# NEXT: PART 2 - PROJECT DATABASE OPERATIONS
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 2 OF 25 - PROJECT DATABASE OPERATIONS
# ============================================================

def row_to_dict(row):
    """Convert SQLite row into a normal dictionary."""
    if row is None:
        return None

    try:
        return dict(row)
    except (TypeError, ValueError):
        return None


def get_project(project_id):
    """Get one project by its ID."""
    project_id = clean_text(project_id, 100)

    if not project_id:
        return None

    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        return row_to_dict(row)
    finally:
        conn.close()


def get_project_scenes(project_id):
    """Get all scenes belonging to a project."""
    project_id = clean_text(project_id, 100)

    if not project_id:
        return []

    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,)
        ).fetchall()

        return [row_to_dict(row) for row in rows]
    finally:
        conn.close()


def get_project_media(project_id):
    """Get all media records for a project."""
    project_id = clean_text(project_id, 100)

    if not project_id:
        return []

    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM media_files
            WHERE project_id = ?
            ORDER BY created_at ASC
            """,
            (project_id,)
        ).fetchall()

        return [row_to_dict(row) for row in rows]
    finally:
        conn.close()


def list_projects(limit=100, offset=0):
    """Return projects, newest first."""
    try:
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
    except (TypeError, ValueError):
        limit = 100
        offset = 0

    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM projects
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset)
        ).fetchall()

        return [row_to_dict(row) for row in rows]
    finally:
        conn.close()


def count_projects():
    """Count all saved projects."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS total FROM projects"
        ).fetchone()

        return int(row["total"]) if row else 0
    finally:
        conn.close()


def create_project_record(data):
    """Create a project database record."""

    if not isinstance(data, dict):
        raise ValueError("Project data must be an object.")

    topic = get_topic(data)

    if not topic:
        raise ValueError("Please enter a valid video topic.")

    project_id = make_id()

    channel_name = get_channel_name(data)
    language = normalize_language(data.get("language", "English"))
    duration = normalize_duration(data.get("duration", 3))
    aspect_ratio = normalize_aspect_ratio(
        data.get("aspect_ratio", data.get("aspectRatio", "16:9"))
    )

    voice_gender = clean_text(
        data.get("voice_gender", data.get("voiceGender", "male")),
        30
    ).lower()

    if voice_gender not in ("male", "female"):
        voice_gender = "male"

    voice_id = get_voice_id(language, voice_gender)

    title = clean_text(
        data.get("title") or topic[:120],
        200
    )

    audience = clean_text(
        data.get("audience", "General"),
        100
    )

    studio_mode = clean_text(
        data.get("studio_mode", "standard"),
        50
    )

    metadata = {
        "source": "YouTube AI Studio PRO",
        "generator": "template_fallback",
        "created_by": "project_generator"
    }

    now = utc_now()

    conn = get_db()

    try:
        conn.execute(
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
                "created",
                "",
                json_text(metadata),
                now,
                now
            )
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return get_project(project_id)


def update_project_record(project_id, updates):
    """Update allowed project fields safely."""

    project_id = clean_text(project_id, 100)

    if not project_id:
        raise ValueError("Invalid project ID.")

    if not isinstance(updates, dict):
        raise ValueError("Update data must be an object.")

    allowed_fields = {
        "channel_name",
        "title",
        "topic",
        "language",
        "voice_gender",
        "voice_id",
        "duration",
        "aspect_ratio",
        "audience",
        "studio_mode",
        "status",
        "script",
        "metadata_json"
    }

    clean_updates = {}

    for field, value in updates.items():
        if field not in allowed_fields:
            continue

        if field == "topic":
            value = clean_text(value, 2000)
            if not value:
                raise ValueError("Topic cannot be empty.")

        elif field == "title":
            value = clean_text(value, 200)

        elif field == "channel_name":
            value = clean_text(value, 120)

        elif field == "language":
            value = normalize_language(value)

        elif field == "duration":
            value = normalize_duration(value)

        elif field == "aspect_ratio":
            value = normalize_aspect_ratio(value)

        elif field == "voice_gender":
            value = clean_text(value, 30).lower()
            if value not in ("male", "female"):
                raise ValueError("Voice gender must be male or female.")

        elif field == "voice_id":
            value = clean_text(value, 100)

        elif field in ("audience", "studio_mode", "status"):
            value = clean_text(value, 100)

        elif field == "script":
            value = clean_text(value, 100000)

        elif field == "metadata_json":
            if isinstance(value, dict):
                value = json_text(value)
            else:
                value = clean_text(value, 50000)

        clean_updates[field] = value

    if not clean_updates:
        return get_project(project_id)

    clean_updates["updated_at"] = utc_now()

    columns = list(clean_updates.keys())
    assignments = ", ".join(
        f"{column} = ?" for column in columns
    )

    values = [clean_updates[column] for column in columns]
    values.append(project_id)

    conn = get_db()

    try:
        cursor = conn.execute(
            f"""
            UPDATE projects
            SET {assignments}
            WHERE id = ?
            """,
            values
        )

        conn.commit()

        if cursor.rowcount == 0:
            return None

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return get_project(project_id)


def delete_project_record(project_id):
    """Delete a project and its related database records."""

    project_id = clean_text(project_id, 100)

    if not project_id:
        raise ValueError("Invalid project ID.")

    conn = get_db()

    try:
        existing = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if not existing:
            return False

        conn.execute(
            "DELETE FROM media_files WHERE project_id = ?",
            (project_id,)
        )

        conn.execute(
            "DELETE FROM scenes WHERE project_id = ?",
            (project_id,)
        )

        conn.execute(
            "DELETE FROM approvals WHERE project_id = ?",
            (project_id,)
        )

        conn.execute(
            "DELETE FROM agent_tasks WHERE project_id = ?",
            (project_id,)
        )

        conn.execute(
            "DELETE FROM projects WHERE id = ?",
            (project_id,)
        )

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def save_scene_record(project_id, scene_data):
    """Insert or update a scene using project and scene number."""

    project_id = clean_text(project_id, 100)

    if not project_id:
        raise ValueError("Invalid project ID.")

    if not isinstance(scene_data, dict):
        raise ValueError("Scene data must be an object.")

    try:
        scene_number = int(scene_data.get("scene_number", 1))
    except (TypeError, ValueError):
        scene_number = 1

    scene_number = max(1, min(scene_number, 500))

    scene_id = clean_text(
        scene_data.get("id") or make_id(),
        100
    )

    title = clean_text(
        scene_data.get("title", f"Scene {scene_number}"),
        200
    )

    narration = clean_text(
        scene_data.get("narration", ""),
        20000
    )

    image_prompt = clean_text(
        scene_data.get("image_prompt", ""),
        10000
    )

    video_prompt = clean_text(
        scene_data.get("video_prompt", ""),
        10000
    )

    duration_seconds = scene_data.get("duration_seconds", 6)

    try:
        duration_seconds = max(
            1,
            min(float(duration_seconds), 600)
        )
    except (TypeError, ValueError):
        duration_seconds = 6

    now = utc_now()

    conn = get_db()

    try:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if not project:
            raise ValueError("Project not found.")

        existing = conn.execute(
            """
            SELECT id
            FROM scenes
            WHERE project_id = ? AND scene_number = ?
            """,
            (project_id, scene_number)
        ).fetchone()

        if existing:
            scene_id = existing["id"]

            conn.execute(
                """
                UPDATE scenes
                SET
                    title = ?,
                    narration = ?,
                    image_prompt = ?,
                    video_prompt = ?,
                    duration_seconds = ?,
                    updated_at = ?
                WHERE project_id = ? AND scene_number = ?
                """,
                (
                    title,
                    narration,
                    image_prompt,
                    video_prompt,
                    duration_seconds,
                    now,
                    project_id,
                    scene_number
                )
            )

        else:
            conn.execute(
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
                    scene_number,
                    title,
                    narration,
                    image_prompt,
                    video_prompt,
                    "",
                    "",
                    "",
                    duration_seconds,
                    "planned",
                    "{}",
                    now,
                    now
                )
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    conn = get_db()
    try:
        row = conn.execute(
            """
            SELECT *
            FROM scenes
            WHERE project_id = ? AND scene_number = ?
            """,
            (project_id, scene_number)
        ).fetchone()

        return row_to_dict(row)
    finally:
        conn.close()


def update_scene_record(scene_id, updates):
    """Safely update scene fields."""

    scene_id = clean_text(scene_id, 100)

    if not scene_id or not isinstance(updates, dict):
        raise ValueError("Invalid scene update request.")

    allowed_fields = {
        "title",
        "narration",
        "image_prompt",
        "video_prompt",
        "image_path",
        "video_path",
        "audio_path",
        "duration_seconds",
        "status",
        "metadata_json"
    }

    clean_updates = {}

    for field, value in updates.items():
        if field not in allowed_fields:
            continue

        if field == "duration_seconds":
            try:
                value = max(1, min(float(value), 600))
            except (TypeError, ValueError):
                value = 6

        elif field == "metadata_json":
            value = json_text(value) if isinstance(value, dict) else clean_text(value, 50000)

        else:
            value = clean_text(value, 20000)

        clean_updates[field] = value

    if not clean_updates:
        return None

    clean_updates["updated_at"] = utc_now()

    columns = list(clean_updates.keys())
    assignments = ", ".join(
        f"{column} = ?" for column in columns
    )

    values = [clean_updates[column] for column in columns]
    values.append(scene_id)

    conn = get_db()

    try:
        cursor = conn.execute(
            f"""
            UPDATE scenes
            SET {assignments}
            WHERE id = ?
            """,
            values
        )

        conn.commit()

        if cursor.rowcount == 0:
            return None

        row = conn.execute(
            "SELECT * FROM scenes WHERE id = ?",
            (scene_id,)
        ).fetchone()

        return row_to_dict(row)

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def delete_scene_record(scene_id):
    """Delete one scene record."""
    scene_id = clean_text(scene_id, 100)

    if not scene_id:
        return False

    conn = get_db()

    try:
        cursor = conn.execute(
            "DELETE FROM scenes WHERE id = ?",
            (scene_id,)
        )

        conn.commit()
        return cursor.rowcount > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_project_summary(project_id):
    """Return project details and scene/media counts."""

    project = get_project(project_id)

    if not project:
        return None

    scenes = get_project_scenes(project_id)
    media = get_project_media(project_id)

    return {
        "project": project,
        "scenes": scenes,
        "scene_count": len(scenes),
        "media_count": len(media),
        "media": media
    }


# END OF PART 2 OF 25
# NEXT: PART 3 - SCRIPT GENERATION AND SCENE PLANNING

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 3 OF 25 - SCRIPT GENERATION AND SCENE PLANNING
# ============================================================

def split_sentences(text):
    """Split narration into readable sentences."""
    text = clean_text(text, 100000)

    if not text:
        return []

    parts = re.split(r'(?<=[.!?।])\s+', text)

    return [
        part.strip()
        for part in parts
        if part.strip()
    ]


def build_video_title(topic, language="English"):
    """Create a clean video title from the topic."""
    topic = clean_text(topic, 200)

    if not topic:
        return "New Video"

    if language == "Hindi":
        return topic[:100]

    if len(topic) <= 90:
        return topic

    return topic[:87].rsplit(" ", 1)[0] + "..."


def generate_intro(topic, language="English"):
    """Generate a simple introductory narration."""

    if language == "Hindi":
        return (
            f"नमस्कार दोस्तों! आज के इस वीडियो में हम बात करेंगे "
            f"{topic} के बारे में। इस वीडियो में आपको इस विषय से "
            f"जुड़ी महत्वपूर्ण और रोचक बातें जानने को मिलेंगी। "
            f"तो वीडियो को अंत तक जरूर देखिए।"
        )

    return (
        f"Hello everyone! Welcome back to our channel. "
        f"Today we are exploring {topic}. "
        f"In this video, we will look at the important ideas, "
        f"interesting details, and what they could mean for the future. "
        f"Let's get started."
    )


def generate_main_narration(topic, language="English", scene_number=1):
    """Create a topic-based narration using the template fallback."""

    topic = clean_text(topic, 2000)

    if language == "Hindi":

        templates = [
            (
                f"सबसे पहले समझते हैं कि {topic} हमारे जीवन से "
                f"किस तरह जुड़ा हुआ है। यह विषय लगातार लोगों का "
                f"ध्यान आकर्षित कर रहा है।"
            ),
            (
                f"{topic} को समझने के लिए हमें इसके अलग-अलग "
                f"पहलुओं पर ध्यान देना होगा। हर पहलू हमें एक नई "
                f"जानकारी और नया दृष्टिकोण देता है।"
            ),
            (
                f"आज के समय में {topic} के बारे में सही जानकारी "
                f"होना बहुत जरूरी है। हमें तथ्यों को समझना चाहिए "
                f"और बिना जांचे किसी बात पर भरोसा नहीं करना चाहिए।"
            ),
            (
                f"आने वाले समय में {topic} से जुड़े कई बदलाव "
                f"देखने को मिल सकते हैं। इन बदलावों का प्रभाव "
                f"अलग-अलग लोगों और क्षेत्रों पर पड़ सकता है।"
            ),
            (
                f"इसलिए {topic} को केवल एक सामान्य विषय की तरह "
                f"नहीं, बल्कि एक महत्वपूर्ण जानकारी के रूप में "
                f"समझना चाहिए।"
            )
        ]

    else:

        templates = [
            (
                f"Let's begin by understanding how {topic} "
                f"connects with our everyday lives. "
                f"This subject is attracting attention for several reasons."
            ),
            (
                f"To understand {topic}, we need to explore "
                f"its different aspects. Each aspect can provide "
                f"a useful perspective."
            ),
            (
                f"In today's world, accurate information about "
                f"{topic} is important. We should examine facts "
                f"and avoid accepting unverified claims."
            ),
            (
                f"Looking ahead, {topic} may continue to develop. "
                f"Its effects could vary across people, industries, "
                f"and communities."
            ),
            (
                f"That is why {topic} deserves careful attention "
                f"and a balanced understanding."
            )
        ]

    index = (max(1, int(scene_number)) - 1) % len(templates)

    return templates[index]


def generate_outro(topic, language="English"):
    """Generate a video closing narration."""

    if language == "Hindi":
        return (
            f"दोस्तों, आज हमने {topic} के बारे में कई महत्वपूर्ण "
            f"बातें समझीं। अगर आपको यह वीडियो उपयोगी लगा हो, "
            f"तो चैनल को सब्सक्राइब करें और वीडियो को लाइक करें। "
            f"फिर मिलेंगे एक नए वीडियो में। धन्यवाद!"
        )

    return (
        f"That brings us to the end of our video about {topic}. "
        f"If you found this video useful, subscribe to the channel "
        f"and share your thoughts in the comments. "
        f"Thanks for watching, and see you in the next video!"
    )


def generate_video_script(topic, language="English", duration=3):
    """Build a complete script with intro, body, and outro."""

    topic = clean_text(topic, 2000)

    if not topic:
        raise ValueError("A video topic is required.")

    language = normalize_language(language)
    duration = normalize_duration(duration)

    intro = generate_intro(topic, language)
    outro = generate_outro(topic, language)

    if duration == 1:
        scene_count = 3
    elif duration == 3:
        scene_count = 6
    elif duration == 5:
        scene_count = 10
    else:
        scene_count = 20

    body_count = max(1, scene_count - 2)

    body = []

    for number in range(1, body_count + 1):
        body.append(
            generate_main_narration(
                topic,
                language,
                number
            )
        )

    script_parts = [intro] + body + [outro]

    return "\n\n".join(script_parts)


def generate_scene_title(topic, scene_number, language="English"):
    """Generate a scene heading."""

    topic = clean_text(topic, 150)

    if language == "Hindi":
        names = [
            "परिचय",
            "मुख्य जानकारी",
            "महत्वपूर्ण पहलू",
            "उदाहरण",
            "भविष्य की संभावनाएं",
            "निष्कर्ष"
        ]

        label = names[(scene_number - 1) % len(names)]
        return f"दृश्य {scene_number}: {label}"

    names = [
        "Introduction",
        "Understanding the Topic",
        "Important Details",
        "Real-World Perspective",
        "Future Possibilities",
        "Conclusion"
    ]

    label = names[(scene_number - 1) % len(names)]

    return f"Scene {scene_number}: {label}"


def generate_image_prompt(topic, scene_number, language="English"):
    """Create a visual generation prompt."""

    topic = clean_text(topic, 1000)

    return (
        f"Cinematic documentary visual about {topic}. "
        f"Scene number {scene_number}. "
        f"Realistic environment, natural lighting, "
        f"professional composition, detailed background, "
        f"high quality photography, visually engaging, "
        f"no text, no captions, no watermark."
    )


def generate_video_prompt(topic, scene_number):
    """Create a video generation prompt."""

    topic = clean_text(topic, 1000)

    return (
        f"Create a cinematic documentary-style video scene "
        f"about {topic}. Scene {scene_number}. "
        f"Use smooth camera movement, realistic motion, "
        f"natural lighting, consistent visual style, "
        f"professional framing and detailed surroundings. "
        f"No text or watermark."
    )


def generate_scene_plan(topic, language="English", duration=3):
    """Generate a complete scene plan for a project."""

    topic = clean_text(topic, 2000)

    if not topic:
        raise ValueError("Please enter a video topic.")

    language = normalize_language(language)
    duration = normalize_duration(duration)

    if duration == 1:
        scene_count = 3
    elif duration == 3:
        scene_count = 6
    elif duration == 5:
        scene_count = 10
    else:
        scene_count = 20

    scenes = []

    for number in range(1, scene_count + 1):

        if number == 1:
            narration = generate_intro(topic, language)

        elif number == scene_count:
            narration = generate_outro(topic, language)

        else:
            narration = generate_main_narration(
                topic,
                language,
                number - 1
            )

        scene = {
            "scene_number": number,
            "title": generate_scene_title(
                topic,
                number,
                language
            ),
            "narration": narration,
            "image_prompt": generate_image_prompt(
                topic,
                number,
                language
            ),
            "video_prompt": generate_video_prompt(
                topic,
                number
            ),
            "duration_seconds": max(
                6,
                int((duration * 60) / scene_count)
            ),
            "status": "planned"
        }

        scenes.append(scene)

    return scenes


def generate_project_content(data):
    """Generate script and scenes for a project."""

    if not isinstance(data, dict):
        raise ValueError("Invalid project request.")

    topic = get_topic(data)

    if not topic:
        raise ValueError("Please enter a video topic.")

    language = normalize_language(
        data.get("language", "English")
    )

    duration = normalize_duration(
        data.get("duration", 3)
    )

    script = generate_video_script(
        topic,
        language,
        duration
    )

    scenes = generate_scene_plan(
        topic,
        language,
        duration
    )

    return {
        "topic": topic,
        "language": language,
        "duration": duration,
        "script": script,
        "scene_count": len(scenes),
        "scenes": scenes,
        "generator": "template_fallback"
    }


# END OF PART 3 OF 25
# NEXT: PART 4 - PROJECT GENERATION AND SCENE API ROUTES

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 4 OF 25 - PROJECT GENERATION AND SCENE API
# ============================================================

def api_success(data=None, message="Success", status_code=200):
    """Standard JSON success response."""

    return {
        "success": True,
        "message": message,
        "data": data if data is not None else {}
    }, status_code


def api_error(message="Request failed", status_code=400):
    """Standard JSON error response."""

    return {
        "success": False,
        "message": str(message)
    }, status_code


def project_response(project_id):
    """Build complete project response."""

    summary = get_project_summary(project_id)

    if not summary:
        return None

    return summary


@app.route("/api/projects", methods=["GET"])
def api_list_projects():
    """List saved projects."""

    try:
        limit = request.args.get("limit", 100)
        offset = request.args.get("offset", 0)

        projects = list_projects(limit, offset)

        return api_success(
            {
                "projects": projects,
                "count": len(projects),
                "total": count_projects()
            },
            "Projects loaded successfully."
        )

    except Exception:
        app.logger.exception("Project list error")
        return api_error(
            "Could not load projects.",
            500
        )


@app.route("/api/projects/<project_id>", methods=["GET"])
def api_get_project(project_id):
    """Get a project and its scenes."""

    try:
        result = project_response(project_id)

        if not result:
            return api_error(
                "Project not found.",
                404
            )

        return api_success(
            result,
            "Project loaded successfully."
        )

    except Exception:
        app.logger.exception("Get project error")
        return api_error(
            "Could not load project.",
            500
        )


@app.route("/api/projects", methods=["POST"])
def api_create_project():
    """Create project and generate script/scenes."""

    try:
        data = get_request_json()

        topic = get_topic(data)

        if not topic:
            return api_error(
                "Please enter a video topic.",
                400
            )

        project = create_project_record(data)

        project_id = project["id"]

        generated = generate_project_content(data)

        update_project_record(
            project_id,
            {
                "script": generated["script"],
                "status": "generated"
            }
        )

        saved_scenes = []

        for scene in generated["scenes"]:
            saved = save_scene_record(
                project_id,
                scene
            )

            saved_scenes.append(saved)

        result = project_response(project_id)

        return api_success(
            result,
            "Project and scenes generated successfully.",
            201
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Project generation error")

        return api_error(
            "Project generation failed. Please try again.",
            500
        )


@app.route("/api/projects/<project_id>", methods=["PUT"])
def api_update_project(project_id):
    """Update project information."""

    try:
        data = get_request_json()

        updated = update_project_record(
            project_id,
            data
        )

        if not updated:
            return api_error(
                "Project not found.",
                404
            )

        return api_success(
            project_response(project_id),
            "Project updated successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Project update error")

        return api_error(
            "Could not update project.",
            500
        )


@app.route("/api/projects/<project_id>", methods=["DELETE"])
def api_delete_project(project_id):
    """Delete project and associated database records."""

    try:
        deleted = delete_project_record(project_id)

        if not deleted:
            return api_error(
                "Project not found.",
                404
            )

        return api_success(
            {
                "project_id": project_id,
                "deleted": True
            },
            "Project deleted successfully."
        )

    except Exception:
        app.logger.exception("Project delete error")

        return api_error(
            "Could not delete project.",
            500
        )


@app.route(
    "/api/projects/<project_id>/scenes",
    methods=["GET"]
)
def api_list_project_scenes(project_id):
    """Get all scenes of a project."""

    try:
        project = get_project(project_id)

        if not project:
            return api_error(
                "Project not found.",
                404
            )

        scenes = get_project_scenes(project_id)

        return api_success(
            {
                "project_id": project_id,
                "scenes": scenes,
                "count": len(scenes)
            },
            "Scenes loaded successfully."
        )

    except Exception:
        app.logger.exception("Scene list error")

        return api_error(
            "Could not load scenes.",
            500
        )


@app.route(
    "/api/projects/<project_id>/scenes",
    methods=["POST"]
)
def api_create_project_scene(project_id):
    """Add or update a project scene."""

    try:
        data = get_request_json()

        scene = save_scene_record(
            project_id,
            data
        )

        return api_success(
            scene,
            "Scene saved successfully.",
            201
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Scene creation error")

        return api_error(
            "Could not save scene.",
            500
        )


@app.route(
    "/api/scenes/<scene_id>",
    methods=["PUT"]
)
def api_update_scene(scene_id):
    """Update a saved scene."""

    try:
        data = get_request_json()

        scene = update_scene_record(
            scene_id,
            data
        )

        if not scene:
            return api_error(
                "Scene not found.",
                404
            )

        return api_success(
            scene,
            "Scene updated successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Scene update error")

        return api_error(
            "Could not update scene.",
            500
        )


@app.route(
    "/api/scenes/<scene_id>",
    methods=["DELETE"]
)
def api_delete_scene(scene_id):
    """Delete a saved scene."""

    try:
        deleted = delete_scene_record(scene_id)

        if not deleted:
            return api_error(
                "Scene not found.",
                404
            )

        return api_success(
            {
                "scene_id": scene_id,
                "deleted": True
            },
            "Scene deleted successfully."
        )

    except Exception:
        app.logger.exception("Scene delete error")

        return api_error(
            "Could not delete scene.",
            500
        )


@app.route("/api/generate", methods=["POST"])
def api_generate_content():
    """Generate script and scene plan without saving a project."""

    try:
        data = get_request_json()

        if not get_topic(data):
            return api_error(
                "Please enter a video topic.",
                400
            )

        generated = generate_project_content(data)

        return api_success(
            generated,
            "Script and scene plan generated successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Content generation error")

        return api_error(
            "Could not generate content.",
            500
        )


@app.route("/api/projects/<project_id>/regenerate", methods=["POST"])
def api_regenerate_project(project_id):
    """Regenerate script and scenes for an existing project."""

    try:
        project = get_project(project_id)

        if not project:
            return api_error(
                "Project not found.",
                404
            )

        data = get_request_json()

        topic = get_topic(data) or project["topic"]

        language = normalize_language(
            data.get("language", project["language"])
        )

        duration = normalize_duration(
            data.get("duration", project["duration"])
        )

        generated = generate_project_content(
            {
                "topic": topic,
                "language": language,
                "duration": duration
            }
        )

        update_project_record(
            project_id,
            {
                "topic": topic,
                "language": language,
                "duration": duration,
                "script": generated["script"],
                "status": "generated"
            }
        )

        conn = get_db()

        try:
            conn.execute(
                "DELETE FROM scenes WHERE project_id = ?",
                (project_id,)
            )
            conn.commit()
        finally:
            conn.close()

        for scene in generated["scenes"]:
            save_scene_record(
                project_id,
                scene
            )

        return api_success(
            project_response(project_id),
            "Project content regenerated successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Project regeneration error")

        return api_error(
            "Could not regenerate project.",
            500
        )


# END OF PART 4 OF 25
# NEXT: PART 5 - VOICE STUDIO AND EDGE TTS

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 5 OF 25 - VOICE STUDIO AND EDGE TTS
# ============================================================

def get_voice_settings(language="English", gender="male"):
    """Return selected language and voice settings."""

    language = normalize_language(language)

    gender = clean_text(gender, 30).lower()

    if gender not in ("male", "female"):
        gender = "male"

    voice_id = get_voice_id(language, gender)

    return {
        "language": language,
        "gender": gender,
        "voice_id": voice_id
    }


def get_edge_tts_module():
    """Load Edge TTS only when audio generation is requested."""

    try:
        import edge_tts
        return edge_tts

    except ImportError:
        raise RuntimeError(
            "Edge TTS is not installed. "
            "Add edge-tts to requirements.txt."
        )


def validate_audio_text(text):
    """Validate narration before generating audio."""

    text = clean_text(text, 100000)

    if not text:
        raise ValueError("Narration text cannot be empty.")

    if len(text) > 100000:
        raise ValueError("Narration is too long.")

    return text


def generate_audio_file(
    text,
    output_path,
    language="English",
    gender="male",
    rate="+0%",
    volume="+0%"
):
    """Generate MP3 audio using Edge TTS."""

    text = validate_audio_text(text)

    settings = get_voice_settings(
        language,
        gender
    )

    edge_tts = get_edge_tts_module()

    output_path = pathlib.Path(output_path)

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    async def run_tts():
        communicator = edge_tts.Communicate(
            text=text,
            voice=settings["voice_id"],
            rate=rate,
            volume=volume
        )

        await communicator.save(
            str(output_path)
        )

    try:
        asyncio.run(run_tts())

    except RuntimeError as exc:
        if "running event loop" not in str(exc).lower():
            raise

        import concurrent.futures

        def worker():
            asyncio.run(run_tts())

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=1
        ) as executor:

            future = executor.submit(worker)

            future.result(timeout=300)

    if not output_path.exists():
        raise RuntimeError(
            "Audio generation failed: output file was not created."
        )

    if output_path.stat().st_size <= 0:
        raise RuntimeError(
            "Audio generation failed: generated file is empty."
        )

    return str(output_path)


def get_scene_audio_path(project_id, scene_number):
    """Create a safe scene audio filename."""

    folder = make_project_folder(
        AUDIO_DIR,
        project_id
    )

    return str(
        pathlib.Path(folder) /
        f"Scene_{int(scene_number):02d}.mp3"
    )


def get_full_audio_path(project_id):
    """Return full project narration audio path."""

    folder = make_project_folder(
        AUDIO_DIR,
        project_id
    )

    return str(
        pathlib.Path(folder) /
        "Full_Narration.mp3"
    )


def generate_scene_audio(
    project_id,
    scene_id,
    language=None,
    gender=None
):
    """Generate audio for one saved scene."""

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    conn = get_db()

    try:
        scene_row = conn.execute(
            """
            SELECT *
            FROM scenes
            WHERE id = ? AND project_id = ?
            """,
            (scene_id, project_id)
        ).fetchone()

        scene = row_to_dict(scene_row)

    finally:
        conn.close()

    if not scene:
        raise ValueError("Scene not found.")

    selected_language = language or project["language"]
    selected_gender = gender or project["voice_gender"]

    output_path = get_scene_audio_path(
        project_id,
        scene["scene_number"]
    )

    generated_path = generate_audio_file(
        scene["narration"],
        output_path,
        selected_language,
        selected_gender
    )

    update_scene_record(
        scene_id,
        {
            "audio_path": generated_path,
            "status": "audio_ready"
        }
    )

    return {
        "project_id": project_id,
        "scene_id": scene_id,
        "scene_number": scene["scene_number"],
        "audio_path": generated_path,
        "file_name": pathlib.Path(generated_path).name,
        "file_size": get_file_size(generated_path),
        "voice": get_voice_settings(
            selected_language,
            selected_gender
        )
    }


def generate_full_project_audio(
    project_id,
    language=None,
    gender=None
):
    """Generate one complete MP3 from the saved project script."""

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    script = clean_text(
        project.get("script", ""),
        100000
    )

    if not script:
        raise ValueError(
            "Project script is empty. Generate the script first."
        )

    selected_language = language or project["language"]
    selected_gender = gender or project["voice_gender"]

    output_path = get_full_audio_path(
        project_id
    )

    generated_path = generate_audio_file(
        script,
        output_path,
        selected_language,
        selected_gender
    )

    return {
        "project_id": project_id,
        "audio_path": generated_path,
        "file_name": pathlib.Path(generated_path).name,
        "file_size": get_file_size(generated_path),
        "voice": get_voice_settings(
            selected_language,
            selected_gender
        )
    }


def register_media_file(
    project_id,
    file_path,
    media_type="audio",
    scene_id=None
):
    """Register generated media in the database."""

    project_id = clean_text(project_id, 100)

    file_path = pathlib.Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError("Media file not found.")

    mime_type = mimetypes.guess_type(
        file_path.name
    )[0] or "application/octet-stream"

    media_id = make_id()
    now = utc_now()

    conn = get_db()

    try:
        conn.execute(
            """
            INSERT INTO media_files (
                id,
                project_id,
                scene_id,
                media_type,
                file_name,
                file_path,
                mime_type,
                file_size,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                media_id,
                project_id,
                scene_id,
                clean_text(media_type, 30),
                file_path.name,
                str(file_path),
                mime_type,
                file_path.stat().st_size,
                now
            )
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return {
        "id": media_id,
        "project_id": project_id,
        "scene_id": scene_id,
        "media_type": media_type,
        "file_name": file_path.name,
        "file_path": str(file_path),
        "mime_type": mime_type,
        "file_size": file_path.stat().st_size
    }


@app.route("/api/voice/options", methods=["GET"])
def api_voice_options():
    """List supported voice choices."""

    return api_success(
        {
            "voices": VOICE_OPTIONS,
            "languages": ["Hindi", "English"],
            "genders": ["male", "female"],
            "engine": "Edge TTS"
        },
        "Voice options loaded."
    )


@app.route(
    "/api/projects/<project_id>/voice/scene/<scene_id>",
    methods=["POST"]
)
def api_generate_scene_voice(project_id, scene_id):
    """Generate audio for one scene."""

    try:
        data = get_request_json()

        result = generate_scene_audio(
            project_id,
            scene_id,
            data.get("language"),
            data.get("gender", data.get("voice_gender"))
        )

        register_media_file(
            project_id,
            result["audio_path"],
            "audio",
            scene_id
        )

        return api_success(
            result,
            "Scene audio generated successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Scene voice generation error")

        return api_error(
            "Could not generate scene audio. Check Edge TTS and network availability.",
            500
        )


@app.route(
    "/api/projects/<project_id>/voice/full",
    methods=["POST"]
)
def api_generate_full_voice(project_id):
    """Generate complete project narration audio."""

    try:
        data = get_request_json()

        result = generate_full_project_audio(
            project_id,
            data.get("language"),
            data.get("gender", data.get("voice_gender"))
        )

        register_media_file(
            project_id,
            result["audio_path"],
            "audio",
            None
        )

        return api_success(
            result,
            "Full narration audio generated successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Full voice generation error")

        return api_error(
            "Could not generate full narration audio. Check Edge TTS and network availability.",
            500
        )


# END OF PART 5 OF 25
# NEXT: PART 6 - AUDIO DOWNLOAD AND ZIP EXPORT

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 6 OF 25 - AUDIO DOWNLOAD AND ZIP EXPORT
# ============================================================

def get_project_audio_files(project_id):
    """Find generated audio files belonging to a project."""

    project_id = clean_text(project_id, 100)

    if not get_project(project_id):
        raise ValueError("Project not found.")

    audio_files = []

    scenes = get_project_scenes(project_id)

    for scene in scenes:
        audio_path = scene.get("audio_path")

        if audio_path and file_exists(audio_path):
            audio_files.append({
                "scene_id": scene["id"],
                "scene_number": scene["scene_number"],
                "file_name": pathlib.Path(audio_path).name,
                "file_path": audio_path,
                "file_size": get_file_size(audio_path)
            })

    full_audio_path = get_full_audio_path(project_id)

    if file_exists(full_audio_path):
        audio_files.append({
            "scene_id": None,
            "scene_number": None,
            "file_name": "Full_Narration.mp3",
            "file_path": full_audio_path,
            "file_size": get_file_size(full_audio_path)
        })

    return audio_files


def create_audio_zip(project_id):
    """Create ZIP containing all available scene and full audio."""

    project_id = clean_text(project_id, 100)

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    audio_files = get_project_audio_files(project_id)

    if not audio_files:
        raise ValueError(
            "No generated audio found. Generate audio first."
        )

    export_folder = make_project_folder(
        OUTPUT_DIR,
        project_id
    )

    zip_path = str(
        pathlib.Path(export_folder) /
        f"{safe_filename(project_id)}_Audio_Export.zip"
    )

    try:
        with zipfile.ZipFile(
            zip_path,
            mode="w",
            compression=zipfile.ZIP_DEFLATED
        ) as archive:

            for item in audio_files:

                source_path = pathlib.Path(
                    item["file_path"]
                )

                if not source_path.exists():
                    continue

                archive.write(
                    str(source_path),
                    arcname=item["file_name"]
                )

        if not file_exists(zip_path):
            raise RuntimeError("ZIP file was not created.")

        if get_file_size(zip_path) <= 0:
            raise RuntimeError("ZIP file is empty.")

        return {
            "project_id": project_id,
            "zip_path": zip_path,
            "file_name": pathlib.Path(zip_path).name,
            "file_size": get_file_size(zip_path),
            "audio_count": len(audio_files)
        }

    except Exception:
        if file_exists(zip_path):
            try:
                os.remove(zip_path)
            except OSError:
                pass

        raise


def find_scene_audio(project_id, scene_number):
    """Find an existing scene audio file."""

    project_id = clean_text(project_id, 100)

    try:
        scene_number = int(scene_number)
    except (TypeError, ValueError):
        raise ValueError("Invalid scene number.")

    conn = get_db()

    try:
        row = conn.execute(
            """
            SELECT *
            FROM scenes
            WHERE project_id = ?
            AND scene_number = ?
            """,
            (project_id, scene_number)
        ).fetchone()

        scene = row_to_dict(row)

    finally:
        conn.close()

    if not scene:
        raise ValueError("Scene not found.")

    audio_path = scene.get("audio_path")

    if not audio_path or not file_exists(audio_path):
        raise FileNotFoundError(
            "Scene audio is not available yet."
        )

    return scene


@app.route(
    "/api/projects/<project_id>/audio",
    methods=["GET"]
)
def api_list_project_audio(project_id):
    """List available project audio."""

    try:
        audio_files = get_project_audio_files(
            project_id
        )

        return api_success(
            {
                "project_id": project_id,
                "audio_files": audio_files,
                "count": len(audio_files)
            },
            "Audio files loaded successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Audio list error")

        return api_error(
            "Could not load audio files.",
            500
        )


@app.route(
    "/api/projects/<project_id>/audio/zip",
    methods=["GET", "POST"]
)
def api_export_audio_zip(project_id):
    """Create and download an audio ZIP."""

    try:
        result = create_audio_zip(project_id)

        return send_file(
            result["zip_path"],
            as_attachment=True,
            download_name=result["file_name"],
            mimetype="application/zip"
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Audio ZIP export error")

        return api_error(
            "Could not create audio ZIP.",
            500
        )


@app.route(
    "/api/projects/<project_id>/audio/full",
    methods=["GET"]
)
def api_download_full_audio(project_id):
    """Download full narration MP3."""

    try:
        project = get_project(project_id)

        if not project:
            return api_error(
                "Project not found.",
                404
            )

        audio_path = get_full_audio_path(
            project_id
        )

        if not file_exists(audio_path):
            return api_error(
                "Full narration audio is not available. Generate it first.",
                404
            )

        return send_file(
            audio_path,
            as_attachment=True,
            download_name="Full_Narration.mp3",
            mimetype="audio/mpeg"
        )

    except Exception:
        app.logger.exception("Full audio download error")

        return api_error(
            "Could not download full narration audio.",
            500
        )


@app.route(
    "/api/projects/<project_id>/audio/scene/<int:scene_number>",
    methods=["GET"]
)
def api_download_scene_audio(project_id, scene_number):
    """Download an individual scene MP3."""

    try:
        scene = find_scene_audio(
            project_id,
            scene_number
        )

        return send_file(
            scene["audio_path"],
            as_attachment=True,
            download_name=(
                f"Scene_{scene_number:02d}.mp3"
            ),
            mimetype="audio/mpeg"
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except FileNotFoundError as exc:
        return api_error(str(exc), 404)

    except Exception:
        app.logger.exception("Scene audio download error")

        return api_error(
            "Could not download scene audio.",
            500
        )


@app.route(
    "/api/projects/<project_id>/audio/scene/<int:scene_number>/play",
    methods=["GET"]
)
def api_play_scene_audio(project_id, scene_number):
    """Stream a scene MP3 for browser playback."""

    try:
        scene = find_scene_audio(
            project_id,
            scene_number
        )

        return send_file(
            scene["audio_path"],
            as_attachment=False,
            mimetype="audio/mpeg"
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except FileNotFoundError as exc:
        return api_error(str(exc), 404)

    except Exception:
        app.logger.exception("Scene audio playback error")

        return api_error(
            "Could not play scene audio.",
            500
        )


@app.route(
    "/api/projects/<project_id>/audio/full/play",
    methods=["GET"]
)
def api_play_full_audio(project_id):
    """Stream complete project narration."""

    try:
        project = get_project(project_id)

        if not project:
            return api_error(
                "Project not found.",
                404
            )

        audio_path = get_full_audio_path(
            project_id
        )

        if not file_exists(audio_path):
            return api_error(
                "Full narration audio not found.",
                404
            )

        return send_file(
            audio_path,
            as_attachment=False,
            mimetype="audio/mpeg"
        )

    except Exception:
        app.logger.exception("Full audio playback error")

        return api_error(
            "Could not play full narration.",
            500
        )


# END OF PART 6 OF 25
# NEXT: PART 7 - MEDIA UPLOAD AND FILE MANAGEMENT

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 7 OF 25 - MEDIA UPLOAD AND FILE MANAGEMENT
# ============================================================

def get_allowed_media_extensions(media_type):
    """Return permitted extensions for each media category."""

    media_type = clean_text(media_type, 30).lower()

    if media_type == "image":
        return {
            "png", "jpg", "jpeg", "webp", "gif"
        }

    if media_type == "video":
        return {
            "mp4", "mov", "webm", "mkv"
        }

    if media_type == "audio":
        return {
            "mp3", "wav", "m4a", "aac", "ogg"
        }

    return set()


def validate_uploaded_file(uploaded_file, media_type):
    """Validate uploaded file name and extension."""

    if uploaded_file is None:
        raise ValueError("Please select a file.")

    original_name = clean_text(
        uploaded_file.filename,
        255
    )

    if not original_name:
        raise ValueError("File name is missing.")

    safe_name = secure_filename(original_name)

    if not safe_name or "." not in safe_name:
        raise ValueError("Invalid file name.")

    extension = safe_name.rsplit(".", 1)[1].lower()

    allowed = get_allowed_media_extensions(
        media_type
    )

    if extension not in allowed:
        raise ValueError(
            f"Unsupported {media_type} file format."
        )

    return safe_name, extension


def get_media_storage_folder(project_id, media_type):
    """Create media storage folder for a project."""

    project_folder = make_project_folder(
        DATA_DIR,
        project_id
    )

    folder = pathlib.Path(
        project_folder
    ) / "media" / media_type

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    return folder


def save_uploaded_media(
    project_id,
    uploaded_file,
    media_type,
    scene_id=None
):
    """Save uploaded media and register it in the database."""

    project_id = clean_text(project_id, 100)

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    media_type = clean_text(
        media_type,
        30
    ).lower()

    if media_type not in ("image", "video", "audio"):
        raise ValueError("Invalid media type.")

    if scene_id:
        conn = get_db()

        try:
            scene = conn.execute(
                """
                SELECT id
                FROM scenes
                WHERE id = ? AND project_id = ?
                """,
                (scene_id, project_id)
            ).fetchone()

        finally:
            conn.close()

        if not scene:
            raise ValueError(
                "Scene does not belong to this project."
            )

    safe_name, extension = validate_uploaded_file(
        uploaded_file,
        media_type
    )

    folder = get_media_storage_folder(
        project_id,
        media_type
    )

    unique_name = (
        f"{make_id()}_{safe_name}"
    )

    destination = folder / unique_name

    uploaded_file.save(
        str(destination)
    )

    if not destination.exists():
        raise RuntimeError(
            "Uploaded file could not be saved."
        )

    file_size = destination.stat().st_size

    if file_size <= 0:
        destination.unlink(missing_ok=True)

        raise ValueError(
            "Uploaded file is empty."
        )

    if file_size > MAX_UPLOAD_SIZE:
        destination.unlink(missing_ok=True)

        raise ValueError(
            "Uploaded file exceeds the allowed size."
        )

    try:
        media_record = register_media_file(
            project_id,
            str(destination),
            media_type,
            scene_id
        )

        if scene_id:
            field_map = {
                "image": "image_path",
                "video": "video_path",
                "audio": "audio_path"
            }

            update_scene_record(
                scene_id,
                {
                    field_map[media_type]: str(destination)
                }
            )

        return media_record

    except Exception:
        destination.unlink(missing_ok=True)
        raise


def get_media_record(media_id):
    """Find media record by ID."""

    media_id = clean_text(media_id, 100)

    if not media_id:
        return None

    conn = get_db()

    try:
        row = conn.execute(
            """
            SELECT *
            FROM media_files
            WHERE id = ?
            """,
            (media_id,)
        ).fetchone()

        return row_to_dict(row)

    finally:
        conn.close()


def list_project_media(project_id, media_type=None):
    """List media belonging to a project."""

    project_id = clean_text(project_id, 100)

    if not get_project(project_id):
        raise ValueError("Project not found.")

    conn = get_db()

    try:
        if media_type:
            media_type = clean_text(
                media_type,
                30
            ).lower()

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

        return [
            row_to_dict(row)
            for row in rows
        ]

    finally:
        conn.close()


def delete_media_record(media_id):
    """Delete media file and database record."""

    media = get_media_record(media_id)

    if not media:
        return False

    file_path = media.get("file_path")

    if file_path and file_exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            raise RuntimeError(
                "Could not delete media file."
            )

    conn = get_db()

    try:
        conn.execute(
            """
            DELETE FROM media_files
            WHERE id = ?
            """,
            (media_id,)
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return True


@app.route(
    "/api/projects/<project_id>/media/upload",
    methods=["POST"]
)
def api_upload_project_media(project_id):
    """Upload an image, video, or audio file."""

    try:
        media_type = request.form.get(
            "media_type",
            "image"
        )

        uploaded_file = request.files.get(
            "file"
        )

        scene_id = request.form.get(
            "scene_id"
        )

        result = save_uploaded_media(
            project_id,
            uploaded_file,
            media_type,
            scene_id
        )

        return api_success(
            result,
            "Media uploaded successfully.",
            201
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Media upload error")

        return api_error(
            "Could not upload media file.",
            500
        )


@app.route(
    "/api/projects/<project_id>/media",
    methods=["GET"]
)
def api_list_project_media(project_id):
    """List uploaded project media."""

    try:
        media_type = request.args.get(
            "type"
        )

        media = list_project_media(
            project_id,
            media_type
        )

        return api_success(
            {
                "project_id": project_id,
                "media": media,
                "count": len(media)
            },
            "Media list loaded successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 404)

    except Exception:
        app.logger.exception("Media list error")

        return api_error(
            "Could not load media files.",
            500
        )


@app.route(
    "/api/media/<media_id>/download",
    methods=["GET"]
)
def api_download_media(media_id):
    """Download one registered media file."""

    try:
        media = get_media_record(media_id)

        if not media:
            return api_error(
                "Media file not found.",
                404
            )

        file_path = media.get("file_path")

        if not file_path or not file_exists(file_path):
            return api_error(
                "Media file is missing from storage.",
                404
            )

        return send_file(
            file_path,
            as_attachment=True,
            download_name=media["file_name"],
            mimetype=media["mime_type"]
        )

    except Exception:
        app.logger.exception("Media download error")

        return api_error(
            "Could not download media.",
            500
        )


@app.route(
    "/api/media/<media_id>",
    methods=["DELETE"]
)
def api_delete_media(media_id):
    """Delete one uploaded media file."""

    try:
        deleted = delete_media_record(
            media_id
        )

        if not deleted:
            return api_error(
                "Media file not found.",
                404
            )

        return api_success(
            {
                "media_id": media_id,
                "deleted": True
            },
            "Media deleted successfully."
        )

    except Exception:
        app.logger.exception("Media delete error")

        return api_error(
            "Could not delete media.",
            500
        )


# END OF PART 7 OF 25
# NEXT: PART 8 - CONTENT CALENDAR AND SCHEDULER

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 8 OF 25 - CONTENT CALENDAR AND SCHEDULER
# ============================================================

def calendar_date_after(days):
    """Return a date string after a given number of days."""

    timestamp = time.time() + (int(days) * 86400)

    return datetime.utcfromtimestamp(
        timestamp
    ).strftime("%Y-%m-%d")


def get_calendar_topics(topic, language="English", audience="General"):
    """Create a list of content angles around a main topic."""

    topic = clean_text(topic, 500)
    language = normalize_language(language)
    audience = clean_text(audience, 100)

    if language == "Hindi":
        angles = [
            "परिचय और पूरी जानकारी",
            "महत्वपूर्ण बातें",
            "फायदे और उपयोग",
            "चुनौतियां और समस्याएं",
            "आसान उदाहरण",
            "भविष्य की संभावनाएं",
            "विशेष जानकारी",
            "सवाल और जवाब",
            "आम गलतफहमियां",
            "निष्कर्ष और सुझाव"
        ]

    else:
        angles = [
            "Complete Introduction",
            "Important Facts",
            "Benefits and Uses",
            "Challenges and Problems",
            "Real World Examples",
            "Future Possibilities",
            "Expert Insights",
            "Questions and Answers",
            "Common Myths",
            "Final Thoughts"
        ]

    return [
        {
            "angle": angle,
            "topic": f"{topic} - {angle}",
            "audience": audience
        }
        for angle in angles
    ]


def generate_content_calendar(
    topic,
    language="English",
    days=7,
    audience="General",
    video_type="mixed"
):
    """Generate a content calendar without publishing videos."""

    topic = clean_text(topic, 1000)

    if not topic:
        raise ValueError("Please enter a calendar topic.")

    language = normalize_language(language)

    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 7

    if days not in (7, 30):
        days = 7

    audience = clean_text(audience, 100)
    video_type = clean_text(video_type, 30).lower()

    if video_type not in ("shorts", "long", "mixed"):
        video_type = "mixed"

    topics = get_calendar_topics(
        topic,
        language,
        audience
    )

    calendar = []

    for index in range(days):

        topic_item = topics[index % len(topics)]

        if video_type == "shorts":
            content_format = "Shorts"
            suggested_duration = "30-60 seconds"

        elif video_type == "long":
            content_format = "Long Video"
            suggested_duration = "5-10 minutes"

        else:
            if index % 3 == 0:
                content_format = "Long Video"
                suggested_duration = "5-10 minutes"
            else:
                content_format = "Shorts"
                suggested_duration = "30-60 seconds"

        if language == "Hindi":
            title = (
                f"{topic} | {topic_item['angle']}"
            )
        else:
            title = (
                f"{topic}: {topic_item['angle']}"
            )

        calendar.append({
            "day": index + 1,
            "date": calendar_date_after(index),
            "topic": topic_item["topic"],
            "title": title,
            "content_format": content_format,
            "suggested_duration": suggested_duration,
            "language": language,
            "audience": audience,
            "status": "planned",
            "publishing_approval_required": True
        })

    return {
        "main_topic": topic,
        "language": language,
        "audience": audience,
        "days": days,
        "video_type": video_type,
        "calendar": calendar,
        "auto_publishing": False
    }


def get_usa_posting_suggestions():
    """Return general USA audience posting-time suggestions."""

    return {
        "timezone": "America/New_York",
        "note": (
            "These are planning suggestions, not guaranteed "
            "best-performing times. Check YouTube Analytics "
            "for the actual audience activity."
        ),
        "suggestions": [
            {
                "day_type": "Weekdays",
                "time": "5:00 PM - 8:00 PM",
                "timezone": "Eastern Time"
            },
            {
                "day_type": "Weekends",
                "time": "9:00 AM - 12:00 PM",
                "timezone": "Eastern Time"
            }
        ]
    }


def save_calendar_to_project(project_id, calendar_data):
    """Save calendar inside the project's metadata JSON."""

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if not isinstance(calendar_data, dict):
        raise ValueError("Invalid calendar data.")

    metadata_raw = project.get(
        "metadata_json",
        "{}"
    )

    try:
        metadata = json.loads(metadata_raw or "{}")
    except (TypeError, ValueError):
        metadata = {}

    if not isinstance(metadata, dict):
        metadata = {}

    metadata["content_calendar"] = calendar_data

    updated = update_project_record(
        project_id,
        {
            "metadata_json": json_text(metadata)
        }
    )

    if not updated:
        raise RuntimeError("Could not save calendar.")

    return calendar_data


def get_saved_calendar(project_id):
    """Read saved calendar from project metadata."""

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    try:
        metadata = json.loads(
            project.get("metadata_json") or "{}"
        )
    except (TypeError, ValueError):
        metadata = {}

    if not isinstance(metadata, dict):
        metadata = {}

    return metadata.get("content_calendar")


@app.route(
    "/api/calendar/generate",
    methods=["POST"]
)
def api_generate_calendar():
    """Generate a calendar without attaching it to a project."""

    try:
        data = get_request_json()

        topic = get_topic(data)

        if not topic:
            return api_error(
                "Please enter a calendar topic.",
                400
            )

        result = generate_content_calendar(
            topic=topic,
            language=data.get("language", "English"),
            days=data.get("days", 7),
            audience=data.get("audience", "General"),
            video_type=data.get("video_type", "mixed")
        )

        result["usa_posting_suggestions"] = (
            get_usa_posting_suggestions()
        )

        return api_success(
            result,
            "Content calendar generated successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Calendar generation error")

        return api_error(
            "Could not generate content calendar.",
            500
        )


@app.route(
    "/api/projects/<project_id>/calendar",
    methods=["GET"]
)
def api_get_project_calendar(project_id):
    """Get saved project calendar."""

    try:
        calendar = get_saved_calendar(
            project_id
        )

        return api_success(
            {
                "project_id": project_id,
                "calendar": calendar,
                "usa_posting_suggestions": (
                    get_usa_posting_suggestions()
                )
            },
            "Calendar loaded successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 404)

    except Exception:
        app.logger.exception("Saved calendar error")

        return api_error(
            "Could not load project calendar.",
            500
        )


@app.route(
    "/api/projects/<project_id>/calendar",
    methods=["POST"]
)
def api_save_project_calendar(project_id):
    """Generate and save calendar to a project."""

    try:
        data = get_request_json()

        project = get_project(project_id)

        if not project:
            return api_error(
                "Project not found.",
                404
            )

        topic = get_topic(data) or project["topic"]

        result = generate_content_calendar(
            topic=topic,
            language=data.get(
                "language",
                project["language"]
            ),
            days=data.get("days", 7),
            audience=data.get(
                "audience",
                project["audience"]
            ),
            video_type=data.get(
                "video_type",
                "mixed"
            )
        )

        save_calendar_to_project(
            project_id,
            result
        )

        return api_success(
            {
                "project_id": project_id,
                "calendar": result
            },
            "Calendar generated and saved successfully."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Calendar save error")

        return api_error(
            "Could not save project calendar.",
            500
        )


# END OF PART 8 OF 25
# NEXT: PART 9 - USA AUDIENCE PLANNER

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 9 OF 25 - USA AUDIENCE PLANNER
# ============================================================

def get_usa_content_categories():
    return [
        "AI and Future Technology",
        "Artificial Intelligence",
        "Future Gadgets",
        "Science and Innovation",
        "Robotics",
        "Space and Technology",
        "Digital Lifestyle",
        "Educational Explainers",
        "Motivational Stories",
        "Entertainment and Comedy",
    ]


def get_usa_topic_ideas(category="AI and Future Technology"):
    topic_library = {
        "AI and Future Technology": [
            "How AI May Change Everyday Life",
            "The Future of Artificial Intelligence",
            "AI Tools That Can Help Students",
            "How Smart Homes May Work in the Future",
            "Technology Trends to Watch in 2027",
            "How AI Is Changing Creative Work",
            "The Future of Digital Assistants",
            "Can Robots Help in Everyday Life?",
            "How Technology May Change Education",
            "The Future of Human and AI Collaboration",
        ],
        "Artificial Intelligence": [
            "What Is Generative AI?",
            "How AI Learns From Data",
            "AI in Everyday Applications",
            "How AI Helps Businesses",
            "Understanding AI Chatbots",
            "AI Myths and Facts",
            "How to Use AI Responsibly",
            "The Difference Between AI and Automation",
        ],
        "Future Gadgets": [
            "Smart Gadgets of the Future",
            "How Wearable Technology Is Evolving",
            "The Future of Smart Devices",
            "Useful Technology for Everyday Life",
            "How Connected Devices Work",
        ],
        "Science and Innovation": [
            "Amazing Scientific Innovations",
            "How New Technology Is Developed",
            "Science Discoveries Explained",
            "The Future of Clean Technology",
            "Innovations That May Change the World",
        ],
        "Robotics": [
            "How Modern Robots Work",
            "Robots in Everyday Life",
            "The Future of Service Robots",
            "Understanding Robot Sensors",
            "How Robotics Is Changing Manufacturing",
        ],
        "Space and Technology": [
            "How Satellites Help Everyday Life",
            "The Technology Behind Space Exploration",
            "How Space Telescopes Work",
            "The Future of Space Technology",
            "Robots Exploring Other Worlds",
        ],
        "Digital Lifestyle": [
            "Simple Ways to Stay Organized Online",
            "How Digital Tools Help Daily Life",
            "Understanding Smart Technology",
            "Useful Digital Habits",
            "How Technology Connects People",
        ],
        "Educational Explainers": [
            "Technology Explained in Simple Words",
            "How the Internet Works",
            "How Search Engines Work",
            "Understanding Cloud Computing",
            "What Is Digital Privacy?",
        ],
        "Motivational Stories": [
            "A Story About Learning New Skills",
            "The Power of Consistent Practice",
            "A Journey From Idea to Achievement",
            "Why Curiosity Matters",
            "Learning From Everyday Challenges",
        ],
        "Entertainment and Comedy": [
            "Funny Everyday Technology Moments",
            "When Smart Devices Get Confused",
            "A Comedy Story About Future Gadgets",
            "Funny AI Assistant Situations",
            "Technology Expectations vs Reality",
        ],
    }

    category = clean_text(category, 100)
    return topic_library.get(
        category,
        topic_library["AI and Future Technology"]
    )


def get_usa_posting_schedule(video_type="mixed"):
    # Suggested planning windows in US Eastern Time.
    # These are planning suggestions, not guaranteed best-performing times.
    schedule = {
        "shorts": [
            {
                "day": "Monday",
                "time": "12:00 PM ET",
                "content": "Quick technology fact"
            },
            {
                "day": "Wednesday",
                "time": "6:00 PM ET",
                "content": "AI tip or useful tool"
            },
            {
                "day": "Friday",
                "time": "5:00 PM ET",
                "content": "Future technology short"
            },
            {
                "day": "Sunday",
                "time": "11:00 AM ET",
                "content": "Weekly technology highlight"
            },
        ],
        "long": [
            {
                "day": "Tuesday",
                "time": "6:00 PM ET",
                "content": "Educational technology explainer"
            },
            {
                "day": "Thursday",
                "time": "6:00 PM ET",
                "content": "AI and future technology"
            },
            {
                "day": "Saturday",
                "time": "11:00 AM ET",
                "content": "Detailed weekly topic"
            },
        ],
    }

    if video_type == "shorts":
        return schedule["shorts"]

    if video_type == "long":
        return schedule["long"]

    return {
        "shorts": schedule["shorts"],
        "long": schedule["long"],
    }


def generate_usa_audience_plan(
    channel_name="My Technology Channel",
    category="AI and Future Technology",
    video_type="mixed",
    days=7,
    language="English"
):
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 7

    days = max(1, min(days, 30))

    topics = get_usa_topic_ideas(category)
    posting_schedule = get_usa_posting_schedule(video_type)

    if isinstance(posting_schedule, dict):
        schedule_items = (
            posting_schedule["shorts"]
            + posting_schedule["long"]
        )
    else:
        schedule_items = posting_schedule

    plan = []

    for index in range(days):
        topic = topics[index % len(topics)]
        schedule_item = schedule_items[index % len(schedule_items)]

        plan.append({
            "day_number": index + 1,
            "channel_name": clean_text(channel_name, 100),
            "audience": "USA",
            "language": normalize_language(language),
            "category": category,
            "video_type": video_type,
            "topic": topic,
            "suggested_day": schedule_item["day"],
            "suggested_time": schedule_item["time"],
            "time_zone": "US Eastern Time",
            "content_idea": schedule_item["content"],
            "title": topic,
            "description_idea": (
                f"Explore {topic.lower()} in this easy-to-follow "
                f"video. Subscribe for more technology content."
            ),
            "hashtags": [
                "#Technology",
                "#AI",
                "#FutureTech",
                "#Innovation",
                "#USA",
            ],
            "status": "planned",
        })

    return {
        "success": True,
        "channel_name": clean_text(channel_name, 100),
        "target_audience": "USA",
        "category": category,
        "language": normalize_language(language),
        "video_type": video_type,
        "total_days": days,
        "time_zone": "US Eastern Time",
        "posting_plan": plan,
        "note": (
            "Posting times are starting suggestions. "
            "Review YouTube Analytics and adjust them "
            "to your audience activity."
        ),
        "auto_publish": False,
    }


@app.route("/api/usa-planner/categories", methods=["GET"])
def api_usa_categories():
    return api_success({
        "categories": get_usa_content_categories()
    })


@app.route("/api/usa-planner/topics", methods=["GET"])
def api_usa_topics():
    category = request.args.get(
        "category",
        "AI and Future Technology"
    )

    return api_success({
        "category": category,
        "topics": get_usa_topic_ideas(category)
    })


@app.route("/api/usa-planner", methods=["GET", "POST"])
def api_usa_planner():
    if request.method == "GET":
        data = request.args.to_dict()
    else:
        data = get_request_json()

    channel_name = get_channel_name(data)
    category = clean_text(
        data.get("category", "AI and Future Technology"),
        100
    )
    video_type = clean_text(
        data.get("video_type", "mixed"),
        20
    ).lower()

    if video_type not in ("shorts", "long", "mixed"):
        video_type = "mixed"

    language = normalize_language(
        data.get("language", "English")
    )

    try:
        days = int(data.get("days", 7))
    except (TypeError, ValueError):
        days = 7

    result = generate_usa_audience_plan(
        channel_name=channel_name,
        category=category,
        video_type=video_type,
        days=days,
        language=language,
    )

    return api_success(result)


# END OF PART 9 OF 25
# NEXT: PART 10 - VILLAGE STORY MODE

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 10 OF 25 - VILLAGE STORY MODE
# ============================================================

VILLAGE_STORY_CATEGORIES = {
    "Village Life": [
        "A Beautiful Morning in an Indian Village",
        "A Peaceful Day in Village Life",
        "Life in a Traditional Indian Village",
        "Village Markets and Local Traditions",
        "The Beauty of Rural Life",
    ],
    "Farming": [
        "A Farmer's Daily Life",
        "A Day in the Fields",
        "Traditional Farming in India",
        "Modern Farming and New Technology",
        "The Importance of Agriculture",
    ],
    "Tractors": [
        "A Day With a Village Tractor",
        "Tractors and Farming Life",
        "The Role of Tractors in Rural India",
        "A Tractor Journey Through Village Roads",
        "Modern Machines in Indian Agriculture",
    ],
    "Family Stories": [
        "A Family Living in a Beautiful Village",
        "Grandparents and Childhood Memories",
        "The Value of Family Traditions",
        "A Village Family's Daily Routine",
        "A Story of Kindness and Togetherness",
    ],
    "Village Festivals": [
        "A Festival Celebration in an Indian Village",
        "Traditional Village Music and Celebrations",
        "Preparing for a Village Festival",
        "The Colours of Rural Festivals",
        "A Special Day in the Village",
    ],
    "Childhood Memories": [
        "Memories of Childhood in the Village",
        "Playing With Friends on Village Streets",
        "Summer Holidays at Grandparents' Home",
        "The Joy of Simple Village Life",
        "Remembering the Old Village Days",
    ],
}


def get_village_categories():
    return list(VILLAGE_STORY_CATEGORIES.keys())


def get_village_topic_ideas(category="Village Life"):
    category = clean_text(category, 100)

    return VILLAGE_STORY_CATEGORIES.get(
        category,
        VILLAGE_STORY_CATEGORIES["Village Life"]
    )


def generate_village_story(
    topic,
    channel_name="Village Life Stories",
    language="Hindi",
    duration=3,
    voice_gender="female",
):
    topic = clean_text(topic, 2000)

    if not topic:
        raise ValueError("Please enter a village story topic.")

    language = normalize_language(language)
    duration = normalize_duration(duration)

    voice_id = get_voice_id(language, voice_gender)

    project_data = {
        "channel_name": clean_text(channel_name, 100),
        "topic": topic,
        "language": language,
        "voice_gender": voice_gender,
        "voice_id": voice_id,
        "duration": duration,
        "aspect_ratio": "16:9",
        "audience": "India",
        "studio_mode": "village_story",
    }

    content = generate_project_content(project_data)

    content["story_mode"] = {
        "enabled": True,
        "category": "Village Life",
        "theme": topic,
        "language": language,
        "voice_gender": voice_gender,
        "voice_id": voice_id,
        "duration": duration,
    }

    return content


def generate_village_story_calendar(
    category="Village Life",
    days=7,
    language="Hindi",
):
    try:
        days = max(1, min(int(days), 30))
    except (TypeError, ValueError):
        days = 7

    topics = get_village_topic_ideas(category)
    calendar = []

    for index in range(days):
        topic = topics[index % len(topics)]

        calendar.append({
            "day_number": index + 1,
            "topic": topic,
            "language": normalize_language(language),
            "audience": "India",
            "video_type": "long" if index % 3 == 0 else "shorts",
            "title": topic,
            "description": (
                f"Enjoy this story about {topic.lower()} "
                "and the beauty of village life."
            ),
            "hashtags": [
                "#VillageLife",
                "#IndianVillage",
                "#VillageStories",
                "#RuralLife",
                "#India",
            ],
            "status": "planned",
        })

    return {
        "success": True,
        "category": category,
        "language": normalize_language(language),
        "total_days": days,
        "calendar": calendar,
        "auto_publish": False,
    }


@app.route("/api/village/categories", methods=["GET"])
def api_village_categories():
    return api_success({
        "categories": get_village_categories()
    })


@app.route("/api/village/topics", methods=["GET"])
def api_village_topics():
    category = request.args.get(
        "category",
        "Village Life"
    )

    return api_success({
        "category": category,
        "topics": get_village_topic_ideas(category)
    })


@app.route("/api/village/story", methods=["POST"])
def api_village_story():
    data = get_request_json()

    topic = get_topic(data)

    if not topic:
        return api_error(
            "Please enter a village story topic.",
            400
        )

    try:
        content = generate_village_story(
            topic=topic,
            channel_name=get_channel_name(data),
            language=data.get("language", "Hindi"),
            duration=data.get("duration", 3),
            voice_gender=data.get("voice_gender", "female"),
        )

        return api_success({
            "story": content,
            "message": "Village story generated successfully."
        })

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Village story generation failed")
        return api_error(
            "Could not generate village story.",
            500
        )


@app.route("/api/village/calendar", methods=["GET", "POST"])
def api_village_calendar():
    if request.method == "GET":
        data = request.args.to_dict()
    else:
        data = get_request_json()

    result = generate_village_story_calendar(
        category=data.get("category", "Village Life"),
        days=data.get("days", 7),
        language=data.get("language", "Hindi"),
    )

    return api_success(result)


# END OF PART 10 OF 25
# NEXT: PART 11 - FFMPEG VIDEO ENGINE

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 11 OF 25 - FFMPEG VIDEO ENGINE
# ============================================================

def find_ffmpeg():
    candidates = [
        os.environ.get("FFMPEG_PATH"),
        shutil.which("ffmpeg"),
        "/usr/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
    ]

    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate

    return shutil.which("ffmpeg")


def ffmpeg_available():
    return bool(find_ffmpeg())


def run_ffmpeg(command, timeout=1800):
    executable = find_ffmpeg()

    if not executable:
        raise RuntimeError(
            "FFmpeg is not installed or not available."
        )

    if not isinstance(command, list):
        raise ValueError("FFmpeg command must be a list.")

    full_command = [executable] + [
        str(item) for item in command
    ]

    result = subprocess.run(
        full_command,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )

    if result.returncode != 0:
        error_text = (
            result.stderr[-3000:]
            if result.stderr
            else "Unknown FFmpeg error."
        )

        raise RuntimeError(error_text)

    return result


def get_video_dimensions(aspect_ratio="16:9"):
    if aspect_ratio == "9:16":
        return 720, 1280

    if aspect_ratio == "1:1":
        return 1080, 1080

    return 1280, 720


def get_project_scene_visual(scene):
    video_path = scene.get("video_path")
    image_path = scene.get("image_path")

    if video_path and file_exists(video_path):
        return video_path, "video"

    if image_path and file_exists(image_path):
        return image_path, "image"

    return None, None


def get_project_scene_audio(scene):
    audio_path = scene.get("audio_path")

    if audio_path and file_exists(audio_path):
        return audio_path

    return None


def build_scene_video(
    visual_path,
    output_path,
    duration=5,
    aspect_ratio="16:9",
    audio_path=None,
):
    if not visual_path or not file_exists(visual_path):
        raise FileNotFoundError(
            "Scene image or video file was not found."
        )

    width, height = get_video_dimensions(aspect_ratio)

    duration = max(2, min(int(duration), 120))

    os.makedirs(
        os.path.dirname(output_path),
        exist_ok=True
    )

    command = [
        "-y",
        "-loop", "1",
        "-i", visual_path,
    ]

    if audio_path and file_exists(audio_path):
        command += ["-i", audio_path]

    command += [
        "-t", str(duration),
        "-vf",
        (
            f"scale={width}:{height}:"
            "force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,format=yuv420p"
        ),
        "-r", "24",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
    ]

    if audio_path and file_exists(audio_path):
        command += [
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:a", "aac",
            "-b:a", "128k",
            "-shortest",
        ]
    else:
        command += [
            "-an",
        ]

    command += [
        "-movflags", "+faststart",
        output_path,
    ]

    run_ffmpeg(command)

    if not file_exists(output_path):
        raise RuntimeError(
            "Scene video output was not created."
        )

    return output_path


def build_video_from_project(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = get_project_scenes(project_id)

    if not scenes:
        raise ValueError("No scenes found in this project.")

    visual_scenes = []

    for scene in scenes:
        visual_path, visual_type = get_project_scene_visual(scene)

        if visual_path:
            visual_scenes.append({
                "scene": scene,
                "visual_path": visual_path,
                "visual_type": visual_type,
                "audio_path": get_project_scene_audio(scene),
            })

    if not visual_scenes:
        raise ValueError(
            "No uploaded scene images or videos found. "
            "Upload media before exporting the final video."
        )

    project_folder = make_project_folder(project_id)

    render_folder = os.path.join(
        project_folder,
        "rendered_scenes"
    )

    os.makedirs(render_folder, exist_ok=True)

    output_path = os.path.join(
        OUTPUT_DIR,
        f"{safe_filename(project_id)}_final.mp4"
    )

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    width, height = get_video_dimensions(
        project.get("aspect_ratio", "16:9")
    )

    scene_files = []

    for index, item in enumerate(visual_scenes, start=1):
        scene = item["scene"]
        visual_path = item["visual_path"]
        audio_path = item["audio_path"]

        scene_duration = scene.get(
            "duration_seconds",
            5
        ) or 5

        scene_output = os.path.join(
            render_folder,
            f"scene_{index:03d}.mp4"
        )

        if item["visual_type"] == "image":
            build_scene_video(
                visual_path=visual_path,
                output_path=scene_output,
                duration=scene_duration,
                aspect_ratio=project.get(
                    "aspect_ratio",
                    "16:9"
                ),
                audio_path=audio_path,
            )

        else:
            # Normalize uploaded video and preserve its
            # original sound when no scene narration exists.
            command = [
                "-y",
                "-i", visual_path,
            ]

            if audio_path and file_exists(audio_path):
                command += ["-i", audio_path]

            command += [
                "-vf",
                (
                    f"scale={width}:{height}:"
                    "force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
                    "setsar=1,format=yuv420p"
                ),
                "-r", "24",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "23",
            ]

            if audio_path and file_exists(audio_path):
                command += [
                    "-map", "0:v:0",
                    "-map", "1:a:0",
                    "-c:a", "aac",
                    "-b:a", "128k",
                ]
            else:
                command += [
                    "-map", "0:v:0",
                    "-map", "0:a?",
                    "-c:a", "aac",
                    "-b:a", "128k",
                ]

            command += [
                "-movflags", "+faststart",
                scene_output,
            ]

            run_ffmpeg(command)

        scene_files.append(scene_output)

    concat_file = os.path.join(
        render_folder,
        "concat_list.txt"
    )

    with open(
        concat_file,
        "w",
        encoding="utf-8"
    ) as file:
        for scene_file in scene_files:
            safe_path = os.path.abspath(
                scene_file
            ).replace("\\", "/")

            safe_path = safe_path.replace("'", "'\\''")

            file.write(
                f"file '{safe_path}'\n"
            )

    run_ffmpeg([
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", concat_file,
        "-c", "copy",
        "-movflags", "+faststart",
        output_path,
    ])

    if not file_exists(output_path):
        raise RuntimeError(
            "Final MP4 file was not created."
        )

    return {
        "success": True,
        "project_id": project_id,
        "video_path": output_path,
        "file_name": os.path.basename(output_path),
        "file_size": get_file_size(output_path),
        "scene_count": len(scene_files),
        "width": width,
        "height": height,
        "format": "mp4",
    }


@app.route(
    "/api/projects/<project_id>/video/render",
    methods=["POST"]
)
def api_render_project_video(project_id):
    if not get_project(project_id):
        return api_error("Project not found.", 404)

    if not ffmpeg_available():
        return api_error(
            "FFmpeg is not available on this server.",
            503
        )

    try:
        result = build_video_from_project(project_id)

        return api_success({
            "video": result,
            "message": "Final video rendered successfully."
        })

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception(
            "Final video rendering failed"
        )

        return api_error(
            "Video rendering failed. Check uploaded media and server logs.",
            500
        )


@app.route(
    "/api/projects/<project_id>/video/download",
    methods=["GET"]
)
def api_download_project_video(project_id):
    if not get_project(project_id):
        return api_error("Project not found.", 404)

    output_path = os.path.join(
        OUTPUT_DIR,
        f"{safe_filename(project_id)}_final.mp4"
    )

    if not file_exists(output_path):
        return api_error(
            "Final video is not available yet. Render it first.",
            404
        )

    return send_file(
        output_path,
        as_attachment=True,
        download_name=f"{safe_filename(project_id)}_final.mp4",
        mimetype="video/mp4",
    )


# END OF PART 11 OF 25
# NEXT: PART 12 - BACKGROUND RENDER TASKS AND PROGRESS

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 12 OF 25 - BACKGROUND RENDER TASKS AND PROGRESS
# ============================================================

RENDER_TASKS_LOCK = threading.RLock()
RENDER_TASKS = {}


def create_render_task(project_id):
    task_id = make_id()

    task = {
        "task_id": task_id,
        "project_id": project_id,
        "task_type": "video_render",
        "status": "pending",
        "progress": 0,
        "message": "Waiting for rendering to start.",
        "result": None,
        "error": None,
        "created_at": utc_now(),
        "started_at": None,
        "completed_at": None,
    }

    with RENDER_TASKS_LOCK:
        RENDER_TASKS[task_id] = task

    return dict(task)


def update_render_task(task_id, **updates):
    with RENDER_TASKS_LOCK:
        task = RENDER_TASKS.get(task_id)

        if not task:
            return None

        task.update(updates)
        return dict(task)


def get_render_task(task_id):
    with RENDER_TASKS_LOCK:
        task = RENDER_TASKS.get(task_id)

        if not task:
            return None

        return dict(task)


def list_render_tasks(project_id=None):
    with RENDER_TASKS_LOCK:
        tasks = list(RENDER_TASKS.values())

    if project_id:
        tasks = [
            task for task in tasks
            if task.get("project_id") == project_id
        ]

    tasks.sort(
        key=lambda item: item.get("created_at", ""),
        reverse=True
    )

    return tasks[:100]


def run_render_task(task_id, project_id):
    update_render_task(
        task_id,
        status="running",
        progress=5,
        message="Preparing project for rendering.",
        started_at=utc_now(),
    )

    try:
        update_render_task(
            task_id,
            progress=20,
            message="Processing scenes and media files.",
        )

        result = build_video_from_project(project_id)

        update_render_task(
            task_id,
            status="completed",
            progress=100,
            message="Final video rendering completed.",
            result=result,
            completed_at=utc_now(),
        )

    except Exception as exc:
        app.logger.exception(
            "Background render task failed: %s",
            task_id
        )

        update_render_task(
            task_id,
            status="failed",
            progress=0,
            message="Video rendering failed.",
            error=str(exc)[:1000],
            completed_at=utc_now(),
        )


def start_render_task(project_id):
    if not get_project(project_id):
        raise ValueError("Project not found.")

    if not ffmpeg_available():
        raise RuntimeError(
            "FFmpeg is not available on this server."
        )

    with RENDER_TASKS_LOCK:
        running_count = sum(
            1 for task in RENDER_TASKS.values()
            if task.get("status") in ("pending", "running")
        )

    if running_count >= 2:
        raise RuntimeError(
            "Two rendering tasks are already running. "
            "Please wait for one to finish."
        )

    task = create_render_task(project_id)

    worker = threading.Thread(
        target=run_render_task,
        args=(
            task["task_id"],
            project_id,
        ),
        daemon=True,
    )

    worker.start()

    return task


@app.route(
    "/api/projects/<project_id>/video/render/start",
    methods=["POST"]
)
def api_start_background_render(project_id):
    try:
        task = start_render_task(project_id)

        return api_success({
            "task": task,
            "message": "Video rendering task started."
        }, 202)

    except ValueError as exc:
        return api_error(str(exc), 404)

    except RuntimeError as exc:
        return api_error(str(exc), 503)

    except Exception:
        app.logger.exception(
            "Could not start background render."
        )

        return api_error(
            "Could not start video rendering.",
            500
        )


@app.route(
    "/api/render/tasks/<task_id>",
    methods=["GET"]
)
def api_get_render_task(task_id):
    task = get_render_task(task_id)

    if not task:
        return api_error(
            "Render task not found.",
            404
        )

    return api_success({
        "task": task
    })


@app.route(
    "/api/projects/<project_id>/render/tasks",
    methods=["GET"]
)
def api_list_project_render_tasks(project_id):
    if not get_project(project_id):
        return api_error(
            "Project not found.",
            404
        )

    return api_success({
        "tasks": list_render_tasks(project_id)
    })


@app.route(
    "/api/render/tasks",
    methods=["GET"]
)
def api_list_all_render_tasks():
    return api_success({
        "tasks": list_render_tasks()
    })


# END OF PART 12 OF 25
# NEXT: PART 13 - THUMBNAIL PROMPT STUDIO

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 13 OF 25 - THUMBNAIL PROMPT STUDIO
# ============================================================

THUMBNAIL_STYLES = [
    "Cinematic",
    "Modern Technology",
    "Village Documentary",
    "Bright and Colorful",
    "Minimal Professional",
    "Futuristic",
    "Educational",
]


def get_thumbnail_style(style):
    style = clean_text(style, 80)

    for available_style in THUMBNAIL_STYLES:
        if available_style.lower() == style.lower():
            return available_style

    return "Cinematic"


def generate_thumbnail_package(
    topic,
    channel_name="My YouTube Channel",
    language="English",
    style="Cinematic",
    aspect_ratio="16:9",
):
    topic = clean_text(topic, 2000)

    if not topic:
        raise ValueError(
            "Please enter a video topic."
        )

    language = normalize_language(language)
    style = get_thumbnail_style(style)

    if aspect_ratio not in ("16:9", "9:16", "1:1"):
        aspect_ratio = "16:9"

    thumbnail_text = {
        "English": "THE FUTURE IS HERE!",
        "Hindi": "भविष्य अब सामने है!",
    }

    suggested_text = thumbnail_text.get(
        language,
        thumbnail_text["English"]
    )

    prompt = (
        "Create a professional YouTube thumbnail. "
        f"Main topic: {topic}. "
        f"Channel: {clean_text(channel_name, 100)}. "
        f"Visual style: {style}. "
        f"Aspect ratio: {aspect_ratio}. "
        "Use one clear central subject, strong visual contrast, "
        "balanced composition, attractive lighting, "
        "clear background separation and professional quality. "
        "Keep important visual elements inside the frame. "
        "Avoid watermarks, logos and unnecessary clutter. "
        "Do not include unreadable or distorted text."
    )

    return {
        "success": True,
        "topic": topic,
        "channel_name": clean_text(channel_name, 100),
        "language": language,
        "style": style,
        "aspect_ratio": aspect_ratio,
        "suggested_thumbnail_text": suggested_text,
        "image_prompt": prompt,
        "image_provider": PROVIDER_CONFIG.get(
            "image_provider",
            "not_configured"
        ),
        "image_generated": False,
        "message": (
            "Thumbnail prompt is ready. "
            "Connect an image provider or use the prompt "
            "with an image generation service to create the image."
        ),
    }


@app.route(
    "/api/thumbnail/styles",
    methods=["GET"]
)
def api_thumbnail_styles():
    return api_success({
        "styles": THUMBNAIL_STYLES
    })


@app.route(
    "/api/thumbnail/generate",
    methods=["POST"]
)
def api_generate_thumbnail():
    data = get_request_json()

    topic = get_topic(data)

    if not topic:
        return api_error(
            "Please enter a video topic.",
            400
        )

    try:
        result = generate_thumbnail_package(
            topic=topic,
            channel_name=get_channel_name(data),
            language=data.get("language", "English"),
            style=data.get("style", "Cinematic"),
            aspect_ratio=data.get(
                "aspect_ratio",
                "16:9"
            ),
        )

        return api_success({
            "thumbnail": result
        })

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception(
            "Thumbnail prompt generation failed."
        )

        return api_error(
            "Could not generate thumbnail prompt.",
            500
        )


# END OF PART 13 OF 25
# NEXT: PART 14 - IMAGE PROMPT STUDIO

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 14 OF 25 - IMAGE PROMPT STUDIO
# ============================================================

IMAGE_PROMPT_STYLES = [
    "Cinematic Realistic",
    "Photorealistic",
    "3D Animation",
    "Digital Art",
    "Documentary",
    "Futuristic",
    "Village Photography",
    "Fantasy Illustration",
]


def normalize_image_style(style):
    style = clean_text(style, 80)

    for available in IMAGE_PROMPT_STYLES:
        if available.lower() == style.lower():
            return available

    return "Cinematic Realistic"


def generate_image_prompt_package(
    topic,
    scene_description="",
    style="Cinematic Realistic",
    aspect_ratio="16:9",
    language="English",
    scene_number=1,
):
    topic = clean_text(topic, 2000)
    scene_description = clean_text(
        scene_description,
        2000
    )

    if not topic:
        raise ValueError(
            "Please enter a topic."
        )

    style = normalize_image_style(style)
    language = normalize_language(language)

    if aspect_ratio not in ("16:9", "9:16", "1:1"):
        aspect_ratio = "16:9"

    try:
        scene_number = max(
            1,
            min(int(scene_number), 100)
        )
    except (TypeError, ValueError):
        scene_number = 1

    description = (
        scene_description
        if scene_description
        else topic
    )

    prompt = (
        f"Create a high-quality image for scene {scene_number}. "
        f"Main topic: {topic}. "
        f"Scene description: {description}. "
        f"Art style: {style}. "
        f"Aspect ratio: {aspect_ratio}. "
        "Use professional composition, realistic lighting, "
        "clear subject focus, rich environmental details, "
        "natural colors and visually consistent storytelling. "
        "Keep the main subject fully inside the frame. "
        "No watermark, no random letters, no unwanted captions, "
        "no distorted objects and no unnecessary logos."
    )

    return {
        "success": True,
        "topic": topic,
        "scene_number": scene_number,
        "scene_description": description,
        "style": style,
        "aspect_ratio": aspect_ratio,
        "language": language,
        "image_prompt": prompt,
        "negative_prompt": (
            "watermark, blurry image, distorted objects, "
            "unwanted text, random letters, duplicate subjects, "
            "poor composition, low resolution"
        ),
        "image_provider": PROVIDER_CONFIG.get(
            "image_provider",
            "not_configured"
        ),
        "image_generated": False,
    }


def generate_project_image_prompts(
    project_id,
    style="Cinematic Realistic",
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = get_project_scenes(project_id)

    if not scenes:
        raise ValueError("No scenes found.")

    prompts = []

    for scene in scenes:
        description = (
            scene.get("image_prompt")
            or scene.get("title")
            or scene.get("narration")
            or project.get("topic")
        )

        result = generate_image_prompt_package(
            topic=project.get("topic", ""),
            scene_description=description,
            style=style,
            aspect_ratio=project.get(
                "aspect_ratio",
                "16:9"
            ),
            language=project.get(
                "language",
                "English"
            ),
            scene_number=scene.get(
                "scene_number",
                1
            ),
        )

        prompts.append({
            "scene_id": scene.get("id"),
            "scene_number": scene.get("scene_number"),
            "title": scene.get("title"),
            "image_prompt": result["image_prompt"],
            "negative_prompt": result["negative_prompt"],
        })

    return {
        "success": True,
        "project_id": project_id,
        "total_scenes": len(prompts),
        "prompts": prompts,
        "image_generated": False,
    }


@app.route(
    "/api/image-prompts/styles",
    methods=["GET"]
)
def api_image_prompt_styles():
    return api_success({
        "styles": IMAGE_PROMPT_STYLES
    })


@app.route(
    "/api/image-prompts/generate",
    methods=["POST"]
)
def api_generate_image_prompt():
    data = get_request_json()

    topic = get_topic(data)

    if not topic:
        return api_error(
            "Please enter a topic.",
            400
        )

    try:
        result = generate_image_prompt_package(
            topic=topic,
            scene_description=data.get(
                "scene_description",
                ""
            ),
            style=data.get(
                "style",
                "Cinematic Realistic"
            ),
            aspect_ratio=data.get(
                "aspect_ratio",
                "16:9"
            ),
            language=data.get(
                "language",
                "English"
            ),
            scene_number=data.get(
                "scene_number",
                1
            ),
        )

        return api_success({
            "image_prompt": result
        })

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception(
            "Image prompt generation failed."
        )

        return api_error(
            "Could not generate image prompt.",
            500
        )


@app.route(
    "/api/projects/<project_id>/image-prompts",
    methods=["GET"]
)
def api_project_image_prompts(project_id):
    try:
        result = generate_project_image_prompts(
            project_id
        )

        return api_success(result)

    except ValueError as exc:
        return api_error(str(exc), 404)

    except Exception:
        app.logger.exception(
            "Project image prompt generation failed."
        )

        return api_error(
            "Could not generate project image prompts.",
            500
        )


# END OF PART 14 OF 25
# NEXT: PART 15 - SEO ASSISTANT

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 15 OF 25 - YOUTUBE SEO ASSISTANT
# ============================================================

def extract_keywords(topic, limit=20):
    topic = clean_text(topic, 2000)

    stop_words = {
        "the", "and", "for", "with", "from",
        "this", "that", "what", "when", "where",
        "your", "about", "into", "will", "are",
        "was", "how", "can", "you", "our",
        "में", "और", "का", "की", "के", "है",
        "यह", "एक", "से", "को", "पर", "क्या",
    }

    words = re.findall(
        r"[A-Za-z0-9]+|[\u0900-\u097F]+",
        topic.lower()
    )

    keywords = []
    seen = set()

    for word in words:
        if word in stop_words or len(word) < 2:
            continue

        if word not in seen:
            seen.add(word)
            keywords.append(word)

        if len(keywords) >= limit:
            break

    return keywords


def build_seo_title(topic, language="English"):
    topic = clean_text(topic, 2000)

    if language == "Hindi":
        return f"{topic} | जानिए पूरी जानकारी"

    return f"{topic} | Complete Guide"


def build_seo_description(
    topic,
    channel_name,
    language="English",
):
    topic = clean_text(topic, 2000)
    channel_name = clean_text(channel_name, 100)

    if language == "Hindi":
        return (
            f"इस वीडियो में हम {topic} के बारे में "
            "आसान भाषा में जानकारी देंगे।\n\n"
            "वीडियो पसंद आए तो लाइक करें और चैनल "
            "सब्सक्राइब करें।\n\n"
            f"Channel: {channel_name}\n"
            "#Hindi #Knowledge #YouTube"
        )

    return (
        f"In this video, we explore {topic} "
        "with simple explanations and useful information.\n\n"
        "If you enjoy this video, please like, "
        "comment and subscribe for more content.\n\n"
        f"Channel: {channel_name}\n"
        "#Technology #Education #YouTube"
    )


def generate_seo_package(
    topic,
    channel_name="My YouTube Channel",
    language="English",
    category="Education",
):
    topic = clean_text(topic, 2000)

    if not topic:
        raise ValueError(
            "Please enter a video topic."
        )

    language = normalize_language(language)

    category = clean_text(
        category,
        100
    )

    title = build_seo_title(
        topic,
        language
    )

    description = build_seo_description(
        topic,
        channel_name,
        language
    )

    keywords = extract_keywords(
        topic,
        limit=20
    )

    common_tags = [
        "YouTube",
        "New Video",
        "Educational Video",
        "Knowledge",
        "Explained",
    ]

    if language == "Hindi":
        common_tags += [
            "Hindi Video",
            "Hindi Knowledge",
            "भारत",
        ]
    else:
        common_tags += [
            "English Video",
            "USA Audience",
            "Technology",
        ]

    tags = list(dict.fromkeys(
        keywords + common_tags
    ))

    hashtags = [
        "#YouTube",
        "#Knowledge",
        "#Education",
    ]

    if "ai" in topic.lower():
        hashtags += [
            "#AI",
            "#ArtificialIntelligence",
            "#FutureTechnology",
        ]

    if "village" in topic.lower():
        hashtags += [
            "#VillageLife",
            "#IndianVillage",
            "#RuralLife",
        ]

    thumbnail_titles = [
        topic[:55],
        "What You Need to Know",
        "Complete Guide",
    ]

    return {
        "success": True,
        "channel_name": clean_text(
            channel_name,
            100
        ),
        "topic": topic,
        "language": language,
        "category": category,
        "seo_title": title,
        "description": description,
        "keywords": keywords,
        "tags": tags[:30],
        "hashtags": list(dict.fromkeys(hashtags)),
        "thumbnail_title_suggestions": thumbnail_titles,
        "suggested_filename": safe_filename(
            title
        ) + ".mp4",
        "seo_score": None,
        "score_note": (
            "No real YouTube ranking score is available. "
            "Review title, description and audience response "
            "in YouTube Analytics."
        ),
    }


@app.route(
    "/api/seo/generate",
    methods=["POST"]
)
def api_generate_seo():
    data = get_request_json()

    topic = get_topic(data)

    if not topic:
        return api_error(
            "Please enter a video topic.",
            400
        )

    try:
        result = generate_seo_package(
            topic=topic,
            channel_name=get_channel_name(data),
            language=data.get(
                "language",
                "English"
            ),
            category=data.get(
                "category",
                "Education"
            ),
        )

        return api_success({
            "seo": result
        })

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception(
            "SEO generation failed."
        )

        return api_error(
            "Could not generate SEO package.",
            500
        )


# END OF PART 15 OF 25
# NEXT: PART 16 - YOUTUBE SHORTS PLANNER

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 16 OF 25 - YOUTUBE SHORTS PLANNER
# ============================================================

SHORTS_DURATIONS = [15, 30, 60]


def generate_shorts_script(
    topic,
    duration=30,
    language="English",
):
    topic = clean_text(topic, 2000)

    if not topic:
        raise ValueError(
            "Please enter a Shorts topic."
        )

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        duration = 30

    if duration not in SHORTS_DURATIONS:
        duration = 30

    language = normalize_language(language)

    if language == "Hindi":
        hook = f"क्या आप जानते हैं? {topic}"
        main_content = (
            f"आज हम जानेंगे {topic} के बारे में। "
            "यह विषय बहुत दिलचस्प है और इससे हमें "
            "नई जानकारी मिलती है। इसे समझना आसान है।"
        )
        ending = (
            "ऐसी ही जानकारी के लिए चैनल को "
            "सब्सक्राइब जरूर करें!"
        )
    else:
        hook = f"Did you know this about {topic}?"
        main_content = (
            f"Today, let's explore {topic}. "
            "This is an interesting subject with "
            "useful ideas worth understanding. "
            "Here is one important thing to remember."
        )
        ending = (
            "Follow for more interesting videos "
            "and subscribe for more!"
        )

    if duration == 15:
        narration = f"{hook} {ending}"
    elif duration == 30:
        narration = f"{hook} {main_content} {ending}"
    else:
        narration = (
            f"{hook} {main_content} "
            f"{main_content} {ending}"
        )

    return {
        "topic": topic,
        "duration": duration,
        "language": language,
        "aspect_ratio": "9:16",
        "hook": hook,
        "main_content": main_content,
        "ending": ending,
        "full_script": narration,
        "estimated_duration_seconds": duration,
    }


def generate_shorts_scene_plan(
    topic,
    duration=30,
    language="English",
):
    script = generate_shorts_script(
        topic=topic,
        duration=duration,
        language=language,
    )

    duration = script["duration"]

    if duration == 15:
        scene_count = 3
    elif duration == 30:
        scene_count = 4
    else:
        scene_count = 6

    scene_duration = duration / scene_count

    scenes = []

    for index in range(scene_count):
        scene_number = index + 1

        if index == 0:
            scene_title = "Opening Hook"
            narration = script["hook"]
        elif index == scene_count - 1:
            scene_title = "Call to Action"
            narration = script["ending"]
        else:
            scene_title = f"Main Content {scene_number}"
            narration = script["main_content"]

        scenes.append({
            "scene_number": scene_number,
            "title": scene_title,
            "narration": narration,
            "duration_seconds": round(
                scene_duration,
                2
            ),
            "aspect_ratio": "9:16",
            "image_prompt": generate_image_prompt(
                topic,
                scene_number,
                scene_title,
            ),
        })

    return {
        "success": True,
        "topic": script["topic"],
        "duration": duration,
        "aspect_ratio": "9:16",
        "total_scenes": scene_count,
        "script": script,
        "scenes": scenes,
    }


def generate_shorts_package(
    topic,
    channel_name="My YouTube Channel",
    duration=30,
    language="English",
):
    scene_plan = generate_shorts_scene_plan(
        topic=topic,
        duration=duration,
        language=language,
    )

    seo = generate_seo_package(
        topic=topic,
        channel_name=channel_name,
        language=language,
        category="Shorts",
    )

    return {
        "success": True,
        "channel_name": clean_text(
            channel_name,
            100
        ),
        "video_type": "YouTube Shorts",
        "aspect_ratio": "9:16",
        "script": scene_plan["script"],
        "scenes": scene_plan["scenes"],
        "seo": seo,
        "video_generated": False,
        "message": (
            "Shorts script and scene plan are ready. "
            "Upload media and render to create the MP4."
        ),
    }


@app.route(
    "/api/shorts/durations",
    methods=["GET"]
)
def api_shorts_durations():
    return api_success({
        "durations": SHORTS_DURATIONS
    })


@app.route(
    "/api/shorts/generate",
    methods=["POST"]
)
def api_generate_shorts():
    data = get_request_json()

    topic = get_topic(data)

    if not topic:
        return api_error(
            "Please enter a Shorts topic.",
            400
        )

    try:
        result = generate_shorts_package(
            topic=topic,
            channel_name=get_channel_name(data),
            duration=data.get("duration", 30),
            language=data.get(
                "language",
                "English"
            ),
        )

        return api_success({
            "shorts": result
        })

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception(
            "Shorts generation failed."
        )

        return api_error(
            "Could not generate Shorts package.",
            500
        )


# END OF PART 16 OF 25
# NEXT: PART 17 - PROJECT BACKUP AND RESTORE

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 17 OF 25 - PROJECT BACKUP AND RESTORE
# ============================================================

import zipfile
import tempfile


BACKUP_ALLOWED_FOLDERS = [
    "audio",
    "video",
    "images",
    "output",
]


def create_database_backup(destination):
    os.makedirs(
        os.path.dirname(destination),
        exist_ok=True
    )

    source_db = sqlite3.connect(
        DATABASE_PATH,
        timeout=30
    )

    backup_db = sqlite3.connect(
        destination,
        timeout=30
    )

    try:
        source_db.backup(backup_db)
    finally:
        backup_db.close()
        source_db.close()

    return destination


def create_full_backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)

    backup_id = make_id()

    backup_name = (
        f"youtube_ai_studio_backup_{backup_id}.zip"
    )

    backup_path = os.path.join(
        BACKUP_DIR,
        backup_name
    )

    temp_folder = tempfile.mkdtemp(
        prefix="studio_backup_"
    )

    try:
        database_copy = os.path.join(
            temp_folder,
            "studio_database.sqlite3"
        )

        create_database_backup(database_copy)

        with zipfile.ZipFile(
            backup_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
        ) as archive:

            archive.write(
                database_copy,
                arcname="database/studio_database.sqlite3"
            )

            for folder_name in BACKUP_ALLOWED_FOLDERS:
                folder_path = os.path.join(
                    BASE_DIR,
                    folder_name
                )

                if not os.path.isdir(folder_path):
                    continue

                for root, _, files in os.walk(folder_path):
                    for filename in files:
                        full_path = os.path.join(
                            root,
                            filename
                        )

                        relative_path = os.path.relpath(
                            full_path,
                            BASE_DIR
                        )

                        archive.write(
                            full_path,
                            arcname=relative_path.replace(
                                "\\",
                                "/"
                            )
                        )

        return {
            "success": True,
            "backup_id": backup_id,
            "file_name": backup_name,
            "file_path": backup_path,
            "file_size": get_file_size(backup_path),
            "created_at": utc_now(),
        }

    finally:
        shutil.rmtree(
            temp_folder,
            ignore_errors=True
        )


def list_backup_files():
    os.makedirs(BACKUP_DIR, exist_ok=True)

    backups = []

    for filename in os.listdir(BACKUP_DIR):
        if not filename.lower().endswith(".zip"):
            continue

        full_path = os.path.join(
            BACKUP_DIR,
            filename
        )

        if not os.path.isfile(full_path):
            continue

        backups.append({
            "file_name": filename,
            "file_size": get_file_size(full_path),
            "created_at": datetime.fromtimestamp(
                os.path.getmtime(full_path)
            ).isoformat(),
        })

    backups.sort(
        key=lambda item: item["created_at"],
        reverse=True
    )

    return backups


def validate_backup_archive(archive):
    names = archive.namelist()

    if not names:
        raise ValueError("Backup ZIP is empty.")

    if len(names) > 10000:
        raise ValueError(
            "Backup contains too many files."
        )

    database_found = False
    total_size = 0

    for item in archive.infolist():
        name = item.filename.replace("\\", "/")

        if name.startswith("/"):
            raise ValueError(
                "Unsafe absolute file path in backup."
            )

        parts = name.split("/")

        if ".." in parts:
            raise ValueError(
                "Unsafe path detected in backup."
            )

        if item.is_dir():
            continue

        total_size += item.file_size

        if total_size > 1024 * 1024 * 1024:
            raise ValueError(
                "Backup is larger than the allowed 1 GB."
            )

        if name == "database/studio_database.sqlite3":
            database_found = True

        allowed = (
            name.startswith("database/")
            or any(
                name.startswith(folder + "/")
                for folder in BACKUP_ALLOWED_FOLDERS
            )
        )

        if not allowed:
            raise ValueError(
                "Backup contains an unsupported file path."
            )

    if not database_found:
        raise ValueError(
            "Database file is missing from backup."
        )

    return True


def restore_full_backup(backup_path):
    if not file_exists(backup_path):
        raise FileNotFoundError(
            "Backup file not found."
        )

    staging_folder = tempfile.mkdtemp(
        prefix="studio_restore_"
    )

    try:
        with zipfile.ZipFile(
            backup_path,
            "r"
        ) as archive:

            validate_backup_archive(archive)

            archive.extractall(staging_folder)

        restored_database = os.path.join(
            staging_folder,
            "database",
            "studio_database.sqlite3"
        )

        check_db = sqlite3.connect(
            restored_database
        )

        try:
            integrity = check_db.execute(
                "PRAGMA integrity_check"
            ).fetchone()

            if not integrity or integrity[0] != "ok":
                raise ValueError(
                    "Backup database integrity check failed."
                )

            tables = {
                row[0]
                for row in check_db.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table'"
                ).fetchall()
            }

            required_tables = {
                "projects",
                "scenes",
                "media_files",
            }

            if not required_tables.issubset(tables):
                raise ValueError(
                    "Backup database schema is incomplete."
                )

        finally:
            check_db.close()

        # Copy media files into their matching directories.
        restored_folders = []

        for folder_name in BACKUP_ALLOWED_FOLDERS:
            source_folder = os.path.join(
                staging_folder,
                folder_name
            )

            if not os.path.isdir(source_folder):
                continue

            destination_folder = os.path.join(
                BASE_DIR,
                folder_name
            )

            os.makedirs(
                destination_folder,
                exist_ok=True
            )

            for root, _, files in os.walk(source_folder):
                for filename in files:
                    source_file = os.path.join(
                        root,
                        filename
                    )

                    relative = os.path.relpath(
                        source_file,
                        source_folder
                    )

                    destination_file = os.path.join(
                        destination_folder,
                        relative
                    )

                    os.makedirs(
                        os.path.dirname(destination_file),
                        exist_ok=True
                    )

                    shutil.copy2(
                        source_file,
                        destination_file
                    )

            restored_folders.append(folder_name)

        # Keep the current database as a safety copy.
        safety_database = os.path.join(
            BACKUP_DIR,
            f"before_restore_{make_id()}.sqlite3"
        )

        create_database_backup(safety_database)

        # Restore SQLite data through SQLite backup API.
        source_connection = sqlite3.connect(
            restored_database,
            timeout=30
        )

        destination_connection = sqlite3.connect(
            DATABASE_PATH,
            timeout=30
        )

        try:
            source_connection.backup(
                destination_connection
            )
        finally:
            destination_connection.close()
            source_connection.close()

        return {
            "success": True,
            "message": "Backup restored successfully.",
            "restored_folders": restored_folders,
            "database_restored": True,
            "safety_database": os.path.basename(
                safety_database
            ),
        }

    finally:
        shutil.rmtree(
            staging_folder,
            ignore_errors=True
        )


@app.route(
    "/api/backup/create",
    methods=["POST"]
)
def api_create_backup():
    try:
        result = create_full_backup()

        return api_success({
            "backup": {
                "backup_id": result["backup_id"],
                "file_name": result["file_name"],
                "file_size": result["file_size"],
                "created_at": result["created_at"],
            },
            "message": "Full backup created successfully.",
        })

    except Exception:
        app.logger.exception(
            "Backup creation failed."
        )

        return api_error(
            "Could not create backup.",
            500
        )


@app.route(
    "/api/backup/list",
    methods=["GET"]
)
def api_list_backups():
    return api_success({
        "backups": list_backup_files()
    })


@app.route(
    "/api/backup/download/<filename>",
    methods=["GET"]
)
def api_download_backup(filename):
    filename = os.path.basename(filename)

    if not filename.endswith(".zip"):
        return api_error(
            "Invalid backup filename.",
            400
        )

    backup_path = os.path.join(
        BACKUP_DIR,
        filename
    )

    if not file_exists(backup_path):
        return api_error(
            "Backup not found.",
            404
        )

    return send_file(
        backup_path,
        as_attachment=True,
        download_name=filename,
        mimetype="application/zip",
    )


@app.route(
    "/api/backup/restore",
    methods=["POST"]
)
def api_restore_backup():
    uploaded_file = request.files.get("backup_file")

    if not uploaded_file:
        return api_error(
            "Please upload a backup ZIP file.",
            400
        )

    if not uploaded_file.filename.lower().endswith(".zip"):
        return api_error(
            "Only ZIP backup files are accepted.",
            400
        )

    temporary_path = os.path.join(
        TEMP_DIR,
        f"restore_{make_id()}.zip"
    )

    os.makedirs(
        TEMP_DIR,
        exist_ok=True
    )

    try:
        uploaded_file.save(temporary_path)

        if get_file_size(temporary_path) > 1024 * 1024 * 1024:
            return api_error(
                "Backup ZIP exceeds the 1 GB limit.",
                413
            )

        result = restore_full_backup(
            temporary_path
        )

        return api_success({
            "restore": result
        })

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception(
            "Backup restore failed."
        )

        return api_error(
            "Could not restore backup.",
            500
        )

    finally:
        if file_exists(temporary_path):
            os.remove(temporary_path)


# END OF PART 17 OF 25
# NEXT: PART 18 - DATABASE MIGRATIONS AND INTEGRITY

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 18 OF 25 - DATABASE MIGRATIONS AND INTEGRITY
# ============================================================

EXPECTED_DATABASE_TABLES = {
    "projects",
    "scenes",
    "media_files",
    "approvals",
    "agent_tasks",
    "app_settings",
    "privacy_notes",
    "notes",
}


def get_database_tables():
    with database_connection() as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%'"
        ).fetchall()

    return {
        row["name"]
        for row in rows
    }


def ensure_database_columns():
    migrations = {
        "projects": {
            "channel_name": "TEXT DEFAULT ''",
            "title": "TEXT DEFAULT ''",
            "topic": "TEXT DEFAULT ''",
            "language": "TEXT DEFAULT 'English'",
            "voice_gender": "TEXT DEFAULT 'female'",
            "voice_id": "TEXT DEFAULT ''",
            "duration": "INTEGER DEFAULT 3",
            "aspect_ratio": "TEXT DEFAULT '16:9'",
            "audience": "TEXT DEFAULT 'General'",
            "studio_mode": "TEXT DEFAULT 'standard'",
            "status": "TEXT DEFAULT 'draft'",
            "script": "TEXT DEFAULT ''",
            "metadata_json": "TEXT DEFAULT '{}'",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''",
        },
        "scenes": {
            "project_id": "TEXT DEFAULT ''",
            "scene_number": "INTEGER DEFAULT 1",
            "title": "TEXT DEFAULT ''",
            "narration": "TEXT DEFAULT ''",
            "image_prompt": "TEXT DEFAULT ''",
            "video_prompt": "TEXT DEFAULT ''",
            "image_path": "TEXT DEFAULT ''",
            "video_path": "TEXT DEFAULT ''",
            "audio_path": "TEXT DEFAULT ''",
            "duration_seconds": "INTEGER DEFAULT 5",
            "status": "TEXT DEFAULT 'planned'",
            "metadata_json": "TEXT DEFAULT '{}'",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''",
        },
        "media_files": {
            "project_id": "TEXT DEFAULT ''",
            "scene_id": "TEXT DEFAULT ''",
            "media_type": "TEXT DEFAULT 'file'",
            "file_name": "TEXT DEFAULT ''",
            "file_path": "TEXT DEFAULT ''",
            "mime_type": "TEXT DEFAULT ''",
            "file_size": "INTEGER DEFAULT 0",
            "created_at": "TEXT DEFAULT ''",
        },
    }

    with database_connection() as connection:
        for table_name, columns in migrations.items():
            existing = {
                row["name"]
                for row in connection.execute(
                    f"PRAGMA table_info({table_name})"
                ).fetchall()
            }

            if not existing:
                continue

            for column_name, definition in columns.items():
                if column_name not in existing:
                    connection.execute(
                        f"ALTER TABLE {table_name} "
                        f"ADD COLUMN {column_name} {definition}"
                    )


def run_database_migrations():
    init_database()
    ensure_database_columns()

    tables = get_database_tables()

    missing_tables = sorted(
        EXPECTED_DATABASE_TABLES - tables
    )

    return {
        "success": not missing_tables,
        "tables_found": sorted(tables),
        "missing_tables": missing_tables,
        "message": (
            "Database migrations completed."
            if not missing_tables
            else "Some expected database tables are missing."
        ),
    }


def check_database_integrity():
    with database_connection() as connection:
        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        project_count = connection.execute(
            "SELECT COUNT(*) FROM projects"
        ).fetchone()[0]

        scene_count = connection.execute(
            "SELECT COUNT(*) FROM scenes"
        ).fetchone()[0]

        media_count = connection.execute(
            "SELECT COUNT(*) FROM media_files"
        ).fetchone()[0]

    integrity_status = (
        integrity[0]
        if integrity
        else "unknown"
    )

    return {
        "database_integrity": integrity_status,
        "foreign_key_errors": len(foreign_keys),
        "project_count": project_count,
        "scene_count": scene_count,
        "media_count": media_count,
        "healthy": (
            integrity_status == "ok"
            and len(foreign_keys) == 0
        ),
    }


def check_project_file_integrity():
    projects = list_projects(limit=500)
    results = []

    for project in projects:
        project_id = project.get("id")

        if not project_id:
            continue

        scenes = get_project_scenes(project_id)

        missing_files = []

        for scene in scenes:
            for field in (
                "image_path",
                "video_path",
                "audio_path",
            ):
                path = scene.get(field)

                if path and not file_exists(path):
                    missing_files.append({
                        "scene_number": scene.get(
                            "scene_number"
                        ),
                        "field": field,
                    })

        results.append({
            "project_id": project_id,
            "scene_count": len(scenes),
            "missing_files": missing_files,
            "healthy": not missing_files,
        })

    return {
        "total_projects_checked": len(results),
        "projects": results,
    }


def optimize_database():
    with database_connection() as connection:
        connection.execute("PRAGMA optimize")

        connection.execute(
            "PRAGMA wal_checkpoint(PASSIVE)"
        )

    return {
        "success": True,
        "message": "Database optimization completed.",
    }


@app.route(
    "/api/system/database/migrate",
    methods=["POST"]
)
def api_database_migrate():
    try:
        result = run_database_migrations()

        return api_success({
            "migration": result
        })

    except Exception:
        app.logger.exception(
            "Database migration failed."
        )

        return api_error(
            "Database migration failed.",
            500
        )


@app.route(
    "/api/system/database/integrity",
    methods=["GET"]
)
def api_database_integrity():
    try:
        result = check_database_integrity()

        return api_success({
            "database": result
        })

    except Exception:
        app.logger.exception(
            "Database integrity check failed."
        )

        return api_error(
            "Database integrity check failed.",
            500
        )


@app.route(
    "/api/system/database/files",
    methods=["GET"]
)
def api_database_file_integrity():
    try:
        result = check_project_file_integrity()

        return api_success({
            "file_integrity": result
        })

    except Exception:
        app.logger.exception(
            "Project file integrity check failed."
        )

        return api_error(
            "Project file integrity check failed.",
            500
        )


@app.route(
    "/api/system/database/optimize",
    methods=["POST"]
)
def api_database_optimize():
    try:
        result = optimize_database()

        return api_success({
            "optimization": result
        })

    except Exception:
        app.logger.exception(
            "Database optimization failed."
        )

        return api_error(
            "Database optimization failed.",
            500
        )


# END OF PART 18 OF 25
# NEXT: PART 19 - HEALTH AND SYSTEM DIAGNOSTICS

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 19 OF 25 - HEALTH AND SYSTEM DIAGNOSTICS
# ============================================================

def check_folder_status(folder_path):
    try:
        os.makedirs(folder_path, exist_ok=True)

        return {
            "available": os.path.isdir(folder_path),
            "writable": os.access(folder_path, os.W_OK),
            "path": folder_path,
        }

    except Exception as exc:
        return {
            "available": False,
            "writable": False,
            "error": str(exc),
        }


def check_database_connection():
    try:
        with database_connection() as connection:
            connection.execute(
                "SELECT 1"
            ).fetchone()

        return {
            "available": True,
            "message": "Database connection successful.",
        }

    except Exception as exc:
        return {
            "available": False,
            "message": str(exc),
        }


def check_edge_tts_status():
    try:
        import edge_tts

        return {
            "available": True,
            "provider": "Edge TTS",
            "version": getattr(
                edge_tts,
                "__version__",
                "installed"
            ),
            "voices": VOICE_OPTIONS,
        }

    except ImportError:
        return {
            "available": False,
            "provider": "Edge TTS",
            "message": "edge-tts package is not installed.",
        }

    except Exception as exc:
        return {
            "available": False,
            "provider": "Edge TTS",
            "message": str(exc),
        }


def check_ffmpeg_status():
    executable = find_ffmpeg()

    if not executable:
        return {
            "available": False,
            "path": None,
            "message": "FFmpeg not found.",
        }

    try:
        result = subprocess.run(
            [executable, "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

        first_line = (
            result.stdout.splitlines()[0]
            if result.stdout
            else "FFmpeg installed"
        )

        return {
            "available": result.returncode == 0,
            "path": executable,
            "version": first_line,
        }

    except Exception as exc:
        return {
            "available": False,
            "path": executable,
            "message": str(exc),
        }


def get_provider_status():
    return {
        "text_provider": PROVIDER_CONFIG.get(
            "text_provider",
            "template"
        ),
        "image_provider": PROVIDER_CONFIG.get(
            "image_provider",
            "not_configured"
        ),
        "video_provider": PROVIDER_CONFIG.get(
            "video_provider",
            "not_configured"
        ),
        "music_provider": PROVIDER_CONFIG.get(
            "music_provider",
            "not_configured"
        ),
        "real_ai_generation_available": False,
        "note": (
            "External AI providers require valid configuration. "
            "Template-based generation is used as a fallback."
        ),
    }


def generate_system_health_report():
    database_status = check_database_connection()
    ffmpeg_status = check_ffmpeg_status()
    tts_status = check_edge_tts_status()

    folders = {
        "data": check_folder_status(DATA_DIR),
        "audio": check_folder_status(AUDIO_DIR),
        "video": check_folder_status(VIDEO_DIR),
        "images": check_folder_status(IMAGE_DIR),
        "output": check_folder_status(OUTPUT_DIR),
        "backup": check_folder_status(BACKUP_DIR),
        "temporary": check_folder_status(TEMP_DIR),
        "uploads": check_folder_status(UPLOAD_DIR),
    }

    try:
        migration_status = {
            "available": True,
            "tables": sorted(get_database_tables()),
        }
    except Exception as exc:
        migration_status = {
            "available": False,
            "error": str(exc),
        }

    try:
        integrity_status = check_database_integrity()
    except Exception as exc:
        integrity_status = {
            "healthy": False,
            "error": str(exc),
        }

    try:
        project_count = count_projects()
    except Exception:
        project_count = 0

    try:
        with database_connection() as connection:
            scene_count = connection.execute(
                "SELECT COUNT(*) FROM scenes"
            ).fetchone()[0]

            media_count = connection.execute(
                "SELECT COUNT(*) FROM media_files"
            ).fetchone()[0]

    except Exception:
        scene_count = 0
        media_count = 0

    required_checks = {
        "database": database_status["available"],
        "ffmpeg": ffmpeg_status["available"],
        "data_folder": folders["data"]["available"],
        "output_folder": folders["output"]["available"],
        "backup_folder": folders["backup"]["available"],
    }

    healthy_count = sum(
        1 for value in required_checks.values()
        if value
    )

    overall_status = (
        "online"
        if all(required_checks.values())
        else "degraded"
    )

    return {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "status": overall_status,
        "server": "online",
        "checks": {
            "database": database_status,
            "ffmpeg": ffmpeg_status,
            "edge_tts": tts_status,
            "folders": folders,
            "database_migrations": migration_status,
            "database_integrity": integrity_status,
        },
        "required_checks": required_checks,
        "healthy_checks": healthy_count,
        "total_required_checks": len(required_checks),
        "statistics": {
            "projects": project_count,
            "scenes": scene_count,
            "media_files": media_count,
        },
        "providers": get_provider_status(),
        "timestamp": utc_now(),
    }


@app.route(
    "/health",
    methods=["GET"]
)
def health_check():
    try:
        report = generate_system_health_report()

        status_code = (
            200
            if report["status"] == "online"
            else 503
        )

        return app.response_class(
            response=json.dumps(
                report,
                ensure_ascii=False
            ),
            status=status_code,
            mimetype="application/json",
        )

    except Exception:
        app.logger.exception(
            "Health check failed."
        )

        return api_error(
            "System health check failed.",
            500
        )


@app.route(
    "/api/health",
    methods=["GET"]
)
def api_health_check():
    try:
        return api_success({
            "health": generate_system_health_report()
        })

    except Exception:
        app.logger.exception(
            "API health check failed."
        )

        return api_error(
            "Could not generate health report.",
            500
        )


@app.route(
    "/api/system/status",
    methods=["GET"]
)
def api_system_status():
    report = generate_system_health_report()

    return api_success({
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "status": report["status"],
        "checks": report["required_checks"],
        "statistics": report["statistics"],
        "providers": report["providers"],
    })


@app.route(
    "/api/system/routes",
    methods=["GET"]
)
def api_system_routes():
    routes = []

    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue

        routes.append({
            "path": rule.rule,
            "methods": sorted(
                method
                for method in rule.methods
                if method not in ("HEAD", "OPTIONS")
            ),
            "endpoint": rule.endpoint,
        })

    routes.sort(
        key=lambda item: item["path"]
    )

    return api_success({
        "total_routes": len(routes),
        "routes": routes,
    })


# END OF PART 19 OF 25
# NEXT: PART 20 - DASHBOARD HTML AND JAVASCRIPT

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 20 OF 25 - DASHBOARD HTML AND JAVASCRIPT
# ============================================================

DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>YouTube AI Studio PRO</title>

<style>
:root {
    --bg: #10131d;
    --panel: #1b2030;
    --panel2: #242b3d;
    --text: #f4f6ff;
    --muted: #aab2c5;
    --accent: #6c8cff;
    --green: #35c98b;
    --red: #ff6878;
    --border: #343c50;
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: Arial, sans-serif;
}

header {
    padding: 20px 15px;
    background: linear-gradient(120deg, #202c55, #39245e);
    border-bottom: 1px solid var(--border);
}

header h1 {
    margin: 0 0 8px;
    font-size: 23px;
}

header p {
    margin: 0;
    color: #d4dcff;
    font-size: 13px;
}

.container {
    width: 100%;
    max-width: 1100px;
    margin: auto;
    padding: 14px;
}

.card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 13px;
    padding: 15px;
    margin-bottom: 14px;
}

.card h2 {
    margin-top: 0;
    font-size: 18px;
}

label {
    display: block;
    margin: 12px 0 6px;
    color: var(--muted);
    font-size: 13px;
}

input, select, textarea {
    width: 100%;
    padding: 12px;
    background: var(--panel2);
    border: 1px solid var(--border);
    border-radius: 8px;
    color: white;
    font-size: 14px;
}

textarea {
    min-height: 90px;
    resize: vertical;
}

button {
    width: 100%;
    border: 0;
    border-radius: 9px;
    padding: 12px;
    margin-top: 10px;
    background: var(--accent);
    color: white;
    font-weight: bold;
    font-size: 14px;
    cursor: pointer;
}

button.secondary {
    background: #35415b;
}

button.green {
    background: #16845d;
}

button:disabled {
    opacity: .5;
    cursor: wait;
}

.grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
}

.status {
    padding: 12px;
    border-radius: 8px;
    background: var(--panel2);
    color: var(--muted);
    font-size: 13px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    margin-top: 10px;
}

.status.error {
    color: #ff9ca6;
}

.status.success {
    color: #72e5b4;
}

.project-item {
    padding: 12px;
    border: 1px solid var(--border);
    border-radius: 9px;
    margin-top: 9px;
}

.project-item strong {
    display: block;
    margin-bottom: 5px;
}

.small {
    color: var(--muted);
    font-size: 12px;
}

a {
    color: #9eb5ff;
    overflow-wrap: anywhere;
}

.hidden {
    display: none;
}

@media (max-width: 520px) {
    .grid {
        grid-template-columns: 1fr;
    }

    header h1 {
        font-size: 20px;
    }
}
</style>
</head>

<body>

<header>
    <h1>🎬 YouTube AI Studio PRO</h1>
    <p>Script • Scenes • Voice • SEO • Video • Export</p>
</header>

<main class="container">

<section class="card">
    <h2>🟢 System Status</h2>
    <div id="systemStatus" class="status">
        Checking system...
    </div>
    <button class="secondary" onclick="loadSystemStatus()">
        Refresh System Status
    </button>
</section>

<section class="card">
    <h2>🚀 AI Script & Project Generator</h2>

    <label>Channel Name</label>
    <input id="channelName" placeholder="Enter your YouTube channel name">

    <label>Video Topic</label>
    <textarea id="videoTopic"
        placeholder="Enter your video topic here..."></textarea>

    <div class="grid">
        <div>
            <label>Video Duration</label>
            <select id="duration">
                <option value="1">1 Minute</option>
                <option value="3">3 Minutes</option>
                <option value="5" selected>5 Minutes</option>
                <option value="10">10 Minutes</option>
            </select>
        </div>

        <div>
            <label>Language</label>
            <select id="language">
                <option value="hi">Hindi</option>
                <option value="en" selected>English</option>
            </select>
        </div>

        <div>
            <label>Voice Gender</label>
            <select id="voiceGender">
                <option value="male">Male</option>
                <option value="female">Female</option>
            </select>
        </div>

        <div>
            <label>Aspect Ratio</label>
            <select id="aspectRatio">
                <option value="16:9">16:9 - YouTube</option>
                <option value="9:16">9:16 - Shorts</option>
                <option value="1:1">1:1 - Square</option>
            </select>
        </div>
    </div>

    <label>Audience</label>
    <select id="audience">
        <option value="global">Global</option>
        <option value="usa">USA</option>
        <option value="india">India</option>
    </select>

    <button class="green" onclick="generateProject()">
        Generate New Project
    </button>

    <div id="generatorStatus" class="status">
        Ready to generate.
    </div>
</section>

<section class="card">
    <h2>📁 Project Manager</h2>

    <button onclick="loadProjects()">
        Refresh Projects
    </button>

    <div id="projectsList">
        <p class="small">Projects will appear here.</p>
    </div>

    <div id="selectedProject" class="status">
        No project selected.
    </div>
</section>

<section class="card">
    <h2>🎙️ Voice Studio</h2>

    <p class="small">
        Generate scene narration or complete project audio.
    </p>

    <button onclick="generateFullAudio()">
        Generate Full Project Audio
    </button>

    <button class="secondary" onclick="generateAllSceneAudio()">
        Generate Scene Audio
    </button>

    <button class="secondary" onclick="downloadAudioZip()">
        Download All Audio ZIP
    </button>

    <div id="voiceStatus" class="status">
        Select a project first.
    </div>
</section>

<section class="card">
    <h2>🎞️ Final Video Export</h2>

    <p class="small">
        FFmpeg combines available scene media and audio.
        Upload or provide scene media before rendering.
    </p>

    <button class="green" onclick="startVideoRender()">
        Start Final Video Rendering
    </button>

    <button class="secondary" onclick="checkRenderTasks()">
        Check Render Progress
    </button>

    <div id="renderStatus" class="status">
        No render task started.
    </div>
</section>

<section class="card">
    <h2>🖼️ Thumbnail Studio</h2>

    <label>Thumbnail Topic</label>
    <input id="thumbnailTopic" placeholder="Enter thumbnail topic">

    <label>Thumbnail Style</label>
    <select id="thumbnailStyle">
        <option value="cinematic">Cinematic</option>
        <option value="professional">Professional</option>
        <option value="dramatic">Dramatic</option>
        <option value="minimal">Minimal</option>
    </select>

    <button onclick="generateThumbnail()">
        Generate Thumbnail Package
    </button>

    <div id="thumbnailStatus" class="status"></div>
</section>

<section class="card">
    <h2>🎨 Image Prompt Studio</h2>

    <label>Image Topic</label>
    <input id="imageTopic" placeholder="Describe the image topic">

    <button onclick="generateImagePrompts()">
        Generate Image Prompts
    </button>

    <div id="imageStatus" class="status"></div>
</section>

<section class="card">
    <h2>🔎 YouTube SEO Assistant</h2>

    <label>SEO Topic</label>
    <input id="seoTopic" placeholder="Enter video topic">

    <button onclick="generateSEO()">
        Generate SEO Package
    </button>

    <div id="seoStatus" class="status"></div>
</section>

<section class="card">
    <h2>📅 Content Calendar</h2>

    <label>Calendar Days</label>
    <select id="calendarDays">
        <option value="7">7 Days</option>
        <option value="30">30 Days</option>
    </select>

    <label>Content Type</label>
    <select id="calendarType">
        <option value="mixed">Mixed</option>
        <option value="shorts">Shorts</option>
        <option value="long">Long Videos</option>
    </select>

    <button onclick="generateCalendar()">
        Generate Content Calendar
    </button>

    <div id="calendarStatus" class="status"></div>
</section>

<section class="card">
    <h2>🇺🇸 USA Audience Planner</h2>

    <label>Number of Days</label>
    <select id="usaDays">
        <option value="7">7 Days</option>
        <option value="15">15 Days</option>
        <option value="30">30 Days</option>
    </select>

    <label>Content Format</label>
    <select id="usaFormat">
        <option value="mixed">Mixed</option>
        <option value="shorts">Shorts</option>
        <option value="long">Long Videos</option>
    </select>

    <button onclick="generateUSAPlan()">
        Generate USA Audience Plan
    </button>

    <div id="usaStatus" class="status"></div>
</section>

<section class="card">
    <h2>🌾 Village Story Mode</h2>

    <label>Village Story Topic</label>
    <input id="villageTopic"
        placeholder="Example: Life in an Indian Village">

    <button onclick="generateVillageStory()">
        Generate Village Story
    </button>

    <div id="villageStatus" class="status"></div>
</section>

<section class="card">
    <h2>💾 Project Backup</h2>

    <button onclick="createBackup()">
        Create Full Project Backup
    </button>

    <button class="secondary" onclick="loadBackups()">
        View Backup Files
    </button>

    <div id="backupStatus" class="status"></div>
</section>

</main>

<script>
let csrfToken = "";
let currentProjectId = "";
let currentRenderTaskId = "";

function showStatus(elementId, message, isError=false) {
    const element = document.getElementById(elementId);
    element.textContent = message;
    element.className = "status " + (isError ? "error" : "success");
}

async function requestJSON(url, options={}) {
    const headers = Object.assign(
        {},
        options.headers || {}
    );

    if (options.body && !headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
    }

    if (csrfToken && options.method &&
        !["GET", "HEAD"].includes(options.method.toUpperCase())) {
        headers["X-CSRF-Token"] = csrfToken;
    }

    const response = await fetch(url, {
        ...options,
        headers: headers
    });

    const text = await response.text();

    let data;

    try {
        data = JSON.parse(text);
    } catch (error) {
        throw new Error(
            "Server returned non-JSON response. HTTP " +
            response.status
        );
    }

    if (!response.ok || data.success === false || data.ok === false) {
        throw new Error(
            data.message || data.error ||
            ("Request failed: " + response.status)
        );
    }

    return data;
}

async function initializeDashboard() {
    try {
        const result = await requestJSON(
            "/api/csrf-token"
        );

        csrfToken =
            result.csrf_token ||
            (result.data && result.data.csrf_token) ||
            "";
    } catch (error) {
        console.warn("CSRF token unavailable:", error.message);
    }

    await loadSystemStatus();
    await loadProjects();
}

async function loadSystemStatus() {
    try {
        const data = await requestJSON("/api/system/status");

        showStatus(
            "systemStatus",
            JSON.stringify(data, null, 2)
        );
    } catch (error) {
        showStatus(
            "systemStatus",
            error.message,
            true
        );
    }
}

async function generateProject() {
    const topic = document.getElementById("videoTopic").value.trim();

    if (!topic) {
        showStatus(
            "generatorStatus",
            "Please enter a video topic.",
            true
        );
        return;
    }

    const payload = {
        channel_name: document.getElementById("channelName").value.trim(),
        topic: topic,
        duration: document.getElementById("duration").value,
        language: document.getElementById("language").value,
        voice_gender: document.getElementById("voiceGender").value,
        aspect_ratio: document.getElementById("aspectRatio").value,
        audience: document.getElementById("audience").value
    };

    try {
        showStatus("generatorStatus", "Generating project...");

        const data = await requestJSON("/api/generate", {
            method: "POST",
            body: JSON.stringify(payload)
        });

        const project =
            data.project ||
            (data.data && data.data.project) ||
            data.data ||
            data;

        currentProjectId =
            project.id ||
            project.project_id ||
            "";

        showStatus(
            "generatorStatus",
            "Project generated successfully.\nProject ID: " +
            currentProjectId
        );

        await loadProjects();

    } catch (error) {
        showStatus(
            "generatorStatus",
            error.message,
            true
        );
    }
}

async function loadProjects() {
    const container = document.getElementById("projectsList");

    try {
        const data = await requestJSON("/api/projects");

        const projects =
            data.projects ||
            (data.data && data.data.projects) ||
            data.data ||
            [];

        container.innerHTML = "";

        if (!Array.isArray(projects) || projects.length === 0) {
            container.textContent = "No projects found.";
            return;
        }

        projects.forEach(project => {
            const item = document.createElement("div");
            item.className = "project-item";

            const title = document.createElement("strong");
            title.textContent = project.title || project.topic || "Untitled Project";

            const details = document.createElement("div");
            details.className = "small";
            details.textContent =
                "ID: " + project.id +
                " | Status: " + (project.status || "created");

            const button = document.createElement("button");
            button.textContent = "Select Project";
            button.onclick = () => selectProject(project.id);

            item.appendChild(title);
            item.appendChild(details);
            item.appendChild(button);
            container.appendChild(item);
        });

    } catch (error) {
        container.textContent =
            "Could not load projects: " + error.message;
    }
}

async function selectProject(projectId) {
    try {
        const data = await requestJSON(
            "/api/projects/" + encodeURIComponent(projectId)
        );

        currentProjectId = projectId;

        showStatus(
            "selectedProject",
            "Selected Project: " + projectId +
            "\n" + JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus(
            "selectedProject",
            error.message,
            true
        );
    }
}

function requireProject() {
    if (!currentProjectId) {
        alert("Please generate or select a project first.");
        return false;
    }
    return true;
}

async function generateFullAudio() {
    if (!requireProject()) return;

    try {
        showStatus("voiceStatus", "Generating full audio...");

        const data = await requestJSON(
            "/api/projects/" +
            encodeURIComponent(currentProjectId) +
            "/voice/full",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        showStatus(
            "voiceStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("voiceStatus", error.message, true);
    }
}

async function generateAllSceneAudio() {
    if (!requireProject()) return;

    try {
        const projectData = await requestJSON(
            "/api/projects/" +
            encodeURIComponent(currentProjectId)
        );

        const project =
            projectData.project ||
            (projectData.data && projectData.data.project) ||
            projectData.data ||
            projectData;

        const scenes = project.scenes || [];

        if (!scenes.length) {
            throw new Error("No scenes found in this project.");
        }

        showStatus(
            "voiceStatus",
            "Generating audio for " + scenes.length + " scenes..."
        );

        let completed = 0;

        for (const scene of scenes) {
            await requestJSON(
                "/api/projects/" +
                encodeURIComponent(currentProjectId) +
                "/voice/scene/" +
                encodeURIComponent(scene.id),
                {
                    method: "POST",
                    body: JSON.stringify({})
                }
            );

            completed++;
            showStatus(
                "voiceStatus",
                "Scene audio generated: " +
                completed + " / " + scenes.length
            );
        }

        showStatus(
            "voiceStatus",
            "All scene audio requests completed."
        );

    } catch (error) {
        showStatus("voiceStatus", error.message, true);
    }
}

async function downloadAudioZip() {
    if (!requireProject()) return;

    try {
        const response = await fetch(
            "/api/projects/" +
            encodeURIComponent(currentProjectId) +
            "/audio/zip"
        );

        if (!response.ok) {
            throw new Error("Audio ZIP download failed.");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = "project_audio.zip";
        document.body.appendChild(link);
        link.click();
        link.remove();

        setTimeout(() => URL.revokeObjectURL(url), 3000);

        showStatus("voiceStatus", "Audio ZIP download started.");

    } catch (error) {
        showStatus("voiceStatus", error.message, true);
    }
}

async function startVideoRender() {
    if (!requireProject()) return;

    try {
        showStatus("renderStatus", "Starting video render...");

        const data = await requestJSON(
            "/api/projects/" +
            encodeURIComponent(currentProjectId) +
            "/video/render/start",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        const task =
            data.task ||
            (data.data && data.data.task) ||
            data.data ||
            data;

        currentRenderTaskId =
            task.id ||
            task.task_id ||
            "";

        showStatus(
            "renderStatus",
            "Render task started.\nTask ID: " +
            currentRenderTaskId
        );

    } catch (error) {
        showStatus("renderStatus", error.message, true);
    }
}

async function checkRenderTasks() {
    if (!currentRenderTaskId) {
        showStatus(
            "renderStatus",
            "No render task ID available.",
            true
        );
        return;
    }

    try {
        const data = await requestJSON(
            "/api/render/tasks/" +
            encodeURIComponent(currentRenderTaskId)
        );

        showStatus(
            "renderStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("renderStatus", error.message, true);
    }
}

async function generateThumbnail() {
    const topic = document.getElementById("thumbnailTopic").value.trim();

    if (!topic) {
        showStatus("thumbnailStatus", "Enter a topic first.", true);
        return;
    }

    try {
        const data = await requestJSON("/api/thumbnail/generate", {
            method: "POST",
            body: JSON.stringify({
                topic: topic,
                style: document.getElementById("thumbnailStyle").value
            })
        });

        showStatus(
            "thumbnailStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("thumbnailStatus", error.message, true);
    }
}

async function generateImagePrompts() {
    const topic = document.getElementById("imageTopic").value.trim();

    if (!topic) {
        showStatus("imageStatus", "Enter an image topic first.", true);
        return;
    }

    try {
        const data = await requestJSON("/api/image-prompts/generate", {
            method: "POST",
            body: JSON.stringify({
                topic: topic
            })
        });

        showStatus(
            "imageStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("imageStatus", error.message, true);
    }
}

async function generateSEO() {
    const topic = document.getElementById("seoTopic").value.trim();

    if (!topic) {
        showStatus("seoStatus", "Enter an SEO topic first.", true);
        return;
    }

    try {
        const data = await requestJSON("/api/seo/generate", {
            method: "POST",
            body: JSON.stringify({
                topic: topic,
                language: document.getElementById("language").value
            })
        });

        showStatus(
            "seoStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("seoStatus", error.message, true);
    }
}

async function generateCalendar() {
    try {
        const data = await requestJSON("/api/calendar/generate", {
            method: "POST",
            body: JSON.stringify({
                days: Number(document.getElementById("calendarDays").value),
                content_type: document.getElementById("calendarType").value,
                language: document.getElementById("language").value
            })
        });

        showStatus(
            "calendarStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("calendarStatus", error.message, true);
    }
}

async function generateUSAPlan() {
    try {
        const data = await requestJSON("/api/usa-planner", {
            method: "POST",
            body: JSON.stringify({
                days: Number(document.getElementById("usaDays").value),
                content_type: document.getElementById("usaFormat").value,
                language: "en"
            })
        });

        showStatus(
            "usaStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("usaStatus", error.message, true);
    }
}

async function generateVillageStory() {
    const topic = document.getElementById("villageTopic").value.trim();

    if (!topic) {
        showStatus("villageStatus", "Enter a village story topic.", true);
        return;
    }

    try {
        const data = await requestJSON("/api/village/story", {
            method: "POST",
            body: JSON.stringify({
                topic: topic,
                language: "hi"
            })
        });

        showStatus(
            "villageStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("villageStatus", error.message, true);
    }
}

async function createBackup() {
    try {
        const data = await requestJSON("/api/backup/create", {
            method: "POST",
            body: JSON.stringify({})
        });

        showStatus(
            "backupStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("backupStatus", error.message, true);
    }
}

async function loadBackups() {
    try {
        const data = await requestJSON("/api/backup/list");

        showStatus(
            "backupStatus",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        showStatus("backupStatus", error.message, true);
    }
}

document.addEventListener(
    "DOMContentLoaded",
    initializeDashboard
);
</script>

</body>
</html>
"""


@app.route("/", methods=["GET"])
def dashboard_home():
    response = app.response_class(
        response=DASHBOARD_HTML,
        status=200,
        mimetype="text/html",
    )

    response.headers["Cache-Control"] = "no-store"

    return response


# END OF PART 20 OF 25
# NEXT: PART 21 - API COMPATIBILITY AND UTILITY ROUTES

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 21 OF 25 - API COMPATIBILITY AND UTILITY ROUTES
# ============================================================

def compatibility_project_payload(project_id):
    project = get_project(project_id)

    if not project:
        return None

    scenes = get_project_scenes(project_id)
    media = get_project_media(project_id)

    result = dict(project)
    result["scenes"] = scenes
    result["media_files"] = media

    return result


def get_dashboard_configuration():
    return {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "languages": [
            {"value": "hi", "label": "Hindi"},
            {"value": "en", "label": "English"},
        ],
        "voice_options": VOICE_OPTIONS,
        "durations": [1, 3, 5, 10],
        "aspect_ratios": [
            "16:9",
            "9:16",
            "1:1",
        ],
        "features": {
            "project_generator": True,
            "voice_studio": True,
            "audio_export": True,
            "video_render": True,
            "thumbnail_prompts": True,
            "image_prompts": True,
            "seo": True,
            "content_calendar": True,
            "usa_planner": True,
            "village_story": True,
            "project_backup": True,
            "automatic_youtube_publishing": False,
        },
    }


@app.route(
    "/api",
    methods=["GET"]
)
def api_information():
    return api_success({
        "name": APP_NAME,
        "version": APP_VERSION,
        "message": "YouTube AI Studio API is running.",
        "dashboard": "/",
        "health": "/health",
        "system_status": "/api/system/status",
        "routes": "/api/system/routes",
    })


@app.route(
    "/api/config",
    methods=["GET"]
)
def api_dashboard_config():
    return api_success({
        "config": get_dashboard_configuration()
    })


@app.route(
    "/api/projects/<project_id>/details",
    methods=["GET"]
)
def api_project_details_compatibility(project_id):
    project = compatibility_project_payload(project_id)

    if not project:
        return api_error(
            "Project not found.",
            404
        )

    return api_success({
        "project": project
    })


@app.route(
    "/api/projects/<project_id>/scenes/list",
    methods=["GET"]
)
def api_project_scenes_compatibility(project_id):
    project = get_project(project_id)

    if not project:
        return api_error(
            "Project not found.",
            404
        )

    return api_success({
        "project_id": project_id,
        "scenes": get_project_scenes(project_id),
    })


@app.route(
    "/api/voice/settings",
    methods=["GET"]
)
def api_voice_settings():
    return api_success({
        "voices": VOICE_OPTIONS,
        "languages": [
            "hi",
            "en",
        ],
        "genders": [
            "male",
            "female",
        ],
        "default_language": "en",
        "default_gender": "male",
    })


@app.route(
    "/api/projects/<project_id>/export/json",
    methods=["GET"]
)
def api_export_project_json(project_id):
    project = compatibility_project_payload(project_id)

    if not project:
        return api_error(
            "Project not found.",
            404
        )

    export_data = {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "exported_at": utc_now(),
        "project": project,
    }

    filename = safe_filename(
        project.get("title") or "project"
    ) + ".json"

    return app.response_class(
        response=json.dumps(
            export_data,
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        status=200,
        mimetype="application/json",
        headers={
            "Content-Disposition":
                'attachment; filename="' + filename + '"'
        },
    )


@app.route(
    "/api/projects/<project_id>/summary",
    methods=["GET"]
)
def api_project_summary_compatibility(project_id):
    project = get_project(project_id)

    if not project:
        return api_error(
            "Project not found.",
            404
        )

    return api_success({
        "summary": get_project_summary(project_id)
    })


@app.errorhandler(404)
def handle_not_found(error):
    if request.path.startswith("/api/"):
        return api_error(
            "API endpoint not found.",
            404
        )

    return (
        "Page not found.",
        404
    )


@app.errorhandler(405)
def handle_method_not_allowed(error):
    if request.path.startswith("/api/"):
        return api_error(
            "HTTP method not allowed for this API endpoint.",
            405
        )

    return (
        "Method not allowed.",
        405
    )


@app.errorhandler(413)
def handle_request_too_large(error):
    if request.path.startswith("/api/"):
        return api_error(
            "Uploaded request is too large.",
            413
        )

    return (
        "Uploaded file is too large.",
        413
    )


# END OF PART 21 OF 25
# NEXT: PART 22 - PROJECT UTILITIES AND MEDIA DOWNLOADS

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 22 OF 25 - PROJECT UTILITIES AND MEDIA DOWNLOADS
# ============================================================

def get_project_file_summary(project_id):
    project = get_project(project_id)

    if not project:
        return None

    scenes = get_project_scenes(project_id)
    media = get_project_media(project_id)

    audio_files = []
    video_files = []
    image_files = []

    for item in media:
        media_type = str(
            item.get("media_type", "")
        ).lower()

        if media_type == "audio":
            audio_files.append(item)

        elif media_type == "video":
            video_files.append(item)

        elif media_type == "image":
            image_files.append(item)

    return {
        "project_id": project_id,
        "scene_count": len(scenes),
        "media_count": len(media),
        "audio_count": len(audio_files),
        "video_count": len(video_files),
        "image_count": len(image_files),
        "scenes": scenes,
        "media_files": media,
    }


def get_project_output_files(project_id):
    project_folder = make_project_folder(project_id)

    output_files = []

    for folder_name in (
        "audio",
        "video",
        "images",
        "output",
    ):
        folder_path = os.path.join(
            project_folder,
            folder_name
        )

        if not os.path.isdir(folder_path):
            continue

        for root, directories, filenames in os.walk(
            folder_path
        ):
            directories[:] = [
                name for name in directories
                if not name.startswith(".")
            ]

            for filename in filenames:
                full_path = os.path.join(
                    root,
                    filename
                )

                if not os.path.isfile(full_path):
                    continue

                output_files.append({
                    "name": filename,
                    "path": full_path,
                    "size": get_file_size(full_path),
                    "type": mimetypes.guess_type(
                        filename
                    )[0] or "application/octet-stream",
                })

    return output_files


def create_project_file_manifest(project_id):
    project = get_project(project_id)

    if not project:
        return None

    files = get_project_output_files(project_id)

    total_size = sum(
        item["size"] for item in files
    )

    return {
        "project_id": project_id,
        "project_title": project.get("title", ""),
        "total_files": len(files),
        "total_size_bytes": total_size,
        "files": [
            {
                "name": item["name"],
                "size": item["size"],
                "type": item["type"],
            }
            for item in files
        ],
        "created_at": utc_now(),
    }


@app.route(
    "/api/projects/<project_id>/files/summary",
    methods=["GET"]
)
def api_project_files_summary(project_id):
    summary = get_project_file_summary(
        project_id
    )

    if summary is None:
        return api_error(
            "Project not found.",
            404
        )

    return api_success({
        "summary": summary
    })


@app.route(
    "/api/projects/<project_id>/files/manifest",
    methods=["GET"]
)
def api_project_file_manifest(project_id):
    manifest = create_project_file_manifest(
        project_id
    )

    if manifest is None:
        return api_error(
            "Project not found.",
            404
        )

    return api_success({
        "manifest": manifest
    })


@app.route(
    "/api/projects/<project_id>/files/download",
    methods=["GET"]
)
def api_download_project_files(project_id):
    project = get_project(project_id)

    if not project:
        return api_error(
            "Project not found.",
            404
        )

    files = get_project_output_files(
        project_id
    )

    if not files:
        return api_error(
            "No project files available for download.",
            404
        )

    archive_path = os.path.join(
        TEMP_DIR,
        "project_" + safe_filename(project_id) +
        "_" + make_id() + ".zip"
    )

    try:
        with zipfile.ZipFile(
            archive_path,
            "w",
            zipfile.ZIP_DEFLATED
        ) as archive:

            for item in files:
                relative_path = os.path.relpath(
                    item["path"],
                    make_project_folder(project_id)
                )

                archive.write(
                    item["path"],
                    arcname=relative_path
                )

        return send_file(
            archive_path,
            as_attachment=True,
            download_name=(
                safe_filename(
                    project.get("title") or "project"
                ) + "_files.zip"
            ),
            mimetype="application/zip",
        )

    except Exception:
        app.logger.exception(
            "Project files ZIP creation failed."
        )

        return api_error(
            "Could not create project files ZIP.",
            500
        )


@app.route(
    "/api/projects/<project_id>/files",
    methods=["GET"]
)
def api_list_project_output_files(project_id):
    project = get_project(project_id)

    if not project:
        return api_error(
            "Project not found.",
            404
        )

    files = get_project_output_files(
        project_id
    )

    safe_files = []

    for item in files:
        safe_files.append({
            "name": item["name"],
            "size": item["size"],
            "type": item["type"],
        })

    return api_success({
        "project_id": project_id,
        "files": safe_files,
        "total": len(safe_files),
    })


@app.route(
    "/api/projects/<project_id>/duplicate",
    methods=["POST"]
)
def api_duplicate_project(project_id):
    original = get_project(project_id)

    if not original:
        return api_error(
            "Project not found.",
            404
        )

    try:
        new_id = make_id()

        duplicate = create_project_record({
            "channel_name": original.get(
                "channel_name", ""
            ),
            "title": (
                str(original.get("title", "Project"))
                + " - Copy"
            ),
            "topic": original.get("topic", ""),
            "language": original.get("language", "en"),
            "voice_gender": original.get(
                "voice_gender", "male"
            ),
            "voice_id": original.get("voice_id", ""),
            "duration": original.get("duration", 5),
            "aspect_ratio": original.get(
                "aspect_ratio", "16:9"
            ),
            "audience": original.get(
                "audience", "global"
            ),
            "studio_mode": original.get(
                "studio_mode", "standard"
            ),
            "status": "created",
            "script": original.get("script", ""),
            "metadata_json": original.get(
                "metadata_json", "{}"
            ),
        })

        if not duplicate:
            return api_error(
                "Could not duplicate project.",
                500
            )

        new_id = duplicate.get("id")

        original_scenes = get_project_scenes(
            project_id
        )

        for scene in original_scenes:
            save_scene_record(
                new_id,
                {
                    "scene_number": scene.get(
                        "scene_number", 1
                    ),
                    "title": scene.get("title", ""),
                    "narration": scene.get(
                        "narration", ""
                    ),
                    "image_prompt": scene.get(
                        "image_prompt", ""
                    ),
                    "video_prompt": scene.get(
                        "video_prompt", ""
                    ),
                    "duration_seconds": scene.get(
                        "duration_seconds", 10
                    ),
                    "status": "pending",
                    "metadata_json": scene.get(
                        "metadata_json", "{}"
                    ),
                }
            )

        return api_success({
            "message": "Project duplicated successfully.",
            "project": get_project(new_id),
        })

    except Exception:
        app.logger.exception(
            "Project duplication failed."
        )

        return api_error(
            "Project duplication failed.",
            500
        )


# END OF PART 22 OF 25
# NEXT: PART 23 - SECURITY AND SAFE FILE HANDLING

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 23 OF 25 - SECURITY AND SAFE FILE HANDLING
# ============================================================

import hmac


def validate_project_id(project_id):
    if not project_id:
        return False

    if not isinstance(project_id, str):
        return False

    if len(project_id) > 100:
        return False

    return bool(
        re.fullmatch(
            r"[a-zA-Z0-9_-]+",
            project_id
        )
    )


def validate_safe_filename(filename):
    if not filename:
        return None

    filename = str(filename).strip()

    if len(filename) > 180:
        return None

    if filename in (".", ".."):
        return None

    if "/" in filename or "\\" in filename:
        return None

    cleaned = secure_filename(filename)

    if not cleaned:
        return None

    return cleaned


def safe_join_project_path(project_id, *parts):
    if not validate_project_id(project_id):
        raise ValueError("Invalid project ID.")

    base_folder = os.path.realpath(
        make_project_folder(project_id)
    )

    candidate = os.path.realpath(
        os.path.join(
            base_folder,
            *[str(part) for part in parts]
        )
    )

    if not (
        candidate == base_folder
        or candidate.startswith(
            base_folder + os.sep
        )
    ):
        raise ValueError(
            "Unsafe project file path."
        )

    return candidate


def validate_backup_filename(filename):
    cleaned = validate_safe_filename(filename)

    if not cleaned:
        return None

    if not cleaned.lower().endswith(".zip"):
        return None

    return cleaned


def is_allowed_upload_filename(filename):
    cleaned = validate_safe_filename(filename)

    if not cleaned:
        return False

    extension = pathlib.Path(
        cleaned
    ).suffix.lower()

    return extension in ALLOWED_MEDIA_EXTENSIONS


def constant_time_secret_check(
    provided_secret,
    expected_secret
):
    if not provided_secret or not expected_secret:
        return False

    return hmac.compare_digest(
        str(provided_secret),
        str(expected_secret)
    )


def get_safe_public_config():
    return {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "supported_languages": [
            "hi",
            "en",
        ],
        "supported_durations": [
            1,
            3,
            5,
            10,
        ],
        "supported_aspect_ratios": [
            "16:9",
            "9:16",
            "1:1",
        ],
        "automatic_publishing": False,
        "external_provider_secrets_exposed": False,
    }


@app.route(
    "/api/security/status",
    methods=["GET"]
)
def api_security_status():
    return api_success({
        "security": {
            "safe_filename_validation": True,
            "project_id_validation": True,
            "path_traversal_protection": True,
            "csrf_protection": True,
            "secret_values_exposed": False,
            "automatic_publishing": False,
        }
    })


@app.route(
    "/api/public-config",
    methods=["GET"]
)
def api_public_config():
    return api_success({
        "config": get_safe_public_config()
    })


# END OF PART 23 OF 25
# NEXT: PART 24 - FINAL API ROUTES AND ERROR PROTECTION

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 24 OF 25 - FINAL API ROUTES AND ERROR PROTECTION
# ============================================================

def get_application_statistics():
    try:
        with database_connection() as connection:
            projects = connection.execute(
                "SELECT COUNT(*) FROM projects"
            ).fetchone()[0]

            scenes = connection.execute(
                "SELECT COUNT(*) FROM scenes"
            ).fetchone()[0]

            media = connection.execute(
                "SELECT COUNT(*) FROM media_files"
            ).fetchone()[0]

            completed_projects = connection.execute(
                "SELECT COUNT(*) FROM projects WHERE status = ?",
                ("completed",)
            ).fetchone()[0]

        return {
            "projects": projects,
            "scenes": scenes,
            "media_files": media,
            "completed_projects": completed_projects,
        }

    except Exception:
        app.logger.exception(
            "Could not read application statistics."
        )

        return {
            "projects": 0,
            "scenes": 0,
            "media_files": 0,
            "completed_projects": 0,
        }


def get_application_features():
    return {
        "project_generator": True,
        "script_generator": True,
        "scene_planner": True,
        "voice_studio": True,
        "hindi_male_voice": True,
        "hindi_female_voice": True,
        "english_male_voice": True,
        "english_female_voice": True,
        "audio_zip_export": True,
        "ffmpeg_video_render": True,
        "thumbnail_prompt_studio": True,
        "image_prompt_studio": True,
        "seo_assistant": True,
        "shorts_planner": True,
        "content_calendar": True,
        "usa_audience_planner": True,
        "village_story_mode": True,
        "project_backup": True,
        "project_restore": True,
        "automatic_youtube_upload": False,
        "real_ai_video_provider": False,
        "real_ai_image_provider": False,
    }


@app.route(
    "/api/app/info",
    methods=["GET"]
)
def api_application_info():
    return api_success({
        "app_name": APP_NAME,
        "version": APP_VERSION,
        "status": "running",
        "features": get_application_features(),
    })


@app.route(
    "/api/app/statistics",
    methods=["GET"]
)
def api_application_statistics():
    return api_success({
        "statistics": get_application_statistics()
    })


@app.route(
    "/api/app/features",
    methods=["GET"]
)
def api_application_features():
    return api_success({
        "features": get_application_features()
    })


@app.route(
    "/api/render/status",
    methods=["GET"]
)
def api_render_status():
    try:
        tasks = list_render_tasks()

        return api_success({
            "total_tasks": len(tasks),
            "tasks": tasks,
        })

    except Exception:
        app.logger.exception(
            "Render status request failed."
        )

        return api_error(
            "Could not read render task status.",
            500
        )


@app.route(
    "/api/system/summary",
    methods=["GET"]
)
def api_system_summary():
    try:
        report = generate_system_health_report()

        return api_success({
            "app_name": APP_NAME,
            "version": APP_VERSION,
            "status": report["status"],
            "statistics": report["statistics"],
            "required_checks": report["required_checks"],
            "providers": report["providers"],
        })

    except Exception:
        app.logger.exception(
            "System summary failed."
        )

        return api_error(
            "System summary unavailable.",
            500
        )


@app.route(
    "/api/system/startup-check",
    methods=["GET"]
)
def api_startup_check():
    checks = {}

    try:
        checks["database"] = check_database_connection()
    except Exception as exc:
        checks["database"] = {
            "available": False,
            "error": str(exc),
        }

    try:
        checks["ffmpeg"] = check_ffmpeg_status()
    except Exception as exc:
        checks["ffmpeg"] = {
            "available": False,
            "error": str(exc),
        }

    try:
        checks["voice"] = check_edge_tts_status()
    except Exception as exc:
        checks["voice"] = {
            "available": False,
            "error": str(exc),
        }

    return api_success({
        "startup_checks": checks,
        "timestamp": utc_now(),
    })


@app.errorhandler(Exception)
def handle_unexpected_exception(error):
    if isinstance(error, HTTPException):
        return error

    app.logger.exception(
        "Unexpected application error."
    )

    if request.path.startswith("/api/"):
        return api_error(
            "An internal server error occurred.",
            500
        )

    return (
        "An internal server error occurred. "
        "Please check the application logs.",
        500
    )


# END OF PART 24 OF 25
# NEXT: PART 25 - FINAL FIXES AND APPLICATION STARTUP

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 25 OF 25 - FINAL FIXES AND APPLICATION STARTUP
# ============================================================

# FINAL REQUIRED IMPORTS
from flask import send_file
from werkzeug.exceptions import HTTPException

# FINAL APPLICATION CONFIGURATION
MAX_UPLOAD_SIZE = 100 * 1024 * 1024

app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE

app.config["JSON_AS_ASCII"] = False

# Ensure required folders exist
for required_folder in (
    DATA_DIR,
    AUDIO_DIR,
    VIDEO_DIR,
    IMAGE_DIR,
    OUTPUT_DIR,
    BACKUP_DIR,
    TEMP_DIR,
    UPLOAD_DIR,
):
    os.makedirs(
        required_folder,
        exist_ok=True
    )


def final_application_check():
    results = {
        "database": False,
        "directories": False,
        "project_tables": False,
        "ffmpeg": False,
        "voice_package": False,
    }

    try:
        init_database()

        migration_result = run_database_migrations()

        results["database"] = True

        results["project_tables"] = (
            bool(get_database_tables())
        )

        results["migration"] = str(
            migration_result
        )

    except Exception:
        app.logger.exception(
            "Final database initialization failed."
        )

    try:
        results["directories"] = all(
            os.path.isdir(folder)
            for folder in (
                DATA_DIR,
                AUDIO_DIR,
                VIDEO_DIR,
                IMAGE_DIR,
                OUTPUT_DIR,
                BACKUP_DIR,
                TEMP_DIR,
                UPLOAD_DIR,
            )
        )

    except Exception:
        app.logger.exception(
            "Directory validation failed."
        )

    try:
        results["ffmpeg"] = ffmpeg_available()
    except Exception:
        results["ffmpeg"] = False

    try:
        import edge_tts
        results["voice_package"] = True
    except ImportError:
        results["voice_package"] = False

    results["startup_ready"] = (
        results["database"]
        and results["directories"]
        and results["project_tables"]
    )

    return results


# Run startup validation once when application loads
try:
    STARTUP_CHECKS = final_application_check()

    app.logger.info(
        "YouTube AI Studio PRO startup checks: %s",
        STARTUP_CHECKS
    )

except Exception:
    STARTUP_CHECKS = {
        "startup_ready": False,
        "error": "Startup validation failed.",
    }

    app.logger.exception(
        "Application startup validation failed."
    )


@app.route(
    "/api/system/final-check",
    methods=["GET"]
)
def api_final_system_check():
    return api_success({
        "startup_checks": STARTUP_CHECKS,
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
    })


@app.route(
    "/api/system/version",
    methods=["GET"]
)
def api_system_version():
    return api_success({
        "app_name": APP_NAME,
        "version": APP_VERSION,
        "edition": "MASTER",
        "code_parts": 25,
        "status": "running",
    })


@app.route(
    "/api/system/capabilities",
    methods=["GET"]
)
def api_system_capabilities():
    return api_success({
        "script_generation": "Template-based",
        "voice_generation": "Edge TTS when available",
        "video_rendering": "FFmpeg",
        "image_generation": "Provider not configured",
        "video_generation": "Provider not configured",
        "music_generation": "Provider not configured",
        "youtube_publishing": "Manual approval required",
    })


# ============================================================
# APPLICATION STARTUP
# ============================================================

if __name__ == "__main__":
    port = int(
        os.environ.get(
            "PORT",
            "5000"
        )
    )

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False,
    )


# ============================================================
# END OF PART 25 OF 25
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# ============================================================
