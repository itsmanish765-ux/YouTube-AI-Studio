
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO 2.0
# PART 1 OF 15
# CORE SETUP + DATABASE + SECURITY + COMMON HELPERS
# ============================================================

import os
import re
import io
import json
import uuid
import time
import math
import shutil
import sqlite3
import secrets
import logging
import zipfile
import mimetypes
import subprocess
import threading

from pathlib import Path
from datetime import datetime, timezone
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
# 1. APPLICATION SETTINGS
# ============================================================

APP_NAME = "Village AI Video Studio PRO"
APP_VERSION = "2.0.0"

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

MAX_MEDIA_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_SCRIPT_LENGTH = 200000
MAX_SCENES = 30

ALLOWED_LANGUAGES = ("Hindi", "English")
ALLOWED_DURATIONS = (1, 3, 5, 10)
ALLOWED_ASPECT_RATIOS = ("16:9", "9:16", "1:1")

# ============================================================
# 2. FLASK APPLICATION
# ============================================================

app = Flask(__name__)

SECRET_KEY = os.environ.get("SECRET_KEY")

if not SECRET_KEY:
    SECRET_KEY = secrets.token_hex(32)
    logging.warning(
        "SECRET_KEY is temporary. Set a permanent SECRET_KEY "
        "in Render Environment to keep sessions stable."
    )

app.config.update(
    SECRET_KEY=SECRET_KEY,
    MAX_CONTENT_LENGTH=MAX_MEDIA_UPLOAD_BYTES,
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

# API credentials must be configured in Render Environment.
# Never paste private API keys into this source file.

# ============================================================
# 6. COMMON HELPERS
# ============================================================

def utc_now():
    return datetime.now(timezone.utc).isoformat()


def make_id(length=24):
    return uuid.uuid4().hex[:length]


def clean_text(value, max_length=2000):
    if value is None:
        return ""

    value = str(value)
    value = value.replace("\x00", "")
    value = value.strip()

    return value[:max_length]


def safe_filename(value):
    value = secure_filename(str(value))

    if not value:
        return "unnamed"

    return value[:150]


def safe_json_loads(value, default=None):
    if default is None:
        default = {}

    try:
        return json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def json_text(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":")
    )


def file_exists(path):
    try:
        return Path(path).is_file()
    except (TypeError, ValueError, OSError):
        return False


def get_file_size(path):
    try:
        return Path(path).stat().st_size
    except (OSError, TypeError, ValueError):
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


def get_table_columns(db, table_name):
    rows = db.execute(
        "PRAGMA table_info(" + table_name + ")"
    ).fetchall()

    return {row["name"] for row in rows}


def add_missing_column(db, table, column, definition):
    existing = get_table_columns(db, table)

    if column not in existing:
        db.execute(
            "ALTER TABLE " + table +
            " ADD COLUMN " + column + " " + definition
        )


# ============================================================
# 8. DATABASE TABLES AND MIGRATIONS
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
                    ON DELETE CASCADE
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS media_files (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                scene_id TEXT DEFAULT '',
                filename TEXT DEFAULT '',
                file_name TEXT DEFAULT '',
                media_type TEXT DEFAULT '',
                file_path TEXT DEFAULT '',
                file_size INTEGER DEFAULT 0,
                mime_type TEXT DEFAULT '',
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

        # Migrate older database versions safely.
        add_missing_column(
            db, "media_files", "scene_id", "TEXT DEFAULT ''"
        )
        add_missing_column(
            db, "media_files", "filename", "TEXT DEFAULT ''"
        )
        add_missing_column(
            db, "media_files", "file_name", "TEXT DEFAULT ''"
        )
        add_missing_column(
            db, "media_files", "mime_type", "TEXT DEFAULT ''"
        )

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_scenes_project
            ON scenes(project_id, scene_number)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_projects_updated
            ON projects(updated_at)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_media_project
            ON media_files(project_id, media_type)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_project
            ON agent_tasks(project_id, status)
        """)

    logger.info("Database initialized and migrations checked.")


# ============================================================
# 9. START DATABASE
# ============================================================

try:
    init_database()
except Exception:
    logger.exception("Database initialization failed.")
    raise


# ============================================================
# 10. CSRF SECURITY
# ============================================================

def get_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    return session["csrf_token"]


def csrf_protected(func):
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


# ============================================================
# END OF PART 1 OF 15
# ============================================================

# ============================================================
# VILLAGE AI VIDEO STUDIO PRO 2.0
# PART 2 OF 15
# PROJECT MANAGEMENT + SCENE MANAGEMENT
# ============================================================

# ============================================================
# 1. DATABASE ROW CONVERTERS
# ============================================================

def row_to_dict(row):
    if row is None:
        return None

    return dict(row)


def get_project(project_id):
    project_id = clean_text(project_id, 100)

    if not project_id:
        return None

    with database_connection() as db:
        row = db.execute(
            """
            SELECT *
            FROM projects
            WHERE id = ?
            """,
            (project_id,)
        ).fetchone()

    return row_to_dict(row)


def get_all_projects(limit=100):
    limit = max(1, min(int(limit), 500))

    with database_connection() as db:
        rows = db.execute(
            """
            SELECT *
            FROM projects
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (limit,)
        ).fetchall()

    return [dict(row) for row in rows]


def get_project_scenes(project_id):
    project_id = clean_text(project_id, 100)

    with database_connection() as db:
        rows = db.execute(
            """
            SELECT *
            FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,)
        ).fetchall()

    return [dict(row) for row in rows]


def get_scene(scene_id):
    scene_id = clean_text(scene_id, 100)

    with database_connection() as db:
        row = db.execute(
            """
            SELECT *
            FROM scenes
            WHERE id = ?
            """,
            (scene_id,)
        ).fetchone()

    return row_to_dict(row)


# ============================================================
# 2. PROJECT VALIDATION
# ============================================================

def validate_project_data(data):
    if not isinstance(data, dict):
        raise ValueError("Project data must be an object.")

    topic = clean_text(data.get("topic"), 1000)

    if not topic:
        raise ValueError("Video Topic is required.")

    channel_name = clean_text(
        data.get("channel_name", APP_NAME),
        150
    )

    title = clean_text(
        data.get("title", topic),
        250
    )

    language = clean_text(
        data.get("language", DEFAULT_LANGUAGE),
        30
    ).title()

    if language not in ALLOWED_LANGUAGES:
        language = DEFAULT_LANGUAGE

    gender = clean_text(
        data.get(
            "voice_gender",
            data.get("gender", DEFAULT_GENDER)
        ),
        30
    ).title()

    if gender not in ("Male", "Female"):
        gender = DEFAULT_GENDER

    duration = data.get("duration", 1)

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        duration = 1

    if duration not in ALLOWED_DURATIONS:
        raise ValueError(
            "Duration must be 1, 3, 5, or 10 minutes."
        )

    aspect_ratio = clean_text(
        data.get("aspect_ratio", "16:9"),
        10
    )

    if aspect_ratio not in ALLOWED_ASPECT_RATIOS:
        aspect_ratio = "16:9"

    audience = clean_text(
        data.get("audience", "India"),
        80
    )

    studio_mode = clean_text(
        data.get("studio_mode", "general"),
        50
    ).lower()

    allowed_modes = {
        "general",
        "village",
        "farming",
        "tractor",
        "culture",
        "festival",
        "childhood",
        "technology",
        "ai",
        "future",
        "education",
        "shorts"
    }

    if studio_mode not in allowed_modes:
        studio_mode = "general"

    voice_id = get_voice_id(language, gender)

    return {
        "channel_name": channel_name or APP_NAME,
        "title": title or topic,
        "topic": topic,
        "language": language,
        "voice_gender": gender,
        "voice_id": voice_id,
        "duration": duration,
        "aspect_ratio": aspect_ratio,
        "audience": audience or "India",
        "studio_mode": studio_mode
    }


# ============================================================
# 3. CREATE PROJECT
# ============================================================

def create_project(data):
    project_data = validate_project_data(data)

    project_id = make_id()
    now = utc_now()

    project = {
        "id": project_id,
        **project_data,
        "status": "draft",
        "script": "",
        "metadata_json": json_text({
            "created_by": "Village AI Video Studio PRO",
            "version": APP_VERSION
        }),
        "created_at": now,
        "updated_at": now
    }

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
            VALUES (
                :id,
                :channel_name,
                :title,
                :topic,
                :language,
                :voice_gender,
                :voice_id,
                :duration,
                :aspect_ratio,
                :audience,
                :studio_mode,
                :status,
                :script,
                :metadata_json,
                :created_at,
                :updated_at
            )
            """,
            project
        )

    make_project_folder(project_id)

    logger.info("Project created: %s", project_id)

    return get_project(project_id)


# ============================================================
# 4. UPDATE PROJECT
# ============================================================

def update_project(project_id, data):
    current = get_project(project_id)

    if not current:
        raise ValueError("Project not found.")

    if not isinstance(data, dict):
        raise ValueError("Invalid project update data.")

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

    for key in allowed_fields:
        if key in data:
            merged[key] = data[key]

    updated = validate_project_data(merged)

    with database_connection() as db:
        db.execute(
            """
            UPDATE projects
            SET
                channel_name = ?,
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
                updated["channel_name"],
                updated["title"],
                updated["topic"],
                updated["language"],
                updated["voice_gender"],
                updated["voice_id"],
                updated["duration"],
                updated["aspect_ratio"],
                updated["audience"],
                updated["studio_mode"],
                utc_now(),
                project_id
            )
        )

    return get_project(project_id)


# ============================================================
# 5. SAVE PROJECT SCRIPT
# ============================================================

def save_project_script(project_id, script):
    script = clean_text(script, MAX_SCRIPT_LENGTH)

    if not get_project(project_id):
        raise ValueError("Project not found.")

    with database_connection() as db:
        db.execute(
            """
            UPDATE projects
            SET script = ?, updated_at = ?
            WHERE id = ?
            """,
            (script, utc_now(), project_id)
        )

    return True


# ============================================================
# 6. DELETE PROJECT
# ============================================================

def delete_project(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    with database_connection() as db:
        db.execute(
            "DELETE FROM projects WHERE id = ?",
            (project_id,)
        )

    logger.info("Project deleted: %s", project_id)

    return True


# ============================================================
# 7. SCENE VALIDATION
# ============================================================

def validate_scene_data(data):
    if not isinstance(data, dict):
        raise ValueError("Scene data must be an object.")

    try:
        scene_number = int(data.get("scene_number", 1))
    except (TypeError, ValueError):
        scene_number = 1

    if scene_number < 1 or scene_number > MAX_SCENES:
        raise ValueError("Invalid scene number.")

    try:
        duration = float(data.get("duration_seconds", 6))
    except (TypeError, ValueError):
        duration = 6

    duration = max(1.0, min(duration, 600.0))

    return {
        "scene_number": scene_number,
        "title": clean_text(data.get("title"), 250),
        "narration": clean_text(
            data.get("narration"),
            MAX_SCRIPT_LENGTH
        ),
        "image_prompt": clean_text(
            data.get("image_prompt"),
            5000
        ),
        "video_prompt": clean_text(
            data.get("video_prompt"),
            5000
        ),
        "duration_seconds": duration
    }


# ============================================================
# 8. CREATE SCENE
# ============================================================

def create_scene(project_id, data):
    if not get_project(project_id):
        raise ValueError("Project not found.")

    scene_data = validate_scene_data(data)

    scene_id = make_id()
    now = utc_now()

    scene = {
        "id": scene_id,
        "project_id": project_id,
        **scene_data,
        "image_path": "",
        "video_path": "",
        "audio_path": "",
        "status": "pending",
        "metadata_json": "{}",
        "created_at": now,
        "updated_at": now
    }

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
            VALUES (
                :id,
                :project_id,
                :scene_number,
                :title,
                :narration,
                :image_prompt,
                :video_prompt,
                :image_path,
                :video_path,
                :audio_path,
                :duration_seconds,
                :status,
                :metadata_json,
                :created_at,
                :updated_at
            )
            """,
            scene
        )

    return get_scene(scene_id)


# ============================================================
# 9. UPDATE SCENE
# ============================================================

def update_scene(scene_id, data):
    current = get_scene(scene_id)

    if not current:
        raise ValueError("Scene not found.")

    if not isinstance(data, dict):
        raise ValueError("Invalid scene update data.")

    merged = {
        "scene_number": current["scene_number"],
        "title": current["title"],
        "narration": current["narration"],
        "image_prompt": current["image_prompt"],
        "video_prompt": current["video_prompt"],
        "duration_seconds": current["duration_seconds"]
    }

    for key in merged:
        if key in data:
            merged[key] = data[key]

    scene_data = validate_scene_data(merged)

    with database_connection() as db:
        db.execute(
            """
            UPDATE scenes
            SET
                scene_number = ?,
                title = ?,
                narration = ?,
                image_prompt = ?,
                video_prompt = ?,
                duration_seconds = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                scene_data["scene_number"],
                scene_data["title"],
                scene_data["narration"],
                scene_data["image_prompt"],
                scene_data["video_prompt"],
                scene_data["duration_seconds"],
                utc_now(),
                scene_id
            )
        )

    return get_scene(scene_id)


# ============================================================
# 10. DELETE SCENE
# ============================================================

def delete_scene(scene_id):
    scene = get_scene(scene_id)

    if not scene:
        raise ValueError("Scene not found.")

    with database_connection() as db:
        db.execute(
            "DELETE FROM scenes WHERE id = ?",
            (scene_id,)
        )

    return True


# ============================================================
# 11. SAFE SCENE REPLACEMENT
# ============================================================

def replace_project_scenes(project_id, scene_list):
    """
    Replace scenes in one database transaction.
    Old scenes remain intact if insertion fails.
    """

    if not get_project(project_id):
        raise ValueError("Project not found.")

    if not isinstance(scene_list, list):
        raise ValueError("Scene list must be a list.")

    if not scene_list:
        raise ValueError("At least one scene is required.")

    if len(scene_list) > MAX_SCENES:
        raise ValueError("Too many scenes.")

    validated = [
        validate_scene_data(item)
        for item in scene_list
    ]

    now = utc_now()
    created = []

    with database_connection() as db:
        db.execute(
            "DELETE FROM scenes WHERE project_id = ?",
            (project_id,)
        )

        for item in validated:
            scene_id = make_id()

            scene = {
                "id": scene_id,
                "project_id": project_id,
                **item,
                "image_path": "",
                "video_path": "",
                "audio_path": "",
                "status": "pending",
                "metadata_json": "{}",
                "created_at": now,
                "updated_at": now
            }

            db.execute(
                """
                INSERT INTO scenes (
                    id, project_id, scene_number,
                    title, narration, image_prompt,
                    video_prompt, image_path, video_path,
                    audio_path, duration_seconds, status,
                    metadata_json, created_at, updated_at
                )
                VALUES (
                    :id, :project_id, :scene_number,
                    :title, :narration, :image_prompt,
                    :video_prompt, :image_path, :video_path,
                    :audio_path, :duration_seconds, :status,
                    :metadata_json, :created_at, :updated_at
                )
                """,
                scene
            )

            created.append(scene_id)

    logger.info(
        "Replaced scenes for project %s: %s scenes",
        project_id,
        len(created)
    )

    return get_project_scenes(project_id)


# ============================================================
# END OF PART 2 OF 15
# ============================================================
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 3 OF 15 — SCRIPT BUILDER & SCENE PLANNER
# ============================================================

def split_text_into_paragraphs(text, max_chars=900):
    """
    Split long text into readable paragraphs without losing content.
    """
    text = clean_text(text)

    if not text:
        return []

    paragraphs = [
        p.strip()
        for p in re.split(r"\n\s*\n", text)
        if p.strip()
    ]

    if not paragraphs:
        paragraphs = [text]

    result = []

    for paragraph in paragraphs:
        if len(paragraph) <= max_chars:
            result.append(paragraph)
            continue

        sentences = re.split(r"(?<=[.!?।])\s+", paragraph)
        current = ""

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue

            if len(current) + len(sentence) + 1 <= max_chars:
                current = (current + " " + sentence).strip()
            else:
                if current:
                    result.append(current)

                if len(sentence) <= max_chars:
                    current = sentence
                else:
                    for start in range(0, len(sentence), max_chars):
                        piece = sentence[start:start + max_chars].strip()
                        if piece:
                            result.append(piece)
                    current = ""

        if current:
            result.append(current)

    return result


def split_text_evenly(text, count):
    """
    Divide complete text into approximately equal scene sections.
    All source text is retained.
    """
    text = clean_text(text)
    count = max(1, min(int(count), MAX_SCENES))

    if not text:
        return []

    words = text.split()
    if not words:
        return []

    total_words = len(words)
    base_size = total_words // count
    remainder = total_words % count

    sections = []
    position = 0

    for index in range(count):
        size = base_size + (1 if index < remainder else 0)

        if size <= 0:
            continue

        section_words = words[position:position + size]
        position += size

        section = " ".join(section_words).strip()
        if section:
            sections.append(section)

    return sections


def estimate_speech_seconds(text, language="Hindi"):
    """
    Estimate spoken duration.
    This is a planning estimate, not an audio measurement.
    """
    text = clean_text(text)

    if not text:
        return 0

    words = len(text.split())

    if str(language).lower().startswith("hi"):
        words_per_minute = 115
    else:
        words_per_minute = 135

    seconds = (words / words_per_minute) * 60

    return max(3, int(round(seconds)))


def estimate_scene_count(duration_minutes, scene_seconds=10):
    """
    Estimate scene count using requested video duration.
    """
    duration_minutes = max(1, min(int(duration_minutes), 60))
    scene_seconds = max(5, min(int(scene_seconds), 60))

    total_seconds = duration_minutes * 60

    count = math.ceil(total_seconds / scene_seconds)

    return max(1, min(count, MAX_SCENES))


def build_basic_script(topic, channel_name="", language="Hindi",
                       duration_minutes=1, mode="standard"):
    """
    Build a complete structured starter script.
    This is a template-based generator and does not claim to use
    a paid or external AI text-generation service.
    """
    topic = clean_text(topic)
    channel_name = clean_text(channel_name) or APP_NAME

    if not topic:
        raise ValueError("Please enter a video topic.")

    duration_minutes = max(1, min(int(duration_minutes), 60))

    is_hindi = str(language).lower().startswith("hi")

    if is_hindi:
        opening = (
            f"नमस्कार दोस्तों! आपका स्वागत है {channel_name} में। "
            f"आज हम बात करने वाले हैं: {topic}।"
        )

        introduction = (
            f"इस वीडियो में हम {topic} को आसान भाषा में समझेंगे। "
            "हम इसके महत्वपूर्ण पहलुओं, उपयोग और इससे जुड़ी जरूरी "
            "जानकारी पर चर्चा करेंगे।"
        )

        explanation = (
            f"सबसे पहले समझते हैं कि {topic} क्या है और यह क्यों "
            "महत्वपूर्ण है। किसी भी विषय को सही तरीके से समझने के "
            "लिए उसके मूल विचार, काम करने के तरीके और वास्तविक "
            "उदाहरणों को जानना जरूरी होता है।"
        )

        example = (
            f"अब इसे एक आसान उदाहरण से समझते हैं। "
            f"जब हम {topic} को अपने रोजमर्रा के जीवन से जोड़कर "
            "देखते हैं, तो इसकी उपयोगिता और महत्व अधिक स्पष्ट "
            "हो जाता है।"
        )

        conclusion = (
            f"तो दोस्तों, आज हमने {topic} के बारे में महत्वपूर्ण "
            "बातें समझीं। उम्मीद है कि यह जानकारी आपके काम आएगी। "
            "वीडियो पसंद आए तो चैनल को सब्सक्राइब करें। धन्यवाद!"
        )

        headings = [
            "शानदार शुरुआत",
            "विषय का परिचय",
            "मुख्य जानकारी",
            "आसान उदाहरण",
            "महत्वपूर्ण बातें",
            "निष्कर्ष",
        ]

    else:
        opening = (
            f"Hello everyone! Welcome to {channel_name}. "
            f"Today, we are exploring {topic}."
        )

        introduction = (
            f"In this video, we will explain {topic} in a simple "
            "and practical way. We will explore its important "
            "features, uses, and key ideas."
        )

        explanation = (
            f"First, let's understand what {topic} means and why "
            "it matters. To understand any subject clearly, we "
            "should look at its basic idea, how it works, and "
            "where it can be useful."
        )

        example = (
            f"Let's consider a simple example. When we connect "
            f"{topic} with everyday situations, its importance "
            "becomes easier to understand."
        )

        conclusion = (
            f"That brings us to the end of our video about {topic}. "
            "We hope you found this information useful. "
            "Subscribe to the channel for more videos. Thank you!"
        )

        headings = [
            "Strong Opening",
            "Topic Introduction",
            "Main Information",
            "Simple Example",
            "Important Points",
            "Conclusion",
        ]

    sections = [
        opening,
        introduction,
        explanation,
        example,
        explanation,
        conclusion,
    ]

    # Repeat useful explanatory material to create a longer
    # template when a longer duration is requested.
    target_words = max(100, duration_minutes * 125)

    script_parts = []
    word_count = 0
    cycle = 0

    while word_count < target_words:
        section_index = cycle % len(sections)
        section = sections[section_index]

        if cycle >= len(sections):
            if is_hindi:
                section = (
                    f"{section} इस विषय को समझते समय हमें इसके "
                    "अलग-अलग पहलुओं पर भी ध्यान देना चाहिए। "
                    "सही जानकारी और व्यावहारिक उदाहरण किसी भी "
                    "विषय को बेहतर तरीके से समझने में मदद करते हैं।"
                )
            else:
                section = (
                    f"{section} We should also consider the "
                    "different aspects of this subject. Clear "
                    "information and practical examples help "
                    "make the topic easier to understand."
                )

        script_parts.append(section)
        word_count += len(section.split())
        cycle += 1

        if cycle >= 100:
            break

    script = "\n\n".join(script_parts)

    return {
        "topic": topic,
        "channel_name": channel_name,
        "language": "Hindi" if is_hindi else "English",
        "duration_minutes": duration_minutes,
        "mode": mode,
        "script": script,
        "word_count": len(script.split()),
        "estimated_seconds": estimate_speech_seconds(
            script,
            "Hindi" if is_hindi else "English"
        ),
    }


def build_scene_plan(script, language="Hindi",
                     scene_seconds=10, aspect_ratio="16:9"):
    """
    Build scene records from the complete script.
    """
    script = clean_text(script)

    if not script:
        raise ValueError("Script is empty. Generate or enter a script first.")

    paragraphs = split_text_into_paragraphs(
        script,
        max_chars=900
    )

    if not paragraphs:
        raise ValueError("Could not create scene paragraphs.")

    scene_seconds = max(5, min(int(scene_seconds), 60))

    # Use paragraph groups so that all script text is retained.
    estimated_total = estimate_speech_seconds(script, language)
    desired_count = max(
        1,
        min(
            MAX_SCENES,
            math.ceil(estimated_total / scene_seconds)
        )
    )

    # If there are fewer paragraphs than desired scenes,
    # split the full text evenly.
    if len(paragraphs) < desired_count:
        sections = split_text_evenly(script, desired_count)
    else:
        sections = paragraphs

    if not sections:
        sections = [script]

    scenes = []

    for index, content in enumerate(sections[:MAX_SCENES], start=1):
        content = clean_text(content)

        scenes.append({
            "scene_number": index,
            "title": f"Scene {index:02d}",
            "script": content,
            "duration": estimate_speech_seconds(content, language),
            "aspect_ratio": aspect_ratio,
            "image_prompt": (
                f"Cinematic visual for: {content[:350]}. "
                f"Aspect ratio {aspect_ratio}. "
                "High quality, clear subject, natural lighting, "
                "no watermark, no unwanted text."
            ),
            "video_prompt": (
                f"Create a visual scene representing: {content[:350]}. "
                "Use smooth cinematic camera movement and natural "
                "visual storytelling."
            ),
            "status": "planned",
        })

    return scenes


def build_shorts_script(topic, language="English"):
    """
    Create a short-form video script.
    """
    topic = clean_text(topic)

    if not topic:
        raise ValueError("Please enter a Shorts topic.")

    if str(language).lower().startswith("hi"):
        return (
            f"क्या आप जानते हैं? {topic} के बारे में एक खास बात "
            "जो आपको जरूर जाननी चाहिए! इस विषय को समझना आसान है, "
            "लेकिन इसका महत्व बहुत बड़ा हो सकता है। पूरी जानकारी "
            "के लिए जुड़े रहिए और ऐसे वीडियो के लिए चैनल को "
            "सब्सक्राइब कीजिए!"
        )

    return (
        f"Did you know this about {topic}? "
        "Here is one important thing you should understand. "
        "This topic may be more interesting than you think. "
        "Follow for more simple and useful videos!"
    )


def build_thumbnail_prompt(topic, style="cinematic",
                           language="English"):
    """
    Create a thumbnail image prompt.
    """
    topic = clean_text(topic)

    if not topic:
        raise ValueError("Please enter a thumbnail topic.")

    return (
        f"Create a professional YouTube thumbnail about {topic}. "
        f"Visual style: {clean_text(style)}. "
        "Use a clear central subject, strong visual contrast, "
        "balanced composition, detailed background, sharp focus, "
        "professional lighting, and a visually engaging design. "
        "16:9 landscape composition. Avoid watermarks."
    )


def build_image_prompt(topic, scene_description="",
                       aspect_ratio="16:9"):
    """
    Create a scene image prompt.
    """
    topic = clean_text(topic)
    scene_description = clean_text(scene_description)

    if not topic:
        raise ValueError("Please enter a topic.")

    description = scene_description or topic

    return (
        f"High quality cinematic image representing {description}. "
        f"Overall topic: {topic}. "
        f"Aspect ratio: {aspect_ratio}. "
        "Detailed environment, realistic lighting, clear composition, "
        "professional visual storytelling, no watermark, no logo, "
        "no unwanted text."
    )


def build_seo_package(topic, channel_name="",
                      language="English"):
    """
    Create a basic SEO package using the topic.
    """
    topic = clean_text(topic)
    channel_name = clean_text(channel_name)

    if not topic:
        raise ValueError("Please enter an SEO topic.")

    words = re.findall(r"[A-Za-z0-9\u0900-\u097F]+", topic.lower())

    keywords = []
    for word in words:
        if word not in keywords and len(word) > 1:
            keywords.append(word)

    tags = [
        topic,
        f"{topic} explained",
        f"{topic} guide",
        f"{topic} facts",
        f"{topic} tutorial",
        "technology",
        "education",
        "informative video",
    ]

    title = topic[:95]

    if str(language).lower().startswith("hi"):
        description = (
            f"इस वीडियो में हम {topic} के बारे में आसान भाषा में "
            "महत्वपूर्ण जानकारी साझा कर रहे हैं। वीडियो को अंत तक "
            "देखें और अपनी राय कमेंट में बताएं।"
        )
    else:
        description = (
            f"In this video, we explore {topic} with simple "
            "explanations and useful information. Watch until "
            "the end and share your thoughts in the comments."
        )

    if channel_name:
        description += f"\n\nChannel: {channel_name}"

    return {
        "title": title,
        "description": description,
        "tags": tags,
        "keywords": keywords,
        "hashtags": [
            "#" + re.sub(r"[^A-Za-z0-9]", "", word)
            for word in words[:5]
            if re.sub(r"[^A-Za-z0-9]", "", word)
        ],
    }


def build_background_music_plan(mood="cinematic",
                                duration_minutes=1):
    """
    Create a music planning description.
    This does not download copyrighted music.
    """
    mood = clean_text(mood) or "cinematic"
    duration_minutes = max(1, min(int(duration_minutes), 60))

    return {
        "mood": mood,
        "duration_minutes": duration_minutes,
        "music_prompt": (
            f"Create original royalty-free background music with a "
            f"{mood} mood, suitable for a {duration_minutes}-minute "
            "informational YouTube video. Keep the music balanced "
            "under narration and avoid sudden loud changes."
        ),
        "mixing_note": (
            "Keep narration clearly audible. Use only music that "
            "you own or are licensed to use."
        ),
    }


# ============================================================
# END OF PART 3 OF 15
# ============================================================
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 4 OF 15 — PROJECT & SCENE API ROUTES
# ============================================================

def api_success(data=None, message="Success", status=200):
    return jsonify({
        "success": True,
        "message": message,
        "data": data if data is not None else {},
    }), status


def api_error(message="Request failed", status=400, errors=None):
    payload = {
        "success": False,
        "message": str(message),
    }

    if errors:
        payload["errors"] = errors

    return jsonify(payload), status


def get_request_json():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {}

    return data


def get_safe_limit(default=100, maximum=500):
    try:
        value = int(request.args.get("limit", default))
    except (TypeError, ValueError):
        value = default

    return max(1, min(value, maximum))


def require_project(project_id):
    project = get_project(project_id)

    if not project:
        return None, api_error("Project not found.", 404)

    return project, None


def require_scene(scene_id):
    scene = get_scene(scene_id)

    if not scene:
        return None, api_error("Scene not found.", 404)

    return scene, None


@app.route("/api/csrf-token", methods=["GET"])
def api_csrf_token():
    token = get_csrf_token()

    response = jsonify({
        "success": True,
        "csrf_token": token,
    })

    response.headers["Cache-Control"] = "no-store"

    return response


@app.route("/api/projects", methods=["GET"])
def api_list_projects():
    try:
        projects = get_all_projects(
            limit=get_safe_limit(default=100, maximum=500)
        )

        return api_success({
            "projects": projects,
            "count": len(projects),
        }, "Projects loaded.")

    except Exception:
        app.logger.exception("Project list failed")
        return api_error("Could not load projects.", 500)


@app.route("/api/projects", methods=["POST"])
@csrf_protected
def api_create_project():
    data = get_request_json()

    try:
        project = create_project(data)

        return api_success(
            {"project": project},
            "Project created successfully.",
            201
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Project creation failed")
        return api_error("Could not create project.", 500)


@app.route("/api/projects/<project_id>", methods=["GET"])
def api_get_project(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    try:
        scenes = get_project_scenes(project_id)

        project["scenes"] = scenes
        project["scene_count"] = len(scenes)

        return api_success(
            {"project": project},
            "Project loaded."
        )

    except Exception:
        app.logger.exception("Project read failed")
        return api_error("Could not load project.", 500)


@app.route("/api/projects/<project_id>", methods=["PUT"])
@csrf_protected
def api_update_project(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        updated = update_project(project_id, data)

        return api_success(
            {"project": updated},
            "Project updated."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Project update failed")
        return api_error("Could not update project.", 500)


@app.route("/api/projects/<project_id>", methods=["DELETE"])
@csrf_protected
def api_delete_project(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    try:
        deleted = delete_project(project_id)

        if not deleted:
            return api_error("Project could not be deleted.", 400)

        return api_success(
            {"project_id": project_id},
            "Project deleted."
        )

    except Exception:
        app.logger.exception("Project deletion failed")
        return api_error("Could not delete project.", 500)


@app.route("/api/generate", methods=["POST"])
@csrf_protected
def api_generate_project():
    data = get_request_json()

    try:
        generated = build_basic_script(
            topic=data.get("topic", ""),
            channel_name=data.get("channel_name", ""),
            language=data.get("language", "Hindi"),
            duration_minutes=data.get("duration_minutes", 1),
            mode=data.get("mode", "standard"),
        )

        project_data = {
            "title": data.get("title") or generated["topic"],
            "topic": generated["topic"],
            "channel_name": generated["channel_name"],
            "language": generated["language"],
            "duration_minutes": generated["duration_minutes"],
            "mode": generated["mode"],
            "script": generated["script"],
            "voice_gender": data.get("voice_gender", "female"),
            "aspect_ratio": data.get("aspect_ratio", "16:9"),
            "audience": data.get("audience", "global"),
        }

        project = create_project(project_data)

        return api_success({
            "project": project,
            "script": generated["script"],
            "word_count": generated["word_count"],
            "estimated_seconds": generated["estimated_seconds"],
        }, "Script and project generated.", 201)

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Project generation failed")
        return api_error("Could not generate project.", 500)


@app.route("/api/projects/<project_id>/script", methods=["PUT"])
@csrf_protected
def api_save_script(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()
    script = clean_text(data.get("script", ""))

    if not script:
        return api_error("Script cannot be empty.", 400)

    if len(script) > MAX_SCRIPT_LENGTH:
        return api_error(
            f"Script is too long. Maximum is {MAX_SCRIPT_LENGTH} characters.",
            413
        )

    try:
        save_project_script(project_id, script)

        return api_success({
            "project_id": project_id,
            "character_count": len(script),
            "word_count": len(script.split()),
        }, "Script saved.")

    except Exception:
        app.logger.exception("Script save failed")
        return api_error("Could not save script.", 500)


@app.route("/api/projects/<project_id>/scenes", methods=["GET"])
def api_list_scenes(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    try:
        scenes = get_project_scenes(project_id)

        return api_success({
            "project_id": project_id,
            "scenes": scenes,
            "count": len(scenes),
        }, "Scenes loaded.")

    except Exception:
        app.logger.exception("Scene list failed")
        return api_error("Could not load scenes.", 500)


@app.route("/api/projects/<project_id>/scenes/generate", methods=["POST"])
@csrf_protected
def api_generate_scenes(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    script = clean_text(
        data.get("script") or project.get("script", "")
    )

    if not script:
        return api_error(
            "Project script is empty. Save or generate a script first.",
            400
        )

    try:
        scene_seconds = int(data.get("scene_seconds", 10))
        aspect_ratio = data.get(
            "aspect_ratio",
            project.get("aspect_ratio", "16:9")
        )

        if aspect_ratio not in ASPECT_RATIOS:
            aspect_ratio = "16:9"

        scenes = build_scene_plan(
            script=script,
            language=project.get("language", "Hindi"),
            scene_seconds=scene_seconds,
            aspect_ratio=aspect_ratio,
        )

        saved_scenes = replace_project_scenes(
            project_id,
            scenes
        )

        return api_success({
            "project_id": project_id,
            "scenes": saved_scenes,
            "count": len(saved_scenes),
        }, "Scene plan generated.")

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Scene generation failed")
        return api_error("Could not generate scenes.", 500)


@app.route("/api/scenes/<scene_id>", methods=["GET"])
def api_get_scene(scene_id):
    scene, error = require_scene(scene_id)

    if error:
        return error

    return api_success({"scene": scene}, "Scene loaded.")


@app.route("/api/scenes/<scene_id>", methods=["PUT"])
@csrf_protected
def api_update_scene(scene_id):
    scene, error = require_scene(scene_id)

    if error:
        return error

    data = get_request_json()

    try:
        updated = update_scene(scene_id, data)

        return api_success(
            {"scene": updated},
            "Scene updated."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Scene update failed")
        return api_error("Could not update scene.", 500)


@app.route("/api/scenes/<scene_id>", methods=["DELETE"])
@csrf_protected
def api_delete_scene(scene_id):
    scene, error = require_scene(scene_id)

    if error:
        return error

    try:
        deleted = delete_scene(scene_id)

        if not deleted:
            return api_error("Scene could not be deleted.", 400)

        return api_success(
            {"scene_id": scene_id},
            "Scene deleted."
        )

    except Exception:
        app.logger.exception("Scene deletion failed")
        return api_error("Could not delete scene.", 500)


@app.route("/api/projects/<project_id>/shorts", methods=["POST"])
@csrf_protected
def api_generate_shorts(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    topic = clean_text(
        data.get("topic") or project.get("topic", "")
    )

    try:
        shorts_script = build_shorts_script(
            topic,
            data.get("language", project.get("language", "English"))
        )

        return api_success({
            "project_id": project_id,
            "shorts_script": shorts_script,
        }, "Shorts script created.")

    except ValueError as exc:
        return api_error(str(exc), 400)


@app.route("/api/projects/<project_id>/thumbnail-prompt", methods=["POST"])
@csrf_protected
def api_thumbnail_prompt(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        prompt = build_thumbnail_prompt(
            data.get("topic") or project.get("topic", ""),
            data.get("style", "cinematic"),
            project.get("language", "English"),
        )

        return api_success({
            "project_id": project_id,
            "thumbnail_prompt": prompt,
        }, "Thumbnail prompt created.")

    except ValueError as exc:
        return api_error(str(exc), 400)


@app.route("/api/projects/<project_id>/image-prompt", methods=["POST"])
@csrf_protected
def api_image_prompt(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        prompt = build_image_prompt(
            data.get("topic") or project.get("topic", ""),
            data.get("scene_description", ""),
            data.get("aspect_ratio", project.get("aspect_ratio", "16:9")),
        )

        return api_success({
            "project_id": project_id,
            "image_prompt": prompt,
        }, "Image prompt created.")

    except ValueError as exc:
        return api_error(str(exc), 400)


@app.route("/api/projects/<project_id>/seo", methods=["POST"])
@csrf_protected
def api_project_seo(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        seo = build_seo_package(
            data.get("topic") or project.get("topic", ""),
            project.get("channel_name", ""),
            data.get("language", project.get("language", "English")),
        )

        return api_success({
            "project_id": project_id,
            "seo": seo,
        }, "SEO package created.")

    except ValueError as exc:
        return api_error(str(exc), 400)


@app.route("/api/projects/<project_id>/music-plan", methods=["POST"])
@csrf_protected
def api_music_plan(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        plan = build_background_music_plan(
            data.get("mood", "cinematic"),
            project.get("duration_minutes", 1),
        )

        return api_success({
            "project_id": project_id,
            "music_plan": plan,
        }, "Music plan created.")

    except ValueError as exc:
        return api_error(str(exc), 400)


# ============================================================
# END OF PART 4 OF 15
# ============================================================
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 5 OF 15 — VOICE STUDIO & AUDIO GENERATION
# ============================================================

import asyncio
import inspect


def get_project_voice_settings(project):
    """
    Resolve the selected voice from project language and gender.
    """
    project = project or {}

    language = project.get("language", "Hindi")
    gender = project.get("voice_gender", "female")

    voice_id = get_voice_id(language, gender)

    return {
        "language": language,
        "gender": gender,
        "voice_id": voice_id,
    }


def validate_voice_selection(language, gender):
    """
    Validate one of the four supported voice combinations.
    """
    language = str(language or "Hindi").strip()
    gender = str(gender or "female").strip().lower()

    if language.lower() not in ("hindi", "english"):
        raise ValueError("Language must be Hindi or English.")

    if gender not in ("male", "female"):
        raise ValueError("Voice gender must be Male or Female.")

    voice_id = get_voice_id(language, gender)

    return {
        "language": language.title(),
        "gender": gender,
        "voice_id": voice_id,
    }


def run_async_task(coroutine):
    """
    Run an async TTS task safely from a synchronous Flask route.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)

    # Flask request handlers normally execute without an active loop.
    # If a loop exists, use a separate thread for the coroutine.
    result = {}
    error = {}

    def worker():
        try:
            result["value"] = asyncio.run(coroutine)
        except Exception as exc:
            error["value"] = exc

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()

    if "value" in error:
        raise error["value"]

    return result.get("value")


def generate_tts_audio(text, output_path, voice_id):
    """
    Generate MP3 audio using the free edge-tts Python package.
    Requires internet access from the server.
    """
    text = clean_text(text)

    if not text:
        raise ValueError("Audio text cannot be empty.")

    if len(text) > MAX_SCRIPT_LENGTH:
        raise ValueError("Audio text is too long.")

    if not voice_id:
        raise ValueError("Voice selection is missing.")

    try:
        import edge_tts
    except ImportError as exc:
        raise RuntimeError(
            "edge-tts is not installed. Add edge-tts to requirements.txt."
        ) from exc

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    async def _generate():
        communicator = edge_tts.Communicate(
            text=text,
            voice=voice_id,
        )
        await communicator.save(str(output_path))

    run_async_task(_generate())

    if not output_path.exists() or output_path.stat().st_size <= 0:
        raise RuntimeError("TTS did not create a valid audio file.")

    return {
        "file_path": str(output_path),
        "file_name": output_path.name,
        "file_size": output_path.stat().st_size,
        "voice_id": voice_id,
        "format": "mp3",
    }


def generate_project_audio(project_id):
    """
    Generate one complete narration MP3 for a project.
    """
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    script = clean_text(project.get("script", ""))

    if not script:
        raise ValueError("Project script is empty.")

    voice = get_project_voice_settings(project)

    project_folder = make_project_folder(project_id)
    audio_folder = project_folder / "audio"
    audio_folder.mkdir(parents=True, exist_ok=True)

    output_path = audio_folder / "full_narration.mp3"

    result = generate_tts_audio(
        text=script,
        output_path=output_path,
        voice_id=voice["voice_id"],
    )

    return {
        "project_id": project_id,
        "audio": result,
        "voice": voice,
    }


def generate_scene_audio(scene_id):
    """
    Generate an MP3 for an individual scene.
    """
    scene = get_scene(scene_id)

    if not scene:
        raise ValueError("Scene not found.")

    project_id = scene.get("project_id")
    project = get_project(project_id)

    if not project:
        raise ValueError("Parent project not found.")

    text = clean_text(scene.get("script", ""))

    if not text:
        raise ValueError("Scene script is empty.")

    voice = get_project_voice_settings(project)

    project_folder = make_project_folder(project_id)
    audio_folder = project_folder / "audio" / "scenes"
    audio_folder.mkdir(parents=True, exist_ok=True)

    scene_number = scene.get("scene_number", 1)

    output_path = audio_folder / (
        f"scene_{int(scene_number):02d}_{scene_id}.mp3"
    )

    result = generate_tts_audio(
        text=text,
        output_path=output_path,
        voice_id=voice["voice_id"],
    )

    update_scene(scene_id, {
        "audio_path": str(output_path),
        "audio_file": output_path.name,
        "audio_status": "generated",
    })

    return {
        "scene_id": scene_id,
        "project_id": project_id,
        "audio": result,
        "voice": voice,
    }


@app.route("/api/voices", methods=["GET"])
def api_available_voices():
    return api_success({
        "voices": [
            {
                "language": "Hindi",
                "gender": "male",
                "label": "Hindi Male — Madhur",
                "voice_id": VOICE_OPTIONS["hindi"]["male"],
            },
            {
                "language": "Hindi",
                "gender": "female",
                "label": "Hindi Female — Swara",
                "voice_id": VOICE_OPTIONS["hindi"]["female"],
            },
            {
                "language": "English",
                "gender": "male",
                "label": "English Male — Guy",
                "voice_id": VOICE_OPTIONS["english"]["male"],
            },
            {
                "language": "English",
                "gender": "female",
                "label": "English Female — Jenny",
                "voice_id": VOICE_OPTIONS["english"]["female"],
            },
        ]
    }, "Available voices loaded.")


@app.route("/api/projects/<project_id>/voice", methods=["PUT"])
@csrf_protected
def api_update_project_voice(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        selected = validate_voice_selection(
            data.get("language", project.get("language", "Hindi")),
            data.get("gender", project.get("voice_gender", "female")),
        )

        updated = update_project(project_id, {
            "language": selected["language"],
            "voice_gender": selected["gender"],
        })

        return api_success({
            "project": updated,
            "voice": selected,
        }, "Voice settings updated.")

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Voice settings update failed")
        return api_error("Could not update voice settings.", 500)


@app.route("/api/projects/<project_id>/audio/generate", methods=["POST"])
@csrf_protected
def api_generate_project_audio(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    try:
        result = generate_project_audio(project_id)

        return api_success(
            result,
            "Full narration audio generated."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Full narration generation failed")
        return api_error(
            "Audio generation failed. Check server logs and internet access.",
            500
        )


@app.route("/api/scenes/<scene_id>/audio/generate", methods=["POST"])
@csrf_protected
def api_generate_scene_audio(scene_id):
    scene, error = require_scene(scene_id)

    if error:
        return error

    try:
        result = generate_scene_audio(scene_id)

        return api_success(
            result,
            "Scene audio generated."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Scene audio generation failed")
        return api_error(
            "Scene audio generation failed. Check server logs and internet access.",
            500
        )


@app.route("/api/projects/<project_id>/audio/status", methods=["GET"])
def api_project_audio_status(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    project_folder = make_project_folder(project_id)
    audio_folder = project_folder / "audio"

    full_audio = audio_folder / "full_narration.mp3"

    scene_audio = []

    scene_folder = audio_folder / "scenes"

    if scene_folder.exists():
        for file_path in sorted(scene_folder.glob("*.mp3")):
            scene_audio.append({
                "file_name": file_path.name,
                "file_size": file_path.stat().st_size,
                "created_at": datetime.fromtimestamp(
                    file_path.stat().st_mtime,
                    tz=timezone.utc
                ).isoformat(),
            })

    return api_success({
        "project_id": project_id,
        "full_audio_exists": full_audio.exists(),
        "full_audio_size": (
            full_audio.stat().st_size if full_audio.exists() else 0
        ),
        "scene_audio": scene_audio,
        "scene_audio_count": len(scene_audio),
    }, "Audio status loaded.")


@app.route("/api/projects/<project_id>/audio/download", methods=["GET"])
def api_download_project_audio(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    audio_path = (
        make_project_folder(project_id)
        / "audio"
        / "full_narration.mp3"
    )

    if not audio_path.exists():
        return api_error(
            "Audio file not found. Generate narration first.",
            404
        )

    return send_file(
        audio_path,
        as_attachment=True,
        download_name="full_narration.mp3",
        mimetype="audio/mpeg",
    )


@app.route("/api/scenes/<scene_id>/audio/download", methods=["GET"])
def api_download_scene_audio(scene_id):
    scene, error = require_scene(scene_id)

    if error:
        return error

    project_id = scene.get("project_id")

    audio_path = (
        make_project_folder(project_id)
        / "audio"
        / "scenes"
        / f"scene_{int(scene.get('scene_number', 1)):02d}_{scene_id}.mp3"
    )

    if not audio_path.exists():
        return api_error(
            "Scene audio not found. Generate it first.",
            404
        )

    return send_file(
        audio_path,
        as_attachment=True,
        download_name=f"scene_{int(scene.get('scene_number', 1)):02d}.mp3",
        mimetype="audio/mpeg",
    )


# ============================================================
# END OF PART 5 OF 15
# ============================================================
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 6 OF 15 — MEDIA UPLOAD & AUDIO ZIP EXPORT
# ============================================================

import tempfile


# ------------------------------------------------------------
# ALLOWED MEDIA FILE TYPES
# ------------------------------------------------------------

ALLOWED_MEDIA_EXTENSIONS = {
    "image": {
        ".jpg", ".jpeg", ".png", ".webp", ".gif"
    },
    "video": {
        ".mp4", ".mov", ".m4v", ".webm", ".avi"
    },
    "audio": {
        ".mp3", ".wav", ".m4a", ".aac", ".ogg"
    },
}


def detect_media_type(filename):
    """
    Detect whether a file is an image, video, or audio file.
    """
    extension = Path(filename).suffix.lower()

    for media_type, extensions in ALLOWED_MEDIA_EXTENSIONS.items():
        if extension in extensions:
            return media_type

    return None


def validate_media_file(file_storage):
    """
    Validate uploaded file name and extension.
    """
    if not file_storage:
        raise ValueError("No file was selected.")

    original_name = secure_filename(
        file_storage.filename or ""
    )

    if not original_name:
        raise ValueError("Invalid file name.")

    media_type = detect_media_type(original_name)

    if not media_type:
        raise ValueError(
            "Unsupported file type. Upload an image, video, or audio file."
        )

    return original_name, media_type


def get_media_record(media_id):
    """
    Read one media record from the database.
    """
    with database_connection() as connection:
        row = connection.execute(
            """
            SELECT *
            FROM media_files
            WHERE id = ?
            LIMIT 1
            """,
            (media_id,)
        ).fetchone()

    return row_to_dict(row)


def get_project_media(project_id):
    """
    Return media records belonging to a project.
    """
    with database_connection() as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM media_files
            WHERE project_id = ?
            ORDER BY created_at DESC
            """,
            (project_id,)
        ).fetchall()

    return [row_to_dict(row) for row in rows]


def save_media_record(project_id, scene_id, media_type,
                      filename, file_path, file_size, mime_type):
    """
    Save uploaded media metadata.
    Supports both filename and file_name database columns.
    """
    media_id = make_id()
    created_at = utc_now()

    columns = get_table_columns("media_files")

    values = {
        "id": media_id,
        "project_id": project_id,
        "scene_id": scene_id,
        "media_type": media_type,
        "filename": filename,
        "file_name": filename,
        "file_path": str(file_path),
        "file_size": int(file_size),
        "mime_type": mime_type,
        "created_at": created_at,
    }

    insert_columns = [
        column for column in values
        if column in columns
    ]

    if not insert_columns:
        raise RuntimeError("Media database table is not configured.")

    placeholders = ", ".join(
        ["?"] * len(insert_columns)
    )

    column_sql = ", ".join(
        [f'"{column}"' for column in insert_columns]
    )

    parameters = [
        values[column] for column in insert_columns
    ]

    with database_connection() as connection:
        connection.execute(
            f"""
            INSERT INTO media_files ({column_sql})
            VALUES ({placeholders})
            """,
            parameters
        )

    return get_media_record(media_id)


def safe_media_path(media_record):
    """
    Resolve a media file path and prevent access outside app data.
    """
    if not media_record:
        return None

    raw_path = media_record.get("file_path")

    if not raw_path:
        return None

    path = Path(raw_path).resolve()
    allowed_root = DATA_DIR.resolve()

    try:
        path.relative_to(allowed_root)
    except ValueError:
        return None

    return path


def delete_media_record(media_id):
    """
    Delete media metadata and its associated file.
    """
    media = get_media_record(media_id)

    if not media:
        return False

    file_path = safe_media_path(media)

    with database_connection() as connection:
        connection.execute(
            "DELETE FROM media_files WHERE id = ?",
            (media_id,)
        )

    if file_path and file_path.is_file():
        try:
            file_path.unlink()
        except OSError:
            app.logger.warning(
                "Could not remove media file: %s",
                file_path
            )

    return True


def get_scene_audio_files(project_id):
    """
    Collect generated scene audio files for a project.
    """
    project_folder = make_project_folder(project_id)

    audio_folder = project_folder / "audio" / "scenes"

    if not audio_folder.exists():
        return []

    files = [
        path for path in audio_folder.glob("*.mp3")
        if path.is_file()
    ]

    return sorted(files, key=lambda path: path.name)


def create_project_audio_zip(project_id):
    """
    Package all generated scene MP3 files into one ZIP.
    """
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    audio_files = get_scene_audio_files(project_id)

    if not audio_files:
        raise ValueError(
            "No scene audio files found. Generate scene audio first."
        )

    project_folder = make_project_folder(project_id)

    export_folder = project_folder / "exports"
    export_folder.mkdir(parents=True, exist_ok=True)

    zip_path = export_folder / "scene_audio_export.zip"

    with zipfile.ZipFile(
        zip_path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        for audio_file in audio_files:
            archive.write(
                audio_file,
                arcname=audio_file.name
            )

    if not zip_path.exists() or zip_path.stat().st_size <= 0:
        raise RuntimeError("Could not create audio ZIP.")

    return {
        "file_path": str(zip_path),
        "file_name": zip_path.name,
        "file_size": zip_path.stat().st_size,
        "audio_count": len(audio_files),
    }


# ------------------------------------------------------------
# MEDIA UPLOAD API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/media/upload",
    methods=["POST"]
)
@csrf_protected
def api_upload_project_media(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    uploaded_files = request.files.getlist("files")

    if not uploaded_files:
        single_file = request.files.get("file")

        if single_file:
            uploaded_files = [single_file]

    if not uploaded_files:
        return api_error("Please select at least one file.", 400)

    scene_id = request.form.get("scene_id", "").strip()

    if scene_id:
        scene = get_scene(scene_id)

        if not scene or scene.get("project_id") != project_id:
            return api_error(
                "Selected scene does not belong to this project.",
                400
            )

    saved_files = []
    failed_files = []

    project_folder = make_project_folder(project_id)
    media_folder = project_folder / "media"
    media_folder.mkdir(parents=True, exist_ok=True)

    for uploaded_file in uploaded_files:
        try:
            original_name, media_type = validate_media_file(
                uploaded_file
            )

            unique_name = (
                f"{uuid.uuid4().hex[:12]}_"
                f"{original_name}"
            )

            destination = media_folder / unique_name

            uploaded_file.save(destination)

            if not destination.exists():
                raise RuntimeError("Uploaded file was not saved.")

            file_size = destination.stat().st_size

            if file_size <= 0:
                destination.unlink(missing_ok=True)
                raise ValueError("Uploaded file is empty.")

            mime_type = (
                uploaded_file.mimetype
                or mimetypes.guess_type(original_name)[0]
                or "application/octet-stream"
            )

            record = save_media_record(
                project_id=project_id,
                scene_id=scene_id or None,
                media_type=media_type,
                filename=original_name,
                file_path=destination,
                file_size=file_size,
                mime_type=mime_type,
            )

            saved_files.append(record)

        except Exception as exc:
            app.logger.exception(
                "Media upload failed for %s",
                uploaded_file.filename
            )

            failed_files.append({
                "file_name": uploaded_file.filename,
                "error": str(exc),
            })

    if not saved_files:
        return api_error(
            "No files could be uploaded.",
            400,
            errors=failed_files
        )

    return api_success({
        "project_id": project_id,
        "uploaded_files": saved_files,
        "uploaded_count": len(saved_files),
        "failed_files": failed_files,
    }, "Media upload completed.")


# ------------------------------------------------------------
# MEDIA LIST API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/media",
    methods=["GET"]
)
def api_list_project_media(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    try:
        media = get_project_media(project_id)

        return api_success({
            "project_id": project_id,
            "media": media,
            "count": len(media),
        }, "Media files loaded.")

    except Exception:
        app.logger.exception("Media list failed")
        return api_error("Could not load media files.", 500)


# ------------------------------------------------------------
# MEDIA DOWNLOAD API
# ------------------------------------------------------------

@app.route(
    "/api/media/<media_id>/download",
    methods=["GET"]
)
def api_download_media(media_id):
    media = get_media_record(media_id)

    if not media:
        return api_error("Media file not found.", 404)

    file_path = safe_media_path(media)

    if not file_path or not file_path.is_file():
        return api_error("Media file is unavailable.", 404)

    download_name = (
        media.get("filename")
        or media.get("file_name")
        or file_path.name
    )

    return send_file(
        file_path,
        as_attachment=True,
        download_name=safe_filename(download_name),
        mimetype=media.get("mime_type") or "application/octet-stream",
    )


# ------------------------------------------------------------
# MEDIA DELETE API
# ------------------------------------------------------------

@app.route(
    "/api/media/<media_id>",
    methods=["DELETE"]
)
@csrf_protected
def api_delete_media(media_id):
    media = get_media_record(media_id)

    if not media:
        return api_error("Media file not found.", 404)

    try:
        delete_media_record(media_id)

        return api_success({
            "media_id": media_id,
        }, "Media file deleted.")

    except Exception:
        app.logger.exception("Media delete failed")
        return api_error("Could not delete media file.", 500)


# ------------------------------------------------------------
# SCENE MEDIA API
# ------------------------------------------------------------

@app.route(
    "/api/scenes/<scene_id>/media",
    methods=["GET"]
)
def api_list_scene_media(scene_id):
    scene, error = require_scene(scene_id)

    if error:
        return error

    project_id = scene.get("project_id")

    media = [
        item for item in get_project_media(project_id)
        if item.get("scene_id") == scene_id
    ]

    return api_success({
        "scene_id": scene_id,
        "media": media,
        "count": len(media),
    }, "Scene media loaded.")


# ------------------------------------------------------------
# AUDIO ZIP EXPORT API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/audio/zip",
    methods=["POST"]
)
@csrf_protected
def api_create_audio_zip(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    try:
        result = create_project_audio_zip(project_id)

        return api_success({
            "project_id": project_id,
            "zip_file": result,
            "download_url": (
                f"/api/projects/{project_id}/audio/zip/download"
            ),
        }, "Scene audio ZIP created.")

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Audio ZIP creation failed")
        return api_error("Could not create audio ZIP.", 500)


@app.route(
    "/api/projects/<project_id>/audio/zip/download",
    methods=["GET"]
)
def api_download_audio_zip(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    zip_path = (
        make_project_folder(project_id)
        / "exports"
        / "scene_audio_export.zip"
    )

    if not zip_path.exists():
        return api_error(
            "Audio ZIP not found. Create the ZIP first.",
            404
        )

    return send_file(
        zip_path,
        as_attachment=True,
        download_name="scene_audio_export.zip",
        mimetype="application/zip",
    )


# ============================================================
# END OF PART 6 OF 15
# ============================================================
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 7 OF 15 — CONTENT CREATION & SEO TOOLS
# ============================================================


def build_content_calendar(topic, language="English",
                           days=7, audience="global"):
    """
    Build a basic content calendar.
    This creates topic ideas and does not automatically publish videos.
    """
    topic = clean_text(topic)

    if not topic:
        raise ValueError("Please enter a topic.")

    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 7

    days = max(1, min(days, 30))

    is_hindi = str(language).lower().startswith("hi")

    formats = [
        "Long Video",
        "Shorts",
        "Shorts",
        "Long Video",
        "Shorts",
        "Shorts",
        "Community Post",
    ]

    hindi_ideas = [
        f"{topic} क्या है? पूरी जानकारी",
        f"{topic} के 3 जरूरी तथ्य",
        f"{topic} कैसे काम करता है?",
        f"{topic} का भविष्य",
        f"{topic} के फायदे और चुनौतियां",
        f"{topic} से जुड़े रोचक सवाल",
        f"{topic} पर हमारी खास राय",
    ]

    english_ideas = [
        f"What Is {topic}? A Complete Guide",
        f"3 Important Facts About {topic}",
        f"How Does {topic} Work?",
        f"The Future of {topic}",
        f"Benefits and Challenges of {topic}",
        f"Interesting Questions About {topic}",
        f"Our Thoughts on {topic}",
    ]

    ideas = hindi_ideas if is_hindi else english_ideas

    calendar = []

    for index in range(days):
        idea_index = index % len(ideas)

        calendar.append({
            "day": index + 1,
            "format": formats[index % len(formats)],
            "title": ideas[idea_index],
            "topic": topic,
            "audience": audience,
            "language": "Hindi" if is_hindi else "English",
            "status": "planned",
            "publish_automatically": False,
        })

    return calendar


def build_audience_plan(topic, audience="USA",
                        language="English"):
    """
    Generate audience planning suggestions.
    """
    topic = clean_text(topic)

    if not topic:
        raise ValueError("Please enter a topic.")

    audience = clean_text(audience) or "Global"

    if audience.lower() == "usa":
        recommended_language = "English"
        content_style = (
            "Use clear English, a strong opening, practical examples, "
            "and concise explanations for a broad US audience."
        )
        timing_note = (
            "Choose a US time zone and test different publishing "
            "times using your own YouTube Analytics."
        )
    elif audience.lower() == "india":
        recommended_language = language
        content_style = (
            "Use locally understandable examples, clear explanations, "
            "and relevant Indian context."
        )
        timing_note = (
            "Use India Standard Time and compare results in "
            "YouTube Analytics."
        )
    else:
        recommended_language = language
        content_style = (
            "Use simple language and examples that viewers "
            "from different countries can understand."
        )
        timing_note = (
            "Compare viewer activity across countries before "
            "choosing a publishing schedule."
        )

    return {
        "topic": topic,
        "audience": audience,
        "recommended_language": recommended_language,
        "content_style": content_style,
        "timing_note": timing_note,
        "shorts_ideas": [
            f"Quick facts about {topic}",
            f"One question about {topic}",
            f"An interesting example of {topic}",
        ],
        "long_video_ideas": [
            f"Complete beginner guide to {topic}",
            f"How {topic} works",
            f"The future of {topic}",
        ],
        "automatic_upload": False,
    }


def build_video_description(topic, channel_name="",
                            language="English"):
    """
    Create a channel-ready video description.
    """
    seo = build_seo_package(
        topic=topic,
        channel_name=channel_name,
        language=language,
    )

    description = seo["description"]

    hashtags = " ".join(seo["hashtags"])

    if hashtags:
        description += "\n\n" + hashtags

    return description


def build_village_story(topic, language="Hindi"):
    """
    Create a village-themed starter story.
    """
    topic = clean_text(topic)

    if not topic:
        raise ValueError("Please enter a story topic.")

    if str(language).lower().startswith("hi"):
        story = [
            f"भारत के एक सुंदर गाँव में {topic} से जुड़ी "
            "एक दिलचस्प कहानी शुरू होती है।",

            "गाँव का वातावरण शांत था। चारों तरफ खेत, पेड़, "
            "कच्चे रास्ते और लोगों की रोजमर्रा की जिंदगी दिखाई देती थी।",

            "गाँव के लोग एक-दूसरे की मदद करते थे। हर दिन उनके "
            "सामने कुछ नया सीखने और समझने का अवसर आता था।",

            f"इसी दौरान {topic} ने गाँव के लोगों का ध्यान अपनी "
            "ओर आकर्षित किया। सभी ने मिलकर इसके बारे में जानकारी "
            "इकट्ठा करना शुरू किया।",

            "कहानी हमें यह सिखाती है कि नई जानकारी, मेहनत और "
            "एक-दूसरे के सहयोग से बेहतर भविष्य बनाया जा सकता है।",

            "इस कहानी से आपको क्या सीख मिली? अपनी राय कमेंट में बताएं।",
        ]
    else:
        story = [
            f"In a beautiful village, a story about {topic} begins.",

            "The village was peaceful, with green fields, trees, "
            "small roads, and people going about their daily lives.",

            "The villagers supported one another and learned "
            "something new through their everyday experiences.",

            f"One day, {topic} attracted everyone's attention. "
            "The villagers decided to learn more about it together.",

            "The story reminds us that learning, cooperation, "
            "and hard work can help build a better future.",

            "What did you learn from this story? Share your thoughts.",
        ]

    return {
        "topic": topic,
        "language": language,
        "story": "\n\n".join(story),
        "paragraphs": story,
    }


# ------------------------------------------------------------
# CONTENT CALENDAR API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/calendar",
    methods=["POST"]
)
@csrf_protected
def api_content_calendar(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        calendar = build_content_calendar(
            topic=data.get("topic") or project.get("topic", ""),
            language=data.get(
                "language",
                project.get("language", "English")
            ),
            days=data.get("days", 7),
            audience=data.get(
                "audience",
                project.get("audience", "global")
            ),
        )

        return api_success({
            "project_id": project_id,
            "calendar": calendar,
            "count": len(calendar),
        }, "Content calendar created.")

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Calendar creation failed")
        return api_error("Could not create content calendar.", 500)


# ------------------------------------------------------------
# AUDIENCE PLANNER API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/audience-plan",
    methods=["POST"]
)
@csrf_protected
def api_audience_plan(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        plan = build_audience_plan(
            topic=data.get("topic") or project.get("topic", ""),
            audience=data.get(
                "audience",
                project.get("audience", "USA")
            ),
            language=data.get(
                "language",
                project.get("language", "English")
            ),
        )

        return api_success({
            "project_id": project_id,
            "audience_plan": plan,
        }, "Audience plan created.")

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Audience plan failed")
        return api_error("Could not create audience plan.", 500)


# ------------------------------------------------------------
# VILLAGE STORY API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/village-story",
    methods=["POST"]
)
@csrf_protected
def api_village_story(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        result = build_village_story(
            topic=data.get("topic") or project.get("topic", ""),
            language=data.get(
                "language",
                project.get("language", "Hindi")
            ),
        )

        return api_success({
            "project_id": project_id,
            "village_story": result,
        }, "Village story created.")

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Village story failed")
        return api_error("Could not create village story.", 500)


# ------------------------------------------------------------
# DIRECT SEO API
# ------------------------------------------------------------

@app.route("/api/seo", methods=["POST"])
@csrf_protected
def api_direct_seo():
    data = get_request_json()

    try:
        result = build_seo_package(
            topic=data.get("topic", ""),
            channel_name=data.get("channel_name", ""),
            language=data.get("language", "English"),
        )

        return api_success({
            "seo": result,
        }, "SEO package created.")

    except ValueError as exc:
        return api_error(str(exc), 400)


# ------------------------------------------------------------
# DIRECT THUMBNAIL PROMPT API
# ------------------------------------------------------------

@app.route("/api/thumbnail-prompt", methods=["POST"])
@csrf_protected
def api_direct_thumbnail_prompt():
    data = get_request_json()

    try:
        prompt = build_thumbnail_prompt(
            topic=data.get("topic", ""),
            style=data.get("style", "cinematic"),
            language=data.get("language", "English"),
        )

        return api_success({
            "thumbnail_prompt": prompt,
        }, "Thumbnail prompt created.")


    except ValueError as exc:
        return api_error(str(exc), 400)


# ------------------------------------------------------------
# DIRECT SHORTS API
# ------------------------------------------------------------

@app.route("/api/shorts", methods=["POST"])
@csrf_protected
def api_direct_shorts():
    data = get_request_json()

    try:
        script = build_shorts_script(
            topic=data.get("topic", ""),
            language=data.get("language", "English"),
        )

        return api_success({
            "shorts_script": script,
        }, "Shorts script created.")

    except ValueError as exc:
        return api_error(str(exc), 400)


# ============================================================
# END OF PART 7 OF 15
# ============================================================
# ============================================================
# VILLAGE AI VIDEO STUDIO PRO
# PART 8 OF 15 — FFMPEG VIDEO ENGINE
# ============================================================

import subprocess


# ------------------------------------------------------------
# FFMPEG CONFIGURATION
# ------------------------------------------------------------

FFMPEG_BINARY = os.environ.get("FFMPEG_BINARY", "ffmpeg")
FFPROBE_BINARY = os.environ.get("FFPROBE_BINARY", "ffprobe")

VIDEO_PRESETS = {
    "16:9": {
        "width": 1920,
        "height": 1080,
    },
    "9:16": {
        "width": 1080,
        "height": 1920,
    },
    "1:1": {
        "width": 1080,
        "height": 1080,
    },
}


def ffmpeg_available():
    """
    Check whether FFmpeg is installed.
    """
    try:
        result = subprocess.run(
            [FFMPEG_BINARY, "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

        return result.returncode == 0

    except (OSError, subprocess.TimeoutExpired):
        return False


def ffprobe_available():
    """
    Check whether FFprobe is installed.
    """
    try:
        result = subprocess.run(
            [FFPROBE_BINARY, "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

        return result.returncode == 0

    except (OSError, subprocess.TimeoutExpired):
        return False


def run_media_command(command, timeout=1800):
    """
    Execute a media command without using a shell.
    """
    if not isinstance(command, list) or not command:
        raise ValueError("Invalid media command.")

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "Video processing timed out. Try a shorter video or fewer clips."
        ) from exc

    except OSError as exc:
        raise RuntimeError(
            "Could not start FFmpeg. Check the server installation."
        ) from exc

    if result.returncode != 0:
        error_text = (result.stderr or "")[-2500:]

        app.logger.error(
            "Media command failed: %s",
            error_text
        )

        raise RuntimeError(
            "FFmpeg processing failed. Check file format and server logs."
        )

    return result


def get_video_dimensions(aspect_ratio):
    """
    Return safe output dimensions.
    """
    return VIDEO_PRESETS.get(
        aspect_ratio,
        VIDEO_PRESETS["16:9"]
    )


def get_media_duration(file_path):
    """
    Read media duration using FFprobe.
    """
    file_path = Path(file_path)

    if not file_path.is_file():
        raise ValueError("Media file does not exist.")

    if not ffprobe_available():
        return 0

    command = [
        FFPROBE_BINARY,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        if result.returncode != 0:
            return 0

        return max(0, float(result.stdout.strip()))

    except (ValueError, OSError, subprocess.TimeoutExpired):
        return 0


def get_project_render_folder(project_id):
    """
    Create and return the project render folder.
    """
    folder = make_project_folder(project_id) / "renders"
    folder.mkdir(parents=True, exist_ok=True)

    return folder


def get_project_render_media(project_id):
    """
    Collect valid uploaded image and video files.
    """
    media_records = get_project_media(project_id)

    selected = []

    for media in media_records:
        media_type = media.get("media_type")

        if media_type not in ("image", "video"):
            continue

        file_path = safe_media_path(media)

        if not file_path or not file_path.is_file():
            continue

        selected.append({
            "id": media.get("id"),
            "media_type": media_type,
            "file_path": file_path,
            "file_name": (
                media.get("filename")
                or media.get("file_name")
                or file_path.name
            ),
        })

    return selected


def create_image_video_segment(
    image_path,
    output_path,
    duration,
    aspect_ratio="16:9"
):
    """
    Turn one still image into a video segment.
    """
    image_path = Path(image_path)
    output_path = Path(output_path)

    if not image_path.is_file():
        raise ValueError("Image file not found.")

    dimensions = get_video_dimensions(aspect_ratio)

    width = dimensions["width"]
    height = dimensions["height"]

    duration = max(2, min(float(duration), 120))

    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        "setsar=1,fps=25,format=yuv420p"
    )

    command = [
        FFMPEG_BINARY,
        "-y",
        "-loop", "1",
        "-framerate", "25",
        "-i", str(image_path),
        "-t", str(duration),
        "-vf", video_filter,
        "-an",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_path),
    ]

    run_media_command(command)

    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise RuntimeError("Image video segment was not created.")

    return output_path


def create_video_clip_segment(
    video_path,
    output_path,
    aspect_ratio="16:9",
    duration=None
):
    """
    Normalize an uploaded video into a compatible segment.
    """
    video_path = Path(video_path)
    output_path = Path(output_path)

    if not video_path.is_file():
        raise ValueError("Video file not found.")

    dimensions = get_video_dimensions(aspect_ratio)

    width = dimensions["width"]
    height = dimensions["height"]

    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        "setsar=1,fps=25,format=yuv420p"
    )

    command = [
        FFMPEG_BINARY,
        "-y",
        "-i", str(video_path),
        "-vf", video_filter,
    ]

    if duration is not None:
        duration = max(2, min(float(duration), 120))
        command.extend(["-t", str(duration)])

    command.extend([
        "-map", "0:v:0",
        "-an",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_path),
    ])

    run_media_command(command)

    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise RuntimeError("Video clip conversion failed.")

    return output_path


def concatenate_video_segments(segment_paths, output_path):
    """
    Join normalized MP4 segments into one video.
    """
    segment_paths = [
        Path(path).resolve()
        for path in segment_paths
        if Path(path).is_file()
    ]

    if not segment_paths:
        raise ValueError("No valid video segments were provided.")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    concat_file = output_path.parent / (
        f"concat_{uuid.uuid4().hex[:10]}.txt"
    )

    try:
        with open(concat_file, "w", encoding="utf-8") as handle:
            for segment in segment_paths:
                escaped = str(segment).replace("'", "'\\''")
                handle.write(f"file '{escaped}'\n")

        command = [
            FFMPEG_BINARY,
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_file),
            "-c", "copy",
            "-movflags", "+faststart",
            str(output_path),
        ]

        run_media_command(command)

    finally:
        concat_file.unlink(missing_ok=True)

    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise RuntimeError("Could not join video segments.")

    return output_path


def add_audio_to_video(
    video_path,
    output_path,
    narration_path=None,
    music_path=None
):
    """
    Add narration and optional background music to the video.
    Narration remains the primary audio track.
    """
    video_path = Path(video_path)
    output_path = Path(output_path)

    if not video_path.is_file():
        raise ValueError("Input video not found.")

    narration = (
        Path(narration_path)
        if narration_path and Path(narration_path).is_file()
        else None
    )

    music = (
        Path(music_path)
        if music_path and Path(music_path).is_file()
        else None
    )

    if not narration and not music:
        shutil.copy2(video_path, output_path)
        return output_path

    command = [
        FFMPEG_BINARY,
        "-y",
        "-i", str(video_path),
    ]

    if narration:
        command.extend(["-i", str(narration)])

    if music:
        command.extend(["-stream_loop", "-1", "-i", str(music)])

    if narration and music:
        narration_index = 1
        music_index = 2

        command.extend([
            "-filter_complex",
            (
                f"[{narration_index}:a]volume=1.0[narr];"
                f"[{music_index}:a]volume=0.12[mus];"
                "[narr][mus]amix=inputs=2:"
                "duration=first:dropout_transition=2[aout]"
            ),
            "-map", "0:v:0",
            "-map", "[aout]",
        ])

    elif narration:
        command.extend([
            "-map", "0:v:0",
            "-map", "1:a:0",
        ])

    else:
        command.extend([
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-filter:a", "volume=0.12",
        ])

    command.extend([
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_path),
    ])

    run_media_command(command)

    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise RuntimeError("Audio mixing failed.")

    return output_path


def render_project_video(
    project_id,
    aspect_ratio="16:9",
    scene_duration=5,
    music_media_id=None,
    include_narration=True
):
    """
    Build an MP4 from uploaded project images/videos.
    Optionally mix narration and a selected uploaded music file.
    """
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if not ffmpeg_available():
        raise RuntimeError("FFmpeg is not installed on the server.")

    if aspect_ratio not in VIDEO_PRESETS:
        aspect_ratio = "16:9"

    try:
        scene_duration = float(scene_duration)
    except (TypeError, ValueError):
        scene_duration = 5

    scene_duration = max(2, min(scene_duration, 120))

    media_items = get_project_render_media(project_id)

    if not media_items:
        raise ValueError(
            "Upload at least one image or video clip before rendering."
        )

    render_folder = get_project_render_folder(project_id)

    work_folder = (
        render_folder / f"work_{uuid.uuid4().hex[:10]}"
    )
    work_folder.mkdir(parents=True, exist_ok=True)

    segment_paths = []

    try:
        for index, item in enumerate(media_items[:30], start=1):
            segment_path = (
                work_folder / f"segment_{index:03d}.mp4"
            )

            if item["media_type"] == "image":
                create_image_video_segment(
                    item["file_path"],
                    segment_path,
                    scene_duration,
                    aspect_ratio,
                )

            elif item["media_type"] == "video":
                create_video_clip_segment(
                    item["file_path"],
                    segment_path,
                    aspect_ratio,
                )

            segment_paths.append(segment_path)

        base_video = work_folder / "base_video.mp4"

        concatenate_video_segments(
            segment_paths,
            base_video
        )

        narration_path = None

        if include_narration:
            candidate = (
                make_project_folder(project_id)
                / "audio"
                / "full_narration.mp3"
            )

            if candidate.is_file():
                narration_path = candidate

        music_path = None

        if music_media_id:
            music_record = get_media_record(music_media_id)

            if not music_record:
                raise ValueError("Selected music file was not found.")

            if music_record.get("media_type") != "audio":
                raise ValueError("Selected background music must be an audio file.")

            music_path = safe_media_path(music_record)

            if not music_path or not music_path.is_file():
                raise ValueError("Selected music file is unavailable.")

        final_path = (
            render_folder / f"final_video_{uuid.uuid4().hex[:8]}.mp4"
        )

        add_audio_to_video(
            base_video,
            final_path,
            narration_path=narration_path,
            music_path=music_path,
        )

        return {
            "project_id": project_id,
            "file_path": str(final_path),
            "file_name": final_path.name,
            "file_size": final_path.stat().st_size,
            "duration_seconds": get_media_duration(final_path),
            "aspect_ratio": aspect_ratio,
            "media_count": len(segment_paths),
            "narration_added": bool(narration_path),
            "music_added": bool(music_path),
        }

    finally:
        try:
            shutil.rmtree(work_folder, ignore_errors=True)
        except OSError:
            app.logger.warning("Temporary render cleanup failed.")


# ------------------------------------------------------------
# VIDEO RENDER API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/video/render",
    methods=["POST"]
)
@csrf_protected
def api_render_project_video(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    data = get_request_json()

    try:
        result = render_project_video(
            project_id=project_id,
            aspect_ratio=data.get(
                "aspect_ratio",
                project.get("aspect_ratio", "16:9")
            ),
            scene_duration=data.get("scene_duration", 5),
            music_media_id=data.get("music_media_id"),
            include_narration=data.get("include_narration", True),
        )

        return api_success(
            result,
            "Final MP4 video created."
        )

    except ValueError as exc:
        return api_error(str(exc), 400)

    except Exception:
        app.logger.exception("Video rendering failed")

        return api_error(
            "Video rendering failed. Check uploaded files and FFmpeg logs.",
            500
        )


# ------------------------------------------------------------
# VIDEO DOWNLOAD API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/video/download",
    methods=["GET"]
)
def api_download_project_video(project_id):
    project, error = require_project(project_id)

    if error:
        return error

    render_folder = get_project_render_folder(project_id)

    videos = sorted(
        render_folder.glob("final_video_*.mp4"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    if not videos:
        return api_error(
            "No final video found. Render a video first.",
            404
        )

    latest_video = videos[0]

    return send_file(
        latest_video,
        as_attachment=True,
        download_name="Village_AI_Studio_Final_Video.mp4",
        mimetype="video/mp4",
    )


# ------------------------------------------------------------
# FFMPEG STATUS API
# ------------------------------------------------------------

@app.route("/api/video-engine/status", methods=["GET"])
def api_video_engine_status():
    return api_success({
        "ffmpeg_available": ffmpeg_available(),
        "ffprobe_available": ffprobe_available(),
        "supported_formats": ["MP4"],
        "aspect_ratios": list(VIDEO_PRESETS.keys()),
        "image_to_video": ffmpeg_available(),
        "uploaded_clip_merge": ffmpeg_available(),
        "audio_mixing": ffmpeg_available(),
        "real_ai_video_generation": False,
        "note": (
            "FFmpeg combines uploaded media. "
            "It does not independently generate AI video clips."
        ),
    }, "Video engine status loaded.")


# ============================================================
# END OF PART 8 OF 15
# ============================================================
# ============================================================
# PART 9/15 — BACKGROUND VIDEO RENDER & TASK TRACKING
# ============================================================

import inspect

# In-memory task storage.
# Note: Render restart होने पर ये task records reset हो जाएंगे.
_RENDER_TASKS = {}
_RENDER_TASKS_LOCK = threading.RLock()
_RENDER_EXECUTION_LOCK = threading.Lock()


def create_render_task(project_id, options=None):
    task_id = make_id()

    task = {
        "task_id": task_id,
        "project_id": project_id,
        "task_type": "video_render",
        "status": "queued",
        "progress": 0,
        "stage": "Waiting for render worker",
        "message": "Video render task has been queued.",
        "created_at": utc_now(),
        "started_at": None,
        "completed_at": None,
        "result": None,
        "error": None,
    }

    with _RENDER_TASKS_LOCK:
        _RENDER_TASKS[task_id] = task

    return task_id


def update_render_task(task_id, **changes):
    with _RENDER_TASKS_LOCK:
        task = _RENDER_TASKS.get(task_id)

        if not task:
            return False

        task.update(changes)
        return True


def get_render_task(task_id):
    with _RENDER_TASKS_LOCK:
        task = _RENDER_TASKS.get(task_id)

        if not task:
            return None

        return dict(task)


def call_render_engine(project_id, options):
    """
    Calls the PART 8 render_project_video function.

    Uses its available parameters so the background worker can
    work with different render_project_video signatures.
    """
    render_function = render_project_video

    try:
        signature = inspect.signature(render_function)
        parameters = signature.parameters
    except (TypeError, ValueError):
        return render_function(project_id)

    kwargs = {}

    option_aliases = {
        "include_narration": "include_narration",
        "include_music": "include_music",
        "aspect_ratio": "aspect_ratio",
        "quality": "quality",
        "resolution": "resolution",
        "fps": "fps",
    }

    for option_name, parameter_name in option_aliases.items():
        if parameter_name in parameters and option_name in options:
            kwargs[parameter_name] = options[option_name]

    if "options" in parameters:
        kwargs["options"] = options

    if "settings" in parameters:
        kwargs["settings"] = options

    if "project_id" in parameters:
        return render_function(project_id=project_id, **kwargs)

    return render_function(project_id, **kwargs)


def run_background_render(task_id, project_id, options):
    """
    Runs the video rendering process in a background thread.
    Only one render job runs at a time in this process.
    """

    try:
        update_render_task(
            task_id,
            status="queued",
            progress=5,
            stage="Waiting",
            message="Waiting for the video render worker."
        )

        with _RENDER_EXECUTION_LOCK:

            update_render_task(
                task_id,
                status="running",
                progress=15,
                stage="Preparing",
                message="Preparing project media and render settings.",
                started_at=utc_now()
            )

            update_render_task(
                task_id,
                progress=25,
                stage="Rendering",
                message="FFmpeg is processing the project media."
            )

            result = call_render_engine(project_id, options)

            if isinstance(result, dict):
                render_result = result
            else:
                render_result = {
                    "output": str(result) if result is not None else None
                }

            # Handle render functions that return an error dictionary.
            if render_result.get("success") is False:
                raise RuntimeError(
                    render_result.get("error")
                    or render_result.get("message")
                    or "Video rendering failed."
                )

            update_render_task(
                task_id,
                progress=95,
                stage="Finishing",
                message="Video rendering finished. Saving task result."
            )

            update_render_task(
                task_id,
                status="completed",
                progress=100,
                stage="Completed",
                message="Video render completed successfully.",
                completed_at=utc_now(),
                result=render_result,
                error=None
            )

    except Exception as exc:
        logging.exception(
            "Background video render failed. Task ID: %s",
            task_id
        )

        update_render_task(
            task_id,
            status="failed",
            progress=0,
            stage="Failed",
            message="Video rendering could not be completed.",
            completed_at=utc_now(),
            error=str(exc),
            result=None
        )


# ------------------------------------------------------------
# START BACKGROUND VIDEO RENDER
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/video/render/start",
    methods=["POST"]
)
@csrf_protected
def api_start_background_video_render(project_id):

    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    data = get_request_json()

    if not isinstance(data, dict):
        data = {}

    options = {
        "include_narration": data.get("include_narration", True),
        "include_music": data.get("include_music", False),
        "aspect_ratio": data.get("aspect_ratio", "16:9"),
        "quality": data.get("quality", "high"),
    }

    # Validate aspect ratio.
    if options["aspect_ratio"] not in VIDEO_PRESETS:
        options["aspect_ratio"] = "16:9"

    # Avoid accepting unexpected quality values.
    allowed_quality = ("low", "medium", "high")

    if options["quality"] not in allowed_quality:
        options["quality"] = "high"

    task_id = create_render_task(project_id, options)

    worker = threading.Thread(
        target=run_background_render,
        args=(task_id, project_id, options),
        daemon=True,
        name="video-render-" + task_id
    )

    try:
        worker.start()

    except Exception as exc:
        logging.exception("Could not start background render worker.")

        update_render_task(
            task_id,
            status="failed",
            stage="Failed",
            message="Could not start the render worker.",
            error=str(exc),
            completed_at=utc_now()
        )

        return jsonify({
            "success": False,
            "error": "Could not start the video render worker.",
            "task_id": task_id
        }), 500

    return jsonify({
        "success": True,
        "message": "Video render task started.",
        "task_id": task_id,
        "status_url": "/api/tasks/" + task_id,
        "task": get_render_task(task_id)
    }), 202


# ------------------------------------------------------------
# CHECK BACKGROUND TASK STATUS
# ------------------------------------------------------------

@app.route("/api/tasks/<task_id>", methods=["GET"])
def api_get_background_task(task_id):

    task = get_render_task(task_id)

    if not task:
        return jsonify({
            "success": False,
            "error": "Task not found. It may have expired or the server restarted."
        }), 404

    return jsonify({
        "success": True,
        "task": task
    }), 200


# ------------------------------------------------------------
# LIST RECENT RENDER TASKS
# ------------------------------------------------------------

@app.route("/api/projects/<project_id>/video/tasks", methods=["GET"])
def api_get_project_render_tasks(project_id):

    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    with _RENDER_TASKS_LOCK:
        tasks = [
            dict(task)
            for task in _RENDER_TASKS.values()
            if task.get("project_id") == project_id
        ]

    tasks.sort(
        key=lambda item: item.get("created_at", ""),
        reverse=True
    )

    return jsonify({
        "success": True,
        "count": len(tasks),
        "tasks": tasks[:20]
    }), 200


# ------------------------------------------------------------
# BACKGROUND RENDER ENGINE STATUS
# ------------------------------------------------------------

@app.route("/api/render-queue/status", methods=["GET"])
def api_render_queue_status():

    with _RENDER_TASKS_LOCK:
        all_tasks = list(_RENDER_TASKS.values())

    queued = sum(
        1 for task in all_tasks
        if task.get("status") == "queued"
    )

    running = sum(
        1 for task in all_tasks
        if task.get("status") == "running"
    )

    completed = sum(
        1 for task in all_tasks
        if task.get("status") == "completed"
    )

    failed = sum(
        1 for task in all_tasks
        if task.get("status") == "failed"
    )

    return jsonify({
        "success": True,
        "render_queue": {
            "worker_type": "in-process background thread",
            "max_parallel_renders": 1,
            "queued": queued,
            "running": running,
            "completed": completed,
            "failed": failed,
            "total": len(all_tasks)
        }
    }), 200


# ============================================================
# END OF PART 9
# ============================================================
# ============================================================
# PART 10/15 — THUMBNAIL STUDIO, IMAGE PROMPTS & SEO
# ============================================================

# ------------------------------------------------------------
# THUMBNAIL PROMPT GENERATOR
# ------------------------------------------------------------

def create_thumbnail_package(project):
    if not isinstance(project, dict):
        project = {}

    title = clean_text(
        project.get("title")
        or project.get("topic")
        or "Untitled Video"
    )

    language = clean_text(
        project.get("language") or "english"
    ).lower()

    channel_name = clean_text(
        project.get("channel_name") or APP_NAME
    )

    topic = clean_text(
        project.get("topic") or title
    )

    if language.startswith("hi"):
        prompt = (
            "Create a professional YouTube thumbnail in 16:9 format. "
            "Topic: " + topic + ". "
            "Use a clear central subject, expressive but natural visual storytelling, "
            "strong contrast, cinematic lighting, clean composition, "
            "and a visually interesting background. "
            "Keep the main subject large and easy to recognize on a mobile screen. "
            "Avoid clutter, logos, watermarks, and misleading claims. "
            "Use Hindi text only if text is explicitly requested."
        )

        text_suggestions = [
            "जानिए पूरी कहानी",
            "आगे क्या होगा?",
            "नई जानकारी",
            "भविष्य की दुनिया"
        ]

    else:
        prompt = (
            "Create a professional YouTube thumbnail in 16:9 format. "
            "Topic: " + topic + ". "
            "Use a clear central subject, expressive but natural visual storytelling, "
            "strong contrast, cinematic lighting, clean composition, "
            "and a visually interesting background. "
            "Keep the main subject large and easy to recognize on a mobile screen. "
            "Avoid clutter, logos, watermarks, and misleading claims. "
            "Use English text only if text is explicitly requested."
        )

        text_suggestions = [
            "THE FUTURE IS HERE",
            "WHAT HAPPENS NEXT?",
            "YOU NEED TO KNOW",
            "THE BIG CHANGE"
        ]

    return {
        "success": True,
        "thumbnail_prompt": prompt,
        "suggested_text": text_suggestions,
        "aspect_ratio": "16:9",
        "channel_name": channel_name,
        "topic": topic,
        "watermark": False
    }


# ------------------------------------------------------------
# IMAGE PROMPT PACKAGE
# ------------------------------------------------------------

def create_image_prompt_package(project, scene=None):

    project = project if isinstance(project, dict) else {}
    scene = scene if isinstance(scene, dict) else {}

    topic = clean_text(
        scene.get("image_prompt")
        or scene.get("visual_description")
        or project.get("topic")
        or project.get("title")
        or "Creative video scene"
    )

    scene_number = scene.get("scene_number", 1)

    prompt = (
        "Create a high-quality cinematic visual for a YouTube video. "
        "Visual subject: " + topic + ". "
        "Use realistic details, balanced lighting, clear composition, "
        "natural colors, professional cinematography, and strong visual storytelling. "
        "Make the subject easy to understand. "
        "Avoid distorted objects, random text, watermarks, logos, "
        "unnecessary borders, and unrelated visual elements."
    )

    return {
        "success": True,
        "scene_number": scene_number,
        "image_prompt": prompt,
        "aspect_ratio": "16:9",
        "vertical_prompt": prompt + " Compose vertically for a 9:16 video.",
        "square_prompt": prompt + " Compose as a square 1:1 image.",
        "no_watermark": True
    }


# ------------------------------------------------------------
# SEO PACKAGE BUILDER
# ------------------------------------------------------------

def create_seo_package(project):

    project = project if isinstance(project, dict) else {}

    title = clean_text(
        project.get("title")
        or project.get("topic")
        or "New YouTube Video"
    )

    topic = clean_text(
        project.get("topic") or title
    )

    language = clean_text(
        project.get("language") or "english"
    ).lower()

    channel_name = clean_text(
        project.get("channel_name") or APP_NAME
    )

    words = re.findall(
        r"[A-Za-z0-9]+|[\u0900-\u097F]+",
        topic
    )

    keywords = []

    for word in words:
        if len(word) >= 2 and word.lower() not in [
            item.lower() for item in keywords
        ]:
            keywords.append(word)

    if language.startswith("hi"):

        description = (
            title + "\n\n"
            "इस वीडियो में हम बात करेंगे: " + topic + "\n\n"
            "वीडियो को अंत तक देखें और अपनी राय कमेंट में बताएं।\n"
            "ऐसी ही नई वीडियो के लिए चैनल को सब्सक्राइब करें।\n\n"
            "Channel: " + channel_name
        )

        tags = [
            "Hindi video",
            "Hindi story",
            "Hindi information",
            "India",
            "YouTube Hindi"
        ]

    else:

        description = (
            title + "\n\n"
            "In this video, we explore " + topic + ".\n\n"
            "Watch the video until the end and share your thoughts "
            "in the comments.\n"
            "Subscribe for more videos and updates.\n\n"
            "Channel: " + channel_name
        )

        tags = [
            "technology",
            "future technology",
            "educational video",
            "YouTube video",
            "latest information"
        ]

    tags.extend(keywords)

    # Remove duplicate tags.
    unique_tags = []
    seen_tags = set()

    for tag in tags:
        tag = clean_text(tag)

        if not tag:
            continue

        key = tag.lower()

        if key not in seen_tags:
            seen_tags.add(key)
            unique_tags.append(tag[:100])

    hashtags = []

    for word in keywords[:8]:
        clean_word = re.sub(r"[^A-Za-z0-9_\u0900-\u097F]", "", word)

        if clean_word:
            hashtags.append("#" + clean_word)

    if not hashtags:
        hashtags = ["#YouTube", "#Video", "#NewVideo"]

    return {
        "success": True,
        "title": title[:100],
        "description": description,
        "tags": unique_tags[:30],
        "hashtags": hashtags[:10],
        "keywords": keywords[:30],
        "category_suggestion": "Education",
        "language": language,
        "channel_name": channel_name,
        "note": "SEO suggestions are generated from the topic. Review them before publishing."
    }


# ------------------------------------------------------------
# SHORTS METADATA PACKAGE
# ------------------------------------------------------------

def create_shorts_package(project):

    project = project if isinstance(project, dict) else {}

    title = clean_text(
        project.get("title")
        or project.get("topic")
        or "YouTube Short"
    )

    topic = clean_text(
        project.get("topic") or title
    )

    language = clean_text(
        project.get("language") or "english"
    ).lower()

    if language.startswith("hi"):
        description = (
            topic + "\n\n"
            "यह एक छोटा वीडियो है। अपनी राय कमेंट में बताएं।\n"
            "#Shorts #Hindi #YouTube"
        )
    else:
        description = (
            topic + "\n\n"
            "Share your thoughts in the comments.\n"
            "#Shorts #YouTube #Video"
        )

    return {
        "success": True,
        "title": title[:100],
        "description": description,
        "format": "9:16",
        "recommended_duration_seconds": 30,
        "hashtag": "#Shorts"
    }


# ------------------------------------------------------------
# PROJECT DATA HELPER
# ------------------------------------------------------------

def get_project_data_for_tools(project_id):

    project = get_project(project_id)

    if not project:
        return None

    if not isinstance(project, dict):
        project = dict(project)

    return project


# ------------------------------------------------------------
# THUMBNAIL PACKAGE API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/thumbnail/package",
    methods=["POST"]
)
@csrf_protected
def api_thumbnail_package(project_id):

    project = get_project_data_for_tools(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    package = create_thumbnail_package(project)

    return jsonify(package), 200


# ------------------------------------------------------------
# IMAGE PROMPT PACKAGE API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/image-prompts/package",
    methods=["POST"]
)
@csrf_protected
def api_image_prompts_package(project_id):

    project = get_project_data_for_tools(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    data = get_request_json()

    if not isinstance(data, dict):
        data = {}

    scene = None
    scene_id = clean_text(data.get("scene_id"))

    if scene_id:
        scene = get_scene(scene_id)

        if not scene:
            return jsonify({
                "success": False,
                "error": "Scene not found."
            }), 404

        if scene.get("project_id") != project_id:
            return jsonify({
                "success": False,
                "error": "Scene does not belong to this project."
            }), 403

    package = create_image_prompt_package(
        project,
        scene
    )

    return jsonify(package), 200


# ------------------------------------------------------------
# SEO PACKAGE API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/seo/package",
    methods=["POST"]
)
@csrf_protected
def api_seo_package(project_id):

    project = get_project_data_for_tools(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    package = create_seo_package(project)

    return jsonify(package), 200


# ------------------------------------------------------------
# SHORTS PACKAGE API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/shorts/package",
    methods=["POST"]
)
@csrf_protected
def api_shorts_package(project_id):

    project = get_project_data_for_tools(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    package = create_shorts_package(project)

    return jsonify(package), 200


# ------------------------------------------------------------
# THUMBNAIL / SEO TOOL STATUS
# ------------------------------------------------------------

@app.route("/api/creative-tools/status", methods=["GET"])
def api_creative_tools_status():

    return jsonify({
        "success": True,
        "tools": {
            "thumbnail_prompt": True,
            "image_prompt": True,
            "seo_package": True,
            "shorts_package": True
        },
        "image_generation_provider": (
            "configured"
            if os.environ.get("IMAGE_PROVIDER_URL")
            else "not_configured"
        ),
        "note": (
            "This module generates prompts and metadata. "
            "It does not claim to create actual AI images without an image provider."
        )
    }), 200


# ============================================================
# END OF PART 10
# ============================================================
# ============================================================
# PART 11/15 — PROJECT BACKUP, RESTORE & DATA SAFETY
# ============================================================

import hashlib
import tempfile


# ------------------------------------------------------------
# BACKUP HELPERS
# ------------------------------------------------------------

def calculate_file_hash(file_path):

    digest = hashlib.sha256()

    with open(file_path, "rb") as source:
        while True:
            chunk = source.read(1024 * 1024)

            if not chunk:
                break

            digest.update(chunk)

    return digest.hexdigest()


def backup_project_folder(project_id):

    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    project_folder = make_project_folder(project_id)

    backup_folder = BACKUP_DIR / project_id
    backup_folder.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    zip_path = backup_folder / (
        safe_filename(project_id) + "_" + timestamp + ".zip"
    )

    project_scenes = get_project_scenes(project_id)
    project_media = get_project_media(project_id)

    manifest = {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "backup_type": "project",
        "project_id": project_id,
        "created_at": utc_now(),
        "project": project,
        "scenes": project_scenes,
        "media_records": project_media,
        "files": []
    }

    project_root = Path(project_folder).resolve()

    with zipfile.ZipFile(
        zip_path,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=6
    ) as archive:

        for current_root, directories, filenames in os.walk(project_root):

            directories[:] = [
                name for name in directories
                if name not in ("__pycache__", ".git")
            ]

            for filename in filenames:

                source_path = Path(current_root) / filename

                try:
                    resolved = source_path.resolve()
                    relative = resolved.relative_to(project_root)

                    if not resolved.is_file():
                        continue

                    archive_name = (
                        "project_files/" + relative.as_posix()
                    )

                    archive.write(
                        str(resolved),
                        archive_name
                    )

                    manifest["files"].append({
                        "archive_path": archive_name,
                        "size": resolved.stat().st_size,
                        "sha256": calculate_file_hash(resolved)
                    })

                except (OSError, ValueError):
                    logging.warning(
                        "Skipping unsafe backup file: %s",
                        source_path
                    )

        archive.writestr(
            "backup_manifest.json",
            json_text(manifest)
        )

    return {
        "backup_file": str(zip_path),
        "backup_name": zip_path.name,
        "size": zip_path.stat().st_size,
        "file_count": len(manifest["files"])
    }


def backup_database_file():

    if not DB_PATH.exists():
        raise FileNotFoundError("Database file not found.")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    destination = BACKUP_DIR / (
        "database_backup_" + timestamp + ".sqlite3"
    )

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    source_connection = sqlite3.connect(str(DB_PATH))
    destination_connection = sqlite3.connect(str(destination))

    try:
        source_connection.backup(destination_connection)
        destination_connection.commit()

    finally:
        destination_connection.close()
        source_connection.close()

    return destination


def list_project_backups(project_id):

    backup_folder = BACKUP_DIR / safe_filename(project_id)

    if not backup_folder.exists():
        return []

    records = []

    for path in backup_folder.glob("*.zip"):

        if not path.is_file():
            continue

        records.append({
            "name": path.name,
            "size": path.stat().st_size,
            "created_at": datetime.fromtimestamp(
                path.stat().st_mtime,
                timezone.utc
            ).isoformat()
        })

    records.sort(
        key=lambda item: item["created_at"],
        reverse=True
    )

    return records[:50]


# ------------------------------------------------------------
# SAFE ZIP VALIDATION
# ------------------------------------------------------------

def validate_backup_zip(zip_file):

    if not zipfile.is_zipfile(zip_file):
        raise ValueError("Invalid backup ZIP file.")

    with zipfile.ZipFile(zip_file, "r") as archive:

        entries = archive.infolist()

        if len(entries) > 10000:
            raise ValueError("Backup contains too many files.")

        total_size = 0

        for item in entries:

            if item.is_dir():
                continue

            name = item.filename.replace("\\", "/")

            if name.startswith("/"):
                raise ValueError("Unsafe absolute path in backup.")

            parts = Path(name).parts

            if ".." in parts:
                raise ValueError("Unsafe path in backup.")

            total_size += item.file_size

            if item.file_size > 500 * 1024 * 1024:
                raise ValueError("A backup file is too large.")

        if total_size > 2 * 1024 * 1024 * 1024:
            raise ValueError("Backup archive is too large.")

        if "backup_manifest.json" not in archive.namelist():
            raise ValueError("Backup manifest is missing.")

        try:
            manifest = json.loads(
                archive.read("backup_manifest.json").decode("utf-8")
            )
        except Exception:
            raise ValueError("Backup manifest is invalid.")

        if not isinstance(manifest, dict):
            raise ValueError("Invalid backup manifest format.")

        if manifest.get("backup_type") != "project":
            raise ValueError("Unsupported backup type.")

        if not isinstance(manifest.get("project"), dict):
            raise ValueError("Project data is missing.")

        return manifest


# ------------------------------------------------------------
# RESTORE PROJECT BACKUP
# ------------------------------------------------------------

def restore_project_backup(zip_file, new_project_id=None):

    manifest = validate_backup_zip(zip_file)

    old_project = manifest.get("project", {})
    old_project_id = clean_text(
        manifest.get("project_id")
        or old_project.get("id")
    )

    if not old_project_id:
        raise ValueError("Backup project ID is missing.")

    project_id = new_project_id or old_project_id

    if get_project(project_id):
        raise ValueError(
            "A project with this ID already exists. "
            "Choose another project ID or delete the existing project first."
        )

    staging_folder = TEMP_DIR / (
        "restore_" + make_id()
    )

    staging_folder.mkdir(parents=True, exist_ok=False)

    target_folder = make_project_folder(project_id)

    try:

        with zipfile.ZipFile(zip_file, "r") as archive:

            for item in archive.infolist():

                if item.is_dir():
                    continue

                archive_name = item.filename.replace("\\", "/")

                if not archive_name.startswith("project_files/"):
                    continue

                relative_name = archive_name[len("project_files/"):]

                if not relative_name:
                    continue

                relative_path = Path(relative_name)

                if relative_path.is_absolute() or ".." in relative_path.parts:
                    raise ValueError("Unsafe project file path.")

                destination = staging_folder / relative_path
                destination.parent.mkdir(
                    parents=True,
                    exist_ok=True
                )

                with archive.open(item, "r") as source:
                    with open(destination, "wb") as output:
                        shutil.copyfileobj(source, output)

        # Create the project record with a new ID.
        restored_project = dict(old_project)
        restored_project.pop("id", None)

        restored_project["title"] = clean_text(
            restored_project.get("title") or "Restored Project"
        )

        restored_project["topic"] = clean_text(
            restored_project.get("topic") or restored_project["title"]
        )

        restored_project["status"] = "restored"

        created = create_project(restored_project)

        if not created:
            raise RuntimeError("Could not create restored project.")

        # Copy project files into its new folder.
        if staging_folder.exists():

            for source in staging_folder.rglob("*"):

                if not source.is_file():
                    continue

                relative = source.relative_to(staging_folder)
                destination = target_folder / relative

                destination.parent.mkdir(
                    parents=True,
                    exist_ok=True
                )

                shutil.copy2(source, destination)

        # Restore scenes.
        old_scenes = manifest.get("scenes", [])

        if isinstance(old_scenes, list):

            for old_scene in old_scenes:

                if not isinstance(old_scene, dict):
                    continue

                scene_data = dict(old_scene)

                scene_data.pop("id", None)
                scene_data["project_id"] = project_id

                create_scene(scene_data)

        return {
            "success": True,
            "project_id": project_id,
            "message": "Project backup restored."
        }

    except Exception:

        logging.exception(
            "Project restore failed: %s",
            project_id
        )

        # Remove incomplete project record and files where possible.
        try:
            delete_project(project_id)
        except Exception:
            logging.exception("Could not clean incomplete restored project.")

        raise

    finally:

        if staging_folder.exists():
            shutil.rmtree(staging_folder, ignore_errors=True)


# ------------------------------------------------------------
# CREATE PROJECT BACKUP API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/backup",
    methods=["POST"]
)
@csrf_protected
def api_create_project_backup(project_id):

    if not get_project(project_id):
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    try:

        result = backup_project_folder(project_id)

        return jsonify({
            "success": True,
            "message": "Project backup created.",
            "backup": {
                "name": result["backup_name"],
                "size": result["size"],
                "file_count": result["file_count"],
                "download_url": (
                    "/api/projects/" + project_id
                    + "/backup/download/"
                    + result["backup_name"]
                )
            }
        }), 201

    except Exception as exc:

        logging.exception("Project backup failed.")

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 500


# ------------------------------------------------------------
# LIST PROJECT BACKUPS API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/backups",
    methods=["GET"]
)
def api_list_project_backups(project_id):

    if not get_project(project_id):
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    return jsonify({
        "success": True,
        "backups": list_project_backups(project_id)
    }), 200


# ------------------------------------------------------------
# DOWNLOAD PROJECT BACKUP API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/backup/download/<backup_name>",
    methods=["GET"]
)
def api_download_project_backup(project_id, backup_name):

    if not get_project(project_id):
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    safe_name = safe_filename(backup_name)

    if safe_name != backup_name or not safe_name.endswith(".zip"):
        return jsonify({
            "success": False,
            "error": "Invalid backup filename."
        }), 400

    backup_folder = (BACKUP_DIR / safe_filename(project_id)).resolve()
    backup_path = (backup_folder / safe_name).resolve()

    try:
        backup_path.relative_to(backup_folder)
    except ValueError:
        return jsonify({
            "success": False,
            "error": "Invalid backup path."
        }), 400

    if not backup_path.exists() or not backup_path.is_file():
        return jsonify({
            "success": False,
            "error": "Backup file not found."
        }), 404

    return send_file(
        str(backup_path),
        as_attachment=True,
        download_name=safe_name,
        mimetype="application/zip"
    )


# ------------------------------------------------------------
# RESTORE PROJECT BACKUP API
# ------------------------------------------------------------

@app.route(
    "/api/backups/restore",
    methods=["POST"]
)
@csrf_protected
def api_restore_project_backup():

    uploaded = request.files.get("file")

    if not uploaded or not uploaded.filename:
        return jsonify({
            "success": False,
            "error": "Please upload a backup ZIP file."
        }), 400

    filename = safe_filename(uploaded.filename)

    if not filename.lower().endswith(".zip"):
        return jsonify({
            "success": False,
            "error": "Only ZIP backup files are supported."
        }), 400

    temporary_path = TEMP_DIR / (
        "uploaded_backup_" + make_id() + ".zip"
    )

    try:

        uploaded.save(str(temporary_path))

        result = restore_project_backup(temporary_path)

        return jsonify(result), 201

    except ValueError as exc:

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 400

    except Exception as exc:

        logging.exception("Backup restore API failed.")

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 500

    finally:

        if temporary_path.exists():
            temporary_path.unlink(missing_ok=True)


# ------------------------------------------------------------
# DATABASE BACKUP API
# ------------------------------------------------------------

@app.route(
    "/api/system/database-backup",
    methods=["POST"]
)
@csrf_protected
def api_create_database_backup():

    try:

        backup_path = backup_database_file()

        return jsonify({
            "success": True,
            "message": "Database backup created.",
            "filename": backup_path.name,
            "size": backup_path.stat().st_size
        }), 201

    except Exception as exc:

        logging.exception("Database backup failed.")

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 500


# ------------------------------------------------------------
# BACKUP SYSTEM STATUS
# ------------------------------------------------------------

@app.route(
    "/api/backup/status",
    methods=["GET"]
)
def api_backup_system_status():

    try:

        BACKUP_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        writable = os.access(
            str(BACKUP_DIR),
            os.W_OK
        )

        backup_count = sum(
            1 for path in BACKUP_DIR.rglob("*.zip")
            if path.is_file()
        )

        database_exists = DB_PATH.exists()

        return jsonify({
            "success": True,
            "backup_system": {
                "available": writable,
                "backup_folder": str(BACKUP_DIR),
                "database_exists": database_exists,
                "project_backup_count": backup_count,
                "restore_supported": True
            },
            "important_note": (
                "Render free instance storage may be temporary. "
                "Download backups to your phone or another safe location."
            )
        }), 200

    except Exception as exc:

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 500


# ============================================================
# END OF PART 11
# ============================================================
# ============================================================
# PART 12/15 — DATABASE COMPATIBILITY & BUG FIXES
# ============================================================

# ------------------------------------------------------------
# SAFE DATABASE MIGRATION
# ------------------------------------------------------------

def run_compatibility_migrations():

    migrations = {
        "projects": {
            "channel_name": "TEXT DEFAULT ''",
            "language": "TEXT DEFAULT 'english'",
            "voice_language": "TEXT DEFAULT 'hindi'",
            "voice_gender": "TEXT DEFAULT 'female'",
            "voice_name": "TEXT DEFAULT ''",
            "duration_minutes": "INTEGER DEFAULT 1",
            "aspect_ratio": "TEXT DEFAULT '16:9'",
            "status": "TEXT DEFAULT 'draft'",
            "script": "TEXT DEFAULT ''",
            "description": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''"
        },

        "scenes": {
            "scene_number": "INTEGER DEFAULT 1",
            "title": "TEXT DEFAULT ''",
            "script": "TEXT DEFAULT ''",
            "visual_description": "TEXT DEFAULT ''",
            "image_prompt": "TEXT DEFAULT ''",
            "video_prompt": "TEXT DEFAULT ''",
            "duration": "REAL DEFAULT 5",
            "audio_path": "TEXT DEFAULT ''",
            "audio_file": "TEXT DEFAULT ''",
            "audio_status": "TEXT DEFAULT 'pending'",
            "status": "TEXT DEFAULT 'pending'",
            "updated_at": "TEXT DEFAULT ''"
        },

        "media_files": {
            "project_id": "TEXT DEFAULT ''",
            "scene_id": "TEXT DEFAULT ''",
            "filename": "TEXT DEFAULT ''",
            "file_name": "TEXT DEFAULT ''",
            "mime_type": "TEXT DEFAULT ''",
            "media_type": "TEXT DEFAULT ''",
            "file_path": "TEXT DEFAULT ''",
            "file_size": "INTEGER DEFAULT 0",
            "created_at": "TEXT DEFAULT ''"
        }
    }

    with database_connection() as connection:

        for table_name, columns in migrations.items():

            existing_tables = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()

            table_names = {
                row["name"] if isinstance(row, sqlite3.Row) else row[0]
                for row in existing_tables
            }

            if table_name not in table_names:
                logging.warning(
                    "Migration skipped; table missing: %s",
                    table_name
                )
                continue

            existing_columns = get_table_columns(
                connection,
                table_name
            )

            for column_name, column_definition in columns.items():

                if column_name in existing_columns:
                    continue

                try:

                    connection.execute(
                        "ALTER TABLE "
                        + table_name
                        + " ADD COLUMN "
                        + column_name
                        + " "
                        + column_definition
                    )

                    logging.info(
                        "Added database column %s.%s",
                        table_name,
                        column_name
                    )

                except sqlite3.Error:

                    logging.exception(
                        "Could not add column %s.%s",
                        table_name,
                        column_name
                    )

        connection.commit()


# ------------------------------------------------------------
# DATABASE ROW NORMALIZATION
# ------------------------------------------------------------

def normalize_project_record(project):

    if not project:
        return None

    if not isinstance(project, dict):
        project = dict(project)

    project.setdefault("channel_name", "")
    project.setdefault("language", "english")
    project.setdefault("voice_language", "hindi")
    project.setdefault("voice_gender", "female")
    project.setdefault("voice_name", "")
    project.setdefault("duration_minutes", 1)
    project.setdefault("aspect_ratio", "16:9")
    project.setdefault("status", "draft")
    project.setdefault("script", "")

    return project


def normalize_scene_record(scene):

    if not scene:
        return None

    if not isinstance(scene, dict):
        scene = dict(scene)

    scene.setdefault("audio_path", "")
    scene.setdefault("audio_file", "")
    scene.setdefault("audio_status", "pending")
    scene.setdefault("image_prompt", "")
    scene.setdefault("video_prompt", "")
    scene.setdefault("visual_description", "")

    return scene


# ------------------------------------------------------------
# SAFE PROJECT FIELD UPDATE
# ------------------------------------------------------------

PROJECT_COMPATIBLE_FIELDS = {
    "title",
    "topic",
    "channel_name",
    "language",
    "voice_language",
    "voice_gender",
    "voice_name",
    "duration_minutes",
    "aspect_ratio",
    "status",
    "script",
    "description",
    "updated_at"
}


def update_project_compatible(project_id, values):

    if not isinstance(values, dict):
        raise ValueError("Project update must be an object.")

    project = get_project(project_id)

    if not project:
        return None

    clean_values = {}

    for key, value in values.items():

        if key not in PROJECT_COMPATIBLE_FIELDS:
            continue

        if isinstance(value, str):
            value = clean_text(value)

        clean_values[key] = value

    clean_values["updated_at"] = utc_now()

    if not clean_values:
        return project

    with database_connection() as connection:

        columns = get_table_columns(
            connection,
            "projects"
        )

        assignments = []
        parameters = []

        for key, value in clean_values.items():

            if key not in columns:
                continue

            assignments.append(key + " = ?")
            parameters.append(value)

        if not assignments:
            return project

        parameters.append(project_id)

        connection.execute(
            "UPDATE projects SET "
            + ", ".join(assignments)
            + " WHERE id = ?",
            parameters
        )

        connection.commit()

    return normalize_project_record(
        get_project(project_id)
    )


# ------------------------------------------------------------
# SAFE SCENE FIELD UPDATE
# ------------------------------------------------------------

SCENE_COMPATIBLE_FIELDS = {
    "scene_number",
    "title",
    "script",
    "visual_description",
    "image_prompt",
    "video_prompt",
    "duration",
    "audio_path",
    "audio_file",
    "audio_status",
    "status",
    "updated_at"
}


def update_scene_compatible(scene_id, values):

    if not isinstance(values, dict):
        raise ValueError("Scene update must be an object.")

    scene = get_scene(scene_id)

    if not scene:
        return None

    clean_values = {}

    for key, value in values.items():

        if key not in SCENE_COMPATIBLE_FIELDS:
            continue

        if isinstance(value, str):
            value = clean_text(value)

        clean_values[key] = value

    clean_values["updated_at"] = utc_now()

    if not clean_values:
        return scene

    with database_connection() as connection:

        columns = get_table_columns(
            connection,
            "scenes"
        )

        assignments = []
        parameters = []

        for key, value in clean_values.items():

            if key not in columns:
                continue

            assignments.append(key + " = ?")
            parameters.append(value)

        if not assignments:
            return scene

        parameters.append(scene_id)

        connection.execute(
            "UPDATE scenes SET "
            + ", ".join(assignments)
            + " WHERE id = ?",
            parameters
        )

        connection.commit()

    return normalize_scene_record(
        get_scene(scene_id)
    )


# ------------------------------------------------------------
# MEDIA RECORD COMPATIBILITY
# ------------------------------------------------------------

def normalize_media_record(media):

    if not media:
        return None

    if not isinstance(media, dict):
        media = dict(media)

    filename = (
        media.get("filename")
        or media.get("file_name")
        or ""
    )

    media["filename"] = filename
    media["file_name"] = filename

    media.setdefault("scene_id", "")
    media.setdefault("mime_type", "")
    media.setdefault("media_type", "")
    media.setdefault("file_size", 0)

    return media


def update_media_record_compatible(media_id, values):

    if not isinstance(values, dict):
        raise ValueError("Media update must be an object.")

    allowed = {
        "scene_id",
        "filename",
        "file_name",
        "mime_type",
        "media_type",
        "file_path",
        "file_size"
    }

    with database_connection() as connection:

        columns = get_table_columns(
            connection,
            "media_files"
        )

        assignments = []
        parameters = []

        for key, value in values.items():

            if key not in allowed or key not in columns:
                continue

            assignments.append(key + " = ?")
            parameters.append(value)

        if not assignments:
            return False

        parameters.append(media_id)

        cursor = connection.execute(
            "UPDATE media_files SET "
            + ", ".join(assignments)
            + " WHERE id = ?",
            parameters
        )

        connection.commit()

        return cursor.rowcount > 0


# ------------------------------------------------------------
# REPAIR SCENE AUDIO PATHS
# ------------------------------------------------------------

def repair_scene_audio_paths():

    repaired = 0

    with database_connection() as connection:

        columns = get_table_columns(
            connection,
            "scenes"
        )

        if "audio_path" not in columns:
            return 0

        rows = connection.execute(
            """
            SELECT id, audio_path, audio_file
            FROM scenes
            """
        ).fetchall()

        for row in rows:

            scene = dict(row)

            audio_path = scene.get("audio_path") or ""
            audio_file = scene.get("audio_file") or ""

            if audio_path and not audio_file:
                audio_file = Path(audio_path).name

            elif audio_file and not audio_path:
                audio_path = audio_file

            if audio_path != (scene.get("audio_path") or "") or \
               audio_file != (scene.get("audio_file") or ""):

                connection.execute(
                    """
                    UPDATE scenes
                    SET audio_path = ?, audio_file = ?
                    WHERE id = ?
                    """,
                    (audio_path, audio_file, scene["id"])
                )

                repaired += 1

        connection.commit()

    return repaired


# ------------------------------------------------------------
# DATABASE INTEGRITY CHECK
# ------------------------------------------------------------

def check_database_integrity():

    report = {
        "database_exists": DB_PATH.exists(),
        "database_readable": False,
        "integrity": "unknown",
        "tables": [],
        "errors": []
    }

    if not DB_PATH.exists():
        report["errors"].append("Database file does not exist.")
        return report

    try:

        with database_connection() as connection:

            result = connection.execute(
                "PRAGMA integrity_check"
            ).fetchone()

            integrity_value = (
                result[0]
                if result
                else "unknown"
            )

            report["integrity"] = integrity_value
            report["database_readable"] = True

            rows = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                ORDER BY name
                """
            ).fetchall()

            report["tables"] = [
                row["name"] if isinstance(row, sqlite3.Row) else row[0]
                for row in rows
            ]

    except Exception as exc:

        report["errors"].append(str(exc))

    return report


# ------------------------------------------------------------
# STARTUP COMPATIBILITY CHECK
# ------------------------------------------------------------

try:

    run_compatibility_migrations()

    repaired_audio_count = repair_scene_audio_paths()

    logging.info(
        "Compatibility migrations completed. Audio paths repaired: %s",
        repaired_audio_count
    )

except Exception:

    logging.exception(
        "Compatibility migration encountered an error."
    )


# ------------------------------------------------------------
# DATABASE DIAGNOSTICS API
# ------------------------------------------------------------

@app.route(
    "/api/system/database-check",
    methods=["GET"]
)
def api_database_check():

    report = check_database_integrity()

    return jsonify({
        "success": report["database_readable"],
        "database": report
    }), 200 if report["database_readable"] else 500


# ------------------------------------------------------------
# PROJECT COMPATIBILITY API
# ------------------------------------------------------------

@app.route(
    "/api/projects/<project_id>/compatibility",
    methods=["GET"]
)
def api_project_compatibility(project_id):

    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    project = normalize_project_record(project)

    scenes = [
        normalize_scene_record(scene)
        for scene in get_project_scenes(project_id)
    ]

    return jsonify({
        "success": True,
        "project": project,
        "scene_count": len(scenes),
        "scenes": scenes
    }), 200


# ============================================================
# END OF PART 12
# ============================================================
# ============================================================
# PART 13/15 — SYSTEM DIAGNOSTICS & ERROR HANDLING
# ============================================================

import platform
import traceback


# ------------------------------------------------------------
# SYSTEM CHECK HELPERS
# ------------------------------------------------------------

def check_folder_status(folder_path):

    try:
        folder = Path(folder_path)

        folder.mkdir(
            parents=True,
            exist_ok=True
        )

        test_file = folder / (
            ".write_test_" + secrets.token_hex(4)
        )

        test_file.write_text(
            "test",
            encoding="utf-8"
        )

        test_file.unlink(missing_ok=True)

        return {
            "available": True,
            "writable": True,
            "path": str(folder)
        }

    except Exception as exc:

        return {
            "available": False,
            "writable": False,
            "path": str(folder_path),
            "error": str(exc)
        }


def check_python_status():

    return {
        "available": True,
        "version": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.system()
    }


def check_ffmpeg_status():

    available = ffmpeg_available()

    version = None
    error = None

    if available:

        try:

            result = subprocess.run(
                [FFMPEG_BINARY, "-version"],
                capture_output=True,
                text=True,
                timeout=10
            )

            if result.returncode == 0:
                version = (
                    result.stdout.splitlines()[0]
                    if result.stdout
                    else "Available"
                )
            else:
                error = result.stderr[:500]

        except Exception as exc:
            error = str(exc)

    return {
        "available": bool(available),
        "binary": FFMPEG_BINARY,
        "version": version,
        "error": error
    }


def check_ffprobe_status():

    available = ffprobe_available()

    return {
        "available": bool(available),
        "binary": FFPROBE_BINARY
    }


def check_audio_engine_status():

    try:

        import edge_tts

        return {
            "available": True,
            "provider": "edge-tts",
            "voice_options": {
                "hindi_male": VOICE_OPTIONS["hindi"]["male"],
                "hindi_female": VOICE_OPTIONS["hindi"]["female"],
                "english_male": VOICE_OPTIONS["english"]["male"],
                "english_female": VOICE_OPTIONS["english"]["female"]
            }
        }

    except Exception as exc:

        return {
            "available": False,
            "provider": "edge-tts",
            "error": str(exc)
        }


def check_database_status():

    report = check_database_integrity()

    return {
        "available": report["database_readable"],
        "integrity": report["integrity"],
        "tables": report["tables"],
        "errors": report["errors"]
    }


# ------------------------------------------------------------
# COMPLETE SYSTEM DIAGNOSTICS
# ------------------------------------------------------------

def build_system_diagnostics():

    folders = {
        "data": check_folder_status(DATA_DIR),
        "audio": check_folder_status(AUDIO_DIR),
        "video": check_folder_status(VIDEO_DIR),
        "images": check_folder_status(IMAGE_DIR),
        "output": check_folder_status(OUTPUT_DIR),
        "backups": check_folder_status(BACKUP_DIR),
        "temporary": check_folder_status(TEMP_DIR),
        "uploads": check_folder_status(UPLOAD_DIR)
    }

    database = check_database_status()
    ffmpeg = check_ffmpeg_status()
    ffprobe = check_ffprobe_status()
    audio = check_audio_engine_status()

    checks = {
        "database": database["available"],
        "ffmpeg": ffmpeg["available"],
        "ffprobe": ffprobe["available"],
        "audio_engine": audio["available"],
        "folders": all(
            item["writable"]
            for item in folders.values()
        )
    }

    healthy_count = sum(
        1 for value in checks.values()
        if value
    )

    total_count = len(checks)

    if healthy_count == total_count:
        system_status = "healthy"
    elif healthy_count >= 3:
        system_status = "partial"
    else:
        system_status = "needs_attention"

    return {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "server_status": "online",
        "system_status": system_status,
        "checks": checks,
        "summary": {
            "passed": healthy_count,
            "total": total_count
        },
        "python": check_python_status(),
        "database": database,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "audio_engine": audio,
        "folders": folders,
        "providers": {
            "text_provider": (
                "configured"
                if os.environ.get("TEXT_PROVIDER_URL")
                else "template"
            ),
            "image_provider": (
                "configured"
                if os.environ.get("IMAGE_PROVIDER_URL")
                else "not_configured"
            ),
            "video_provider": (
                "configured"
                if os.environ.get("VIDEO_PROVIDER_URL")
                else "not_configured"
            ),
            "music_provider": (
                "configured"
                if os.environ.get("MUSIC_PROVIDER_URL")
                else "not_configured"
            )
        },
        "generated_at": utc_now()
    }


# ------------------------------------------------------------
# HEALTH CHECK API
# ------------------------------------------------------------

@app.route("/health", methods=["GET"])
def health_check():

    try:

        diagnostics = build_system_diagnostics()

        return jsonify({
            "success": True,
            "status": "online",
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "system_status": diagnostics["system_status"]
        }), 200

    except Exception:

        logging.exception("Health check failed.")

        return jsonify({
            "success": False,
            "status": "degraded",
            "app_name": APP_NAME
        }), 200


# ------------------------------------------------------------
# FULL DIAGNOSTICS API
# ------------------------------------------------------------

@app.route(
    "/api/system/diagnostics",
    methods=["GET"]
)
def api_system_diagnostics():

    try:

        report = build_system_diagnostics()

        return jsonify({
            "success": True,
            "diagnostics": report
        }), 200

    except Exception as exc:

        logging.exception("System diagnostics failed.")

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 500


# ------------------------------------------------------------
# APPLICATION STATUS API
# ------------------------------------------------------------

@app.route(
    "/api/status",
    methods=["GET"]
)
def api_application_status():

    try:

        diagnostics = build_system_diagnostics()

        return jsonify({
            "success": True,
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "server": "online",
            "ffmpeg": diagnostics["ffmpeg"]["available"],
            "ffprobe": diagnostics["ffprobe"]["available"],
            "database": diagnostics["database"]["available"],
            "audio_engine": diagnostics["audio_engine"]["available"],
            "system_status": diagnostics["system_status"]
        }), 200

    except Exception as exc:

        logging.exception("Application status check failed.")

        return jsonify({
            "success": False,
            "error": str(exc)
        }), 500


# ------------------------------------------------------------
# ERROR RESPONSE HELPER
# ------------------------------------------------------------

def make_error_response(message, status_code=500, error_code="APP_ERROR"):

    return jsonify({
        "success": False,
        "error": str(message),
        "error_code": error_code,
        "timestamp": utc_now()
    }), status_code


# ------------------------------------------------------------
# HTTP ERROR HANDLERS
# ------------------------------------------------------------

@app.errorhandler(400)
def handle_bad_request(error):

    return make_error_response(
        "Bad request. Please check the submitted data.",
        400,
        "BAD_REQUEST"
    )


@app.errorhandler(401)
def handle_unauthorized(error):

    return make_error_response(
        "Authentication is required.",
        401,
        "UNAUTHORIZED"
    )


@app.errorhandler(403)
def handle_forbidden(error):

    return make_error_response(
        "This action is not allowed.",
        403,
        "FORBIDDEN"
    )


@app.errorhandler(404)
def handle_not_found(error):

    return make_error_response(
        "Requested page or API endpoint was not found.",
        404,
        "NOT_FOUND"
    )


@app.errorhandler(413)
def handle_upload_too_large(error):

    return make_error_response(
        "Uploaded file is too large. Please use a smaller file.",
        413,
        "UPLOAD_TOO_LARGE"
    )


@app.errorhandler(429)
def handle_rate_limit(error):

    return make_error_response(
        "Too many requests. Please wait and try again.",
        429,
        "RATE_LIMIT"
    )


@app.errorhandler(500)
def handle_internal_server_error(error):

    logging.exception(
        "Internal server error: %s",
        error
    )

    return make_error_response(
        "An internal server error occurred. Check server logs.",
        500,
        "INTERNAL_SERVER_ERROR"
    )


# ------------------------------------------------------------
# SECURITY RESPONSE HEADERS
# ------------------------------------------------------------

@app.after_request
def add_security_response_headers(response):

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )

    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"

    return response


# ------------------------------------------------------------
# STARTUP ENVIRONMENT CHECK
# ------------------------------------------------------------

def log_startup_environment():

    logging.info("======================================")
    logging.info("%s starting", APP_NAME)
    logging.info("Version: %s", APP_VERSION)
    logging.info("Python: %s", platform.python_version())
    logging.info("FFmpeg available: %s", ffmpeg_available())
    logging.info("FFprobe available: %s", ffprobe_available())
    logging.info("Database: %s", DB_PATH)
    logging.info("======================================")


try:
    log_startup_environment()
except Exception:
    logging.exception("Startup environment logging failed.")


# ============================================================
# END OF PART 13
# ============================================================
# ============================================================
# PART 14/15 — COMPLETE DASHBOARD & MOBILE INTERFACE
# ============================================================

from flask import render_template_string


DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#101827">

<title>Village AI Video Studio PRO</title>

<style>
:root {
    --bg: #0b1120;
    --panel: #151f32;
    --panel2: #1b2940;
    --text: #f4f7fb;
    --muted: #aab8ca;
    --blue: #4b8dff;
    --green: #22c58b;
    --red: #ef6464;
    --border: #2b3a52;
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: Arial, sans-serif;
    line-height: 1.5;
}

header {
    padding: 20px 15px;
    background: linear-gradient(135deg,#152a50,#142033);
    border-bottom: 1px solid var(--border);
}

header h1 {
    margin: 0;
    font-size: 23px;
}

header p {
    margin: 5px 0 0;
    color: var(--muted);
    font-size: 13px;
}

.container {
    width: 100%;
    max-width: 1050px;
    margin: auto;
    padding: 15px;
}

.panel {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 13px;
    padding: 15px;
    margin-bottom: 15px;
}

.panel h2 {
    margin: 0 0 13px;
    font-size: 18px;
}

.panel h3 {
    font-size: 15px;
    margin-top: 18px;
}

label {
    display: block;
    margin: 12px 0 5px;
    color: var(--muted);
    font-size: 13px;
}

input, textarea, select {
    width: 100%;
    padding: 12px;
    border: 1px solid var(--border);
    background: #0d1728;
    color: white;
    border-radius: 8px;
    font-size: 15px;
}

textarea {
    min-height: 100px;
    resize: vertical;
}

button {
    border: 0;
    border-radius: 8px;
    background: var(--blue);
    color: white;
    padding: 12px 15px;
    font-size: 14px;
    font-weight: bold;
    cursor: pointer;
    margin-top: 10px;
}

button.secondary {
    background: #33445f;
}

button.success {
    background: #13875e;
}

button.danger {
    background: #9b3535;
}

button:disabled {
    opacity: .55;
    cursor: not-allowed;
}

.grid {
    display: grid;
    grid-template-columns: repeat(2,minmax(0,1fr));
    gap: 10px;
}

.grid > div {
    min-width: 0;
}

.status {
    padding: 12px;
    background: #0d1728;
    border: 1px solid var(--border);
    border-radius: 8px;
    margin-top: 10px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 13px;
}

.good {
    color: var(--green);
}

.bad {
    color: var(--red);
}

.muted {
    color: var(--muted);
}

.progress {
    height: 10px;
    background: #29364b;
    border-radius: 20px;
    overflow: hidden;
    margin-top: 10px;
}

.progress > div {
    height: 100%;
    width: 0;
    background: var(--green);
    transition: width .3s;
}

.project-item {
    padding: 12px;
    background: var(--panel2);
    border: 1px solid var(--border);
    border-radius: 9px;
    margin: 8px 0;
    overflow-wrap: anywhere;
}

.project-item button {
    margin-right: 5px;
}

.actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
}

.actions button {
    flex: 1;
}

hr {
    border: 0;
    border-top: 1px solid var(--border);
    margin: 18px 0;
}

footer {
    text-align: center;
    color: var(--muted);
    font-size: 12px;
    padding: 25px 10px;
}

@media (max-width: 520px) {
    .grid {
        grid-template-columns: 1fr;
    }

    header h1 {
        font-size: 20px;
    }

    .container {
        padding: 10px;
    }

    .panel {
        padding: 12px;
    }

    button {
        width: 100%;
    }
}
</style>
</head>

<body>

<header>
    <h1>Village AI Video Studio PRO</h1>
    <p>Script • Scenes • Voice • SEO • Video • Export</p>
</header>

<div class="container">

<section class="panel">
    <h2>System Status</h2>

    <div id="systemStatus" class="status">
        Checking server...
    </div>

    <button onclick="refreshStatus()">Refresh System Status</button>
</section>


<section class="panel">
    <h2>Project Generator</h2>

    <label>Channel Name</label>
    <input id="channelName" placeholder="Your YouTube Channel">

    <label>Video Topic</label>
    <textarea id="topic" placeholder="Enter your video topic"></textarea>

    <div class="grid">

        <div>
            <label>Video Duration</label>
            <select id="duration">
                <option value="1">1 Minute</option>
                <option value="3">3 Minutes</option>
                <option value="5">5 Minutes</option>
                <option value="10">10 Minutes</option>
            </select>
        </div>

        <div>
            <label>Language</label>
            <select id="language">
                <option value="english">English</option>
                <option value="hindi">Hindi</option>
            </select>
        </div>

        <div>
            <label>Voice Gender</label>
            <select id="voiceGender">
                <option value="female">Female</option>
                <option value="male">Male</option>
            </select>
        </div>

        <div>
            <label>Video Format</label>
            <select id="aspectRatio">
                <option value="16:9">16:9 Long Video</option>
                <option value="9:16">9:16 Shorts</option>
                <option value="1:1">1:1 Square</option>
            </select>
        </div>

    </div>

    <button class="success" onclick="generateProject()">
        Generate New Project
    </button>

    <div id="generatorResult" class="status">
        Ready to generate your project.
    </div>
</section>


<section class="panel">
    <h2>My Projects</h2>

    <button onclick="loadProjects()">Refresh Projects</button>

    <div id="projectsList" class="status">
        No projects loaded yet.
    </div>
</section>


<section class="panel">
    <h2>Voice Studio</h2>

    <p class="muted">
        Generate narration using the selected Hindi or English voice.
    </p>

    <button class="success" onclick="generateProjectAudio()">
        Generate Full Project Audio
    </button>

    <button class="secondary" onclick="downloadProjectAudio()">
        Download Full Audio
    </button>

    <button class="secondary" onclick="downloadAudioZip()">
        Download Audio ZIP
    </button>

    <div id="audioResult" class="status">
        Select a project first.
    </div>
</section>


<section class="panel">
    <h2>Media Upload</h2>

    <label>Upload Images, Video Clips or Audio</label>
    <input id="mediaFiles" type="file" multiple accept="image/*,video/*,audio/*">

    <button onclick="uploadMedia()">Upload Project Media</button>

    <div id="mediaResult" class="status">
        No upload performed.
    </div>
</section>


<section class="panel">
    <h2>Thumbnail Studio</h2>

    <button onclick="generateThumbnailPrompt()">
        Generate Thumbnail Prompt
    </button>

    <div id="thumbnailResult" class="status">
        Thumbnail prompt will appear here.
    </div>
</section>


<section class="panel">
    <h2>Image Prompt Studio</h2>

    <button onclick="generateImagePrompt()">
        Generate Image Prompt
    </button>

    <div id="imagePromptResult" class="status">
        Image prompt will appear here.
    </div>
</section>


<section class="panel">
    <h2>SEO Studio</h2>

    <button onclick="generateSEO()">
        Generate SEO Package
    </button>

    <div id="seoResult" class="status">
        SEO title, description and tags will appear here.
    </div>
</section>


<section class="panel">
    <h2>Shorts Studio</h2>

    <button onclick="generateShorts()">
        Generate Shorts Metadata
    </button>

    <div id="shortsResult" class="status">
        Shorts metadata will appear here.
    </div>
</section>


<section class="panel">
    <h2>Final Video Export</h2>

    <label>Include Narration</label>
    <select id="includeNarration">
        <option value="true">Yes</option>
        <option value="false">No</option>
    </select>

    <label>Include Background Music</label>
    <select id="includeMusic">
        <option value="false">No</option>
        <option value="true">Yes</option>
    </select>

    <button class="success" onclick="startVideoRender()">
        Start Final Video Render
    </button>

    <div class="progress">
        <div id="renderProgress"></div>
    </div>

    <div id="renderResult" class="status">
        Video render not started.
    </div>
</section>


<section class="panel">
    <h2>Project Backup</h2>

    <button onclick="createProjectBackup()">
        Create Project Backup ZIP
    </button>

    <button class="secondary" onclick="loadProjectBackups()">
        View Project Backups
    </button>

    <label>Restore Backup ZIP</label>
    <input id="restoreFile" type="file" accept=".zip">

    <button class="danger" onclick="restoreProjectBackup()">
        Restore Backup
    </button>

    <div id="backupResult" class="status">
        Backup system ready.
    </div>
</section>


<section class="panel">
    <h2>Scene Planner</h2>

    <button onclick="loadProjectScenes()">
        Load Project Scenes
    </button>

    <div id="sceneResult" class="status">
        Select a project to view scenes.
    </div>
</section>

</div>

<footer>
    Village AI Video Studio PRO
    <br>
    Generated media and external publishing require user review.
</footer>


<script>
"use strict";

let activeProjectId = null;
let csrfToken = null;
let activeRenderTaskId = null;
let renderPollTimer = null;


function display(id, value) {
    const element = document.getElementById(id);

    if (!element) return;

    if (typeof value === "string") {
        element.textContent = value;
    } else {
        element.textContent = JSON.stringify(value, null, 2);
    }
}


async function loadCsrfToken() {

    try {

        const response = await fetch("/api/csrf-token", {
            credentials: "same-origin"
        });

        const data = await response.json();

        if (data.success && data.csrf_token) {
            csrfToken = data.csrf_token;
        } else if (data.csrf_token) {
            csrfToken = data.csrf_token;
        }

    } catch (error) {

        console.error("CSRF token error:", error);
    }
}


async function apiRequest(url, options = {}) {

    const method = (options.method || "GET").toUpperCase();

    const headers = new Headers(options.headers || {});

    if (method !== "GET" && method !== "HEAD") {

        if (!csrfToken) {
            await loadCsrfToken();
        }

        if (csrfToken) {
            headers.set("X-CSRF-Token", csrfToken);
        }
    }

    if (
        options.body &&
        !(options.body instanceof FormData) &&
        !headers.has("Content-Type")
    ) {
        headers.set("Content-Type", "application/json");
    }

    const response = await fetch(url, {
        ...options,
        method,
        headers,
        credentials: "same-origin"
    });

    const contentType = response.headers.get("content-type") || "";

    if (contentType.includes("application/json")) {

        const data = await response.json();

        if (!response.ok || data.success === false) {
            throw new Error(
                data.error || data.message || "Request failed."
            );
        }

        return data;
    }

    const text = await response.text();

    if (!response.ok) {
        throw new Error(text.slice(0, 300) || "Request failed.");
    }

    throw new Error(
        "Server returned an unexpected response instead of JSON."
    );
}


function requireProject() {

    if (!activeProjectId) {
        alert("Please select or generate a project first.");
        return false;
    }

    return true;
}


async function refreshStatus() {

    display("systemStatus", "Checking system...");

    try {

        const data = await apiRequest("/api/system/diagnostics");

        display("systemStatus", data.diagnostics);

    } catch (error) {

        display("systemStatus", "System check failed: " + error.message);
    }
}


async function generateProject() {

    const topic = document.getElementById("topic").value.trim();

    if (!topic) {
        alert("Please enter a video topic.");
        return;
    }

    const payload = {
        topic: topic,
        title: topic,
        channel_name: document.getElementById("channelName").value.trim(),
        duration_minutes: Number(document.getElementById("duration").value),
        language: document.getElementById("language").value,
        voice_language: document.getElementById("language").value,
        voice_gender: document.getElementById("voiceGender").value,
        aspect_ratio: document.getElementById("aspectRatio").value
    };

    display("generatorResult", "Generating project...");

    try {

        const data = await apiRequest("/api/generate", {
            method: "POST",
            body: JSON.stringify(payload)
        });

        const project = data.project || data.data || data;

        activeProjectId = project.id || project.project_id || null;

        display("generatorResult", data);

        await loadProjects();

    } catch (error) {

        display("generatorResult", "Error: " + error.message);
    }
}


async function loadProjects() {

    display("projectsList", "Loading projects...");

    try {

        const data = await apiRequest("/api/projects");

        const projects = data.projects || [];

        const container = document.getElementById("projectsList");

        container.replaceChildren();

        if (!projects.length) {
            container.textContent = "No projects found.";
            return;
        }

        projects.forEach(project => {

            const item = document.createElement("div");
            item.className = "project-item";

            const title = document.createElement("strong");
            title.textContent = project.title || project.topic || "Untitled";

            const id = document.createElement("div");
            id.className = "muted";
            id.textContent = "ID: " + project.id;

            const selectButton = document.createElement("button");
            selectButton.textContent = "Select Project";

            selectButton.addEventListener("click", () => {

                activeProjectId = project.id;

                display(
                    "generatorResult",
                    "Selected project: " + (project.title || project.id)
                );
            });

            item.append(title, id, selectButton);
            container.appendChild(item);
        });

    } catch (error) {

        display("projectsList", "Error: " + error.message);
    }
}


async function generateProjectAudio() {

    if (!requireProject()) return;

    display("audioResult", "Generating audio...");

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/audio/generate",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        display("audioResult", data);

    } catch (error) {

        display("audioResult", "Audio error: " + error.message);
    }
}


function downloadProjectAudio() {

    if (!requireProject()) return;

    window.location.href =
        "/api/projects/" +
        encodeURIComponent(activeProjectId) +
        "/audio/download";
}


async function downloadAudioZip() {

    if (!requireProject()) return;

    try {

        await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/audio/zip",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        window.location.href =
            "/api/projects/" +
            encodeURIComponent(activeProjectId) +
            "/audio/zip/download";

    } catch (error) {

        display("audioResult", error.message);
    }
}


async function uploadMedia() {

    if (!requireProject()) return;

    const files = document.getElementById("mediaFiles").files;

    if (!files.length) {
        alert("Select files first.");
        return;
    }

    const form = new FormData();

    for (const file of files) {
        form.append("files", file);
    }

    display("mediaResult", "Uploading media...");

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/media/upload",
            {
                method: "POST",
                body: form
            }
        );

        display("mediaResult", data);

    } catch (error) {

        display("mediaResult", "Upload error: " + error.message);
    }
}


async function generateThumbnailPrompt() {

    if (!requireProject()) return;

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/thumbnail/package",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        display("thumbnailResult", data);

    } catch (error) {

        display("thumbnailResult", error.message);
    }
}


async function generateImagePrompt() {

    if (!requireProject()) return;

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/image-prompts/package",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        display("imagePromptResult", data);

    } catch (error) {

        display("imagePromptResult", error.message);
    }
}


async function generateSEO() {

    if (!requireProject()) return;

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/seo/package",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        display("seoResult", data);

    } catch (error) {

        display("seoResult", error.message);
    }
}


async function generateShorts() {

    if (!requireProject()) return;

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/shorts/package",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        display("shortsResult", data);

    } catch (error) {

        display("shortsResult", error.message);
    }
}


async function startVideoRender() {

    if (!requireProject()) return;

    if (renderPollTimer) {
        clearInterval(renderPollTimer);
        renderPollTimer = null;
    }

    display("renderResult", "Starting video render...");

    document.getElementById("renderProgress").style.width = "5%";

    const payload = {
        include_narration:
            document.getElementById("includeNarration").value === "true",

        include_music:
            document.getElementById("includeMusic").value === "true",

        aspect_ratio:
            document.getElementById("aspectRatio").value,

        quality: "high"
    };

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/video/render/start",
            {
                method: "POST",
                body: JSON.stringify(payload)
            }
        );

        activeRenderTaskId = data.task_id;

        display("renderResult", data);

        pollRenderTask();

        renderPollTimer = setInterval(
            pollRenderTask,
            3000
        );

    } catch (error) {

        display("renderResult", "Render error: " + error.message);
    }
}


async function pollRenderTask() {

    if (!activeRenderTaskId) return;

    try {

        const data = await apiRequest(
            "/api/tasks/" + encodeURIComponent(activeRenderTaskId)
        );

        const task = data.task;

        document.getElementById("renderProgress").style.width =
            Math.max(0, Math.min(100, Number(task.progress || 0))) + "%";

        display("renderResult", task);

        if (
            task.status === "completed" ||
            task.status === "failed"
        ) {

            if (renderPollTimer) {
                clearInterval(renderPollTimer);
                renderPollTimer = null;
            }

            if (task.status === "completed") {

                const downloadUrl =
                    "/api/projects/" +
                    encodeURIComponent(activeProjectId) +
                    "/video/download";

                const link = document.createElement("a");
                link.href = downloadUrl;
                link.textContent = "Download Final Video";
                link.style.display = "block";
                link.style.marginTop = "12px";
                link.style.color = "#22c58b";

                const container = document.getElementById("renderResult");

                container.appendChild(document.createElement("br"));
                container.appendChild(link);
            }
        }

    } catch (error) {

        display("renderResult", "Task status error: " + error.message);

        if (renderPollTimer) {
            clearInterval(renderPollTimer);
            renderPollTimer = null;
        }
    }
}


async function createProjectBackup() {

    if (!requireProject()) return;

    display("backupResult", "Creating backup...");

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/backup",
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );

        display("backupResult", data);

        if (data.backup && data.backup.download_url) {

            const link = document.createElement("a");
            link.href = data.backup.download_url;
            link.textContent = "Download Backup ZIP";
            link.style.display = "block";
            link.style.marginTop = "12px";
            link.style.color = "#22c58b";

            document.getElementById("backupResult").appendChild(link);
        }

    } catch (error) {

        display("backupResult", error.message);
    }
}


async function loadProjectBackups() {

    if (!requireProject()) return;

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/backups"
        );

        display("backupResult", data);

    } catch (error) {

        display("backupResult", error.message);
    }
}


async function restoreProjectBackup() {

    const file = document.getElementById("restoreFile").files[0];

    if (!file) {
        alert("Select a backup ZIP file first.");
        return;
    }

    if (!confirm("Restore this backup as a new project?")) {
        return;
    }

    const form = new FormData();
    form.append("file", file);

    display("backupResult", "Restoring backup...");

    try {

        const data = await apiRequest(
            "/api/backups/restore",
            {
                method: "POST",
                body: form
            }
        );

        activeProjectId = data.project_id || null;

        display("backupResult", data);

        await loadProjects();

    } catch (error) {

        display("backupResult", "Restore error: " + error.message);
    }
}


async function loadProjectScenes() {

    if (!requireProject()) return;

    try {

        const data = await apiRequest(
            "/api/projects/" + encodeURIComponent(activeProjectId) + "/scenes"
        );

        display("sceneResult", data);

    } catch (error) {

        display("sceneResult", error.message);
    }
}


async function initializeDashboard() {

    await loadCsrfToken();

    await refreshStatus();

    await loadProjects();
}


initializeDashboard();

</script>

</body>
</html>
"""


# ------------------------------------------------------------
# DASHBOARD HOME ROUTE
# ------------------------------------------------------------

@app.route("/", methods=["GET"])
def dashboard_home():

    return render_template_string(DASHBOARD_HTML)


# ------------------------------------------------------------
# DASHBOARD VERSION API
# ------------------------------------------------------------

@app.route("/api/dashboard/version", methods=["GET"])
def api_dashboard_version():

    return jsonify({
        "success": True,
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "dashboard": "mobile-responsive",
        "features": [
            "project_generator",
            "project_list",
            "voice_studio",
            "media_upload",
            "thumbnail_prompt",
            "image_prompt",
            "seo",
            "shorts",
            "background_video_render",
            "project_backup",
            "project_restore",
            "scene_planner",
            "system_diagnostics"
        ]
    }), 200


# ============================================================
# END OF PART 14
# ============================================================
# ============================================================
# PART 15/15 — FINAL SETUP & APPLICATION STARTUP
# ============================================================

# ------------------------------------------------------------
# ENSURE REQUIRED FLASK IMPORTS
# ------------------------------------------------------------

from flask import (
    Flask,
    jsonify,
    request,
    session,
    send_file,
    send_from_directory,
    render_template_string,
    make_response
)


# ------------------------------------------------------------
# FINAL APPLICATION CONFIGURATION
# ------------------------------------------------------------

app.config["JSON_SORT_KEYS"] = False

app.config["MAX_CONTENT_LENGTH"] = (
    MAX_UPLOAD_MB * 1024 * 1024
)

app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

app.config["PROPAGATE_EXCEPTIONS"] = False

app.config["TRAP_HTTP_EXCEPTIONS"] = False


# ------------------------------------------------------------
# FINAL PROJECT SETTINGS
# ------------------------------------------------------------

FINAL_APP_SETTINGS = {
    "app_name": APP_NAME,
    "app_version": APP_VERSION,
    "max_scenes": MAX_SCENES,
    "max_upload_mb": MAX_UPLOAD_MB,
    "supported_languages": [
        "Hindi",
        "English"
    ],
    "supported_voice_types": [
        "Hindi Male",
        "Hindi Female",
        "English Male",
        "English Female"
    ],
    "video_formats": [
        "16:9",
        "9:16",
        "1:1"
    ],
    "publishing_requires_user_action": True,
    "automatic_youtube_publishing": False
}


# ------------------------------------------------------------
# FINAL APPLICATION INFORMATION API
# ------------------------------------------------------------

@app.route(
    "/api/system/info",
    methods=["GET"]
)
def api_final_system_info():

    return jsonify({
        "success": True,
        "application": FINAL_APP_SETTINGS,
        "server": "online",
        "generated_at": utc_now()
    }), 200


# ------------------------------------------------------------
# ROUTE INVENTORY
# ------------------------------------------------------------

def get_application_route_inventory():

    routes = []

    for rule in app.url_map.iter_rules():

        methods = sorted(
            method
            for method in rule.methods
            if method not in ("HEAD", "OPTIONS")
        )

        routes.append({
            "path": str(rule),
            "methods": methods,
            "endpoint": rule.endpoint
        })

    routes.sort(
        key=lambda item: item["path"]
    )

    return routes


@app.route(
    "/api/system/routes",
    methods=["GET"]
)
def api_application_route_inventory():

    routes = get_application_route_inventory()

    return jsonify({
        "success": True,
        "route_count": len(routes),
        "routes": routes
    }), 200


# ------------------------------------------------------------
# FINAL APPLICATION CHECK
# ------------------------------------------------------------

def final_application_check():

    report = {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "python_ready": True,
        "database_ready": False,
        "dashboard_ready": False,
        "routes_registered": False,
        "ffmpeg_available": False,
        "audio_engine_available": False,
        "errors": []
    }

    try:

        report["database_ready"] = (
            check_database_integrity()["database_readable"]
        )

    except Exception as exc:

        report["errors"].append(
            "Database: " + str(exc)
        )

    try:

        report["dashboard_ready"] = (
            app.view_functions.get("dashboard_home") is not None
        )

    except Exception as exc:

        report["errors"].append(
            "Dashboard: " + str(exc)
        )

    try:

        report["routes_registered"] = (
            len(list(app.url_map.iter_rules())) > 0
        )

    except Exception as exc:

        report["errors"].append(
            "Routes: " + str(exc)
        )

    try:

        report["ffmpeg_available"] = bool(
            ffmpeg_available()
        )

    except Exception as exc:

        report["errors"].append(
            "FFmpeg: " + str(exc)
        )

    try:

        import edge_tts

        report["audio_engine_available"] = True

    except Exception as exc:

        report["errors"].append(
            "Audio engine: " + str(exc)
        )

    report["overall_status"] = (
        "ready"
        if (
            report["database_ready"]
            and report["dashboard_ready"]
            and report["routes_registered"]
        )
        else "needs_attention"
    )

    return report


@app.route(
    "/api/system/final-check",
    methods=["GET"]
)
def api_final_application_check():

    report = final_application_check()

    return jsonify({
        "success": report["overall_status"] == "ready",
        "final_check": report
    }), 200


# ------------------------------------------------------------
# FINAL APPLICATION RESPONSE
# ------------------------------------------------------------

@app.route(
    "/api/system/ready",
    methods=["GET"]
)
def api_application_ready():

    return jsonify({
        "success": True,
        "message": APP_NAME + " is responding.",
        "dashboard_url": "/",
        "health_url": "/health",
        "diagnostics_url": "/api/system/diagnostics",
        "version_url": "/api/system/info"
    }), 200


# ------------------------------------------------------------
# FINAL STARTUP LOGGING
# ------------------------------------------------------------

def final_startup_message():

    logging.info("========================================")
    logging.info("APPLICATION: %s", APP_NAME)
    logging.info("VERSION: %s", APP_VERSION)
    logging.info("DASHBOARD: /")
    logging.info("HEALTH: /health")
    logging.info("DIAGNOSTICS: /api/system/diagnostics")
    logging.info("DATABASE: %s", DB_PATH)
    logging.info("FFMPEG: %s", ffmpeg_available())
    logging.info("========================================")


try:

    final_startup_message()

except Exception:

    logging.exception(
        "Final startup logging failed."
    )


# ------------------------------------------------------------
# APPLICATION ENTRY POINT
# ------------------------------------------------------------

if __name__ == "__main__":

    port = int(
        os.environ.get("PORT", "5000")
    )

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        threaded=True
    )


# ============================================================
# END OF PART 15/15
# VILLAGE AI VIDEO STUDIO PRO
# ============================================================
