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
# ============================================================
# YOUTUBE AI STUDIO MASTER BACKUP PRO
# PART 2 OF 3
# SCRIPT + SCENES + VOICE + AUDIO + VIDEO ENGINE
# ============================================================


# ============================================================
# 15. SCRIPT GENERATOR
# ============================================================

def generate_script(topic, language="Hindi", duration="1 Minute"):
    topic = clean_text(topic, 2000)

    if not topic:
        raise ValueError("Video topic is required.")

    if language not in LANGUAGES:
        language = "Hindi"

    if duration not in DURATION_OPTIONS:
        duration = "1 Minute"

    duration_seconds = DURATION_OPTIONS[duration]

    words_per_minute = 120

    if language == "English":
        words_per_minute = 140

    target_words = max(
        50,
        int(duration_seconds / 60 * words_per_minute)
    )

    if language == "Hindi":
        opening = (
            f"नमस्कार दोस्तों! आज हम बात करेंगे {topic} के बारे में। "
            "इस वीडियो में आपको कई महत्वपूर्ण बातें जानने को मिलेंगी।"
        )

        middle = (
            f"{topic} को समझने के लिए हमें इसके अलग-अलग पहलुओं पर ध्यान देना होगा। "
            "हर छोटी जानकारी हमारे लिए उपयोगी हो सकती है। "
            "आइए इस विषय को आसान भाषा में समझते हैं। "
            "इससे हमें नई जानकारी मिलती है और हमारा नजरिया बेहतर होता है।"
        )

        ending = (
            "उम्मीद है कि आपको यह जानकारी पसंद आई होगी। "
            "वीडियो अच्छा लगा हो तो इसे शेयर करें और चैनल को सब्सक्राइब करें। "
            "धन्यवाद!"
        )

    else:
        opening = (
            f"Hello everyone! Today we are going to explore {topic}. "
            "In this video, we will discover some useful information."
        )

        middle = (
            f"To understand {topic}, we need to look at its different aspects. "
            "Every small detail can help us learn something new. "
            "Let's explore this subject in a simple and interesting way."
        )

        ending = (
            "I hope you enjoyed this video. "
            "Share this video and subscribe to the channel. "
            "Thank you for watching!"
        )

    parts = [opening]

    while sum(len(part.split()) for part in parts) < target_words:
        parts.append(middle)

    parts.append(ending)

    script = "\n\n".join(parts)

    return {
        "topic": topic,
        "language": language,
        "duration": duration,
        "target_words": target_words,
        "script": script,
        "created_at": current_time()
    }


# ============================================================
# 16. SAVE SCRIPT
# ============================================================

def save_project_script(project_id, script_data):
    root = create_project_directories(project_id)

    script_file = root / "scripts" / "main_script.json"

    script_file.write_text(
        json_dump(script_data),
        encoding="utf-8"
    )

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO assets
            (project_id, asset_type, filename, content, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                project_id,
                "script",
                str(script_file),
                json_dump(script_data),
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()

    log_activity(
        "script_saved",
        project_id,
        "Main script saved"
    )

    return str(script_file)


# ============================================================
# 17. GET SAVED SCRIPT
# ============================================================

def get_project_script(project_id):
    script_file = (
        project_path(project_id)
        / "scripts"
        / "main_script.json"
    )

    if not script_file.exists():
        return None

    try:
        return json.loads(
            script_file.read_text(encoding="utf-8")
        )

    except Exception:
        logger.exception("Script reading failed.")
        return None


# ============================================================
# 18. SPLIT SCRIPT INTO SCENES
# ============================================================

def split_script_into_scenes(
    script,
    scene_duration=10
):
    script = clean_text(script, 100000)

    if not script:
        return []

    paragraphs = [
        item.strip()
        for item in re.split(r"\n+", script)
        if item.strip()
    ]

    scenes = []

    for paragraph in paragraphs:
        sentences = re.split(
            r"(?<=[.!?।])\s+",
            paragraph
        )

        current_text = ""

        for sentence in sentences:
            sentence = sentence.strip()

            if not sentence:
                continue

            if len(current_text) + len(sentence) > 350:
                if current_text:
                    scenes.append(current_text.strip())

                current_text = sentence

            else:
                current_text += " " + sentence

        if current_text.strip():
            scenes.append(current_text.strip())

    result = []

    for index, narration in enumerate(scenes, start=1):
        result.append({
            "scene_number": index,
            "title": f"Scene {index}",
            "narration": narration,
            "visual_prompt": (
                "Create a cinematic visual representing: "
                + narration
            ),
            "duration": scene_duration,
            "status": "pending"
        })

    return result


# ============================================================
# 19. SAVE SCENES TO DATABASE
# ============================================================

def save_project_scenes(project_id, scenes):
    if not get_project(project_id):
        raise ValueError("Project not found.")

    db = get_db()

    try:
        db.execute(
            "DELETE FROM scenes WHERE project_id = ?",
            (project_id,)
        )

        for scene in scenes:
            db.execute(
                """
                INSERT INTO scenes (
                    project_id,
                    scene_number,
                    title,
                    narration,
                    visual_prompt,
                    duration,
                    status,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    int(scene.get("scene_number", 1)),
                    clean_text(scene.get("title"), 200),
                    clean_text(scene.get("narration"), 5000),
                    clean_text(scene.get("visual_prompt"), 5000),
                    int(scene.get("duration", 10)),
                    "pending",
                    current_time()
                )
            )

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

    log_activity(
        "scenes_saved",
        project_id,
        f"{len(scenes)} scenes saved"
    )

    return len(scenes)


# ============================================================
# 20. GET PROJECT SCENES
# ============================================================

def get_project_scenes(project_id):
    db = get_db()

    try:
        rows = db.execute(
            """
            SELECT * FROM scenes
            WHERE project_id = ?
            ORDER BY scene_number ASC
            """,
            (project_id,)
        ).fetchall()

        return [
            dict(row) for row in rows
        ]

    finally:
        db.close()


# ============================================================
# 21. UPDATE ONE SCENE
# ============================================================

def update_scene(scene_id, updates):
    allowed = {
        "title",
        "narration",
        "visual_prompt",
        "duration",
        "status"
    }

    values = {}

    for key, value in updates.items():
        if key not in allowed:
            continue

        if key == "duration":
            try:
                value = max(1, min(int(value), 600))
            except (TypeError, ValueError):
                continue
        else:
            value = clean_text(value, 5000)

        values[key] = value

    if not values:
        return False

    fields = ", ".join(
        f"{key} = ?" for key in values
    )

    params = list(values.values())
    params.append(scene_id)

    db = get_db()

    try:
        cursor = db.execute(
            f"""
            UPDATE scenes
            SET {fields}
            WHERE id = ?
            """,
            params
        )

        db.commit()

        return cursor.rowcount > 0

    finally:
        db.close()


# ============================================================
# 22. VOICE ENGINE INFORMATION
# ============================================================

def get_voice_options():
    return {
        "available": EDGE_TTS_AVAILABLE,
        "voices": VOICE_OPTIONS
    }


# ============================================================
# 23. GENERATE SINGLE SCENE AUDIO
# ============================================================

async def generate_scene_audio(
    text,
    output_file,
    voice="Hindi Male"
):
    if not EDGE_TTS_AVAILABLE:
        raise RuntimeError(
            "Edge TTS is not installed."
        )

    text = clean_text(text, 10000)

    if not text:
        raise ValueError("Narration text is empty.")

    if voice not in VOICE_OPTIONS:
        voice = "Hindi Male"

    output_file = Path(output_file)
    output_file.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    voice_id = VOICE_OPTIONS[voice]

    communicator = edge_tts.Communicate(
        text,
        voice_id
    )

    await communicator.save(str(output_file))

    return str(output_file)


# ============================================================
# 24. GENERATE AUDIO FOR ALL SCENES
# ============================================================

async def generate_all_scene_audio(
    project_id,
    voice="Hindi Male"
):
    scenes = get_project_scenes(project_id)

    if not scenes:
        raise ValueError("No scenes found.")

    root = create_project_directories(project_id)

    audio_folder = root / "audio"

    audio_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    generated = []

    for scene in scenes:
        scene_number = scene["scene_number"]

        narration = scene["narration"]

        filename = (
            f"scene_{scene_number:03d}.mp3"
        )

        output_file = audio_folder / filename

        try:
            await generate_scene_audio(
                narration,
                output_file,
                voice
            )

            db = get_db()

            try:
                db.execute(
                    """
                    UPDATE scenes
                    SET audio_file = ?, status = ?
                    WHERE id = ?
                    """,
                    (
                        str(output_file),
                        "audio_ready",
                        scene["id"]
                    )
                )

                db.commit()

            finally:
                db.close()

            generated.append(str(output_file))

        except Exception:
            logger.exception(
                "Audio generation failed for scene %s",
                scene_number
            )

    if generated:
        update_project_status(
            project_id,
            "audio_ready"
        )

    log_activity(
        "audio_generation",
        project_id,
        f"{len(generated)} audio files generated"
    )

    return generated


# ============================================================
# 25. CREATE AUDIO ZIP
# ============================================================

def create_audio_zip(project_id):
    root = project_path(project_id)
    audio_folder = root / "audio"

    if not audio_folder.exists():
        raise FileNotFoundError(
            "Audio folder not found."
        )

    audio_files = list(
        audio_folder.glob("*.mp3")
    )

    if not audio_files:
        raise FileNotFoundError(
            "No audio files available."
        )

    zip_path = (
        EXPORT_DIR
        / f"{safe_filename(project_id)}_audio.zip"
    )

    with zipfile.ZipFile(
        zip_path,
        "w",
        zipfile.ZIP_DEFLATED
    ) as archive:

        for audio_file in audio_files:
            archive.write(
                audio_file,
                arcname=audio_file.name
            )

    return str(zip_path)


# ============================================================
# 26. UPLOAD DIRECTORY
# ============================================================

def get_upload_folder(project_id):
    if not get_project(project_id):
        raise ValueError("Project not found.")

    folder = project_path(project_id) / "uploads"

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    return folder


# ============================================================
# 27. SAVE UPLOADED VIDEO CLIP
# ============================================================

def save_video_clip(project_id, uploaded_file):
    if not uploaded_file:
        raise ValueError("No file received.")

    original_name = clean_text(
        uploaded_file.filename,
        200
    )

    if not allowed_file(
        original_name,
        ALLOWED_VIDEO
    ):
        raise ValueError("Unsupported video format.")

    folder = get_upload_folder(project_id)

    extension = Path(original_name).suffix.lower()

    filename = (
        generate_id().replace("-", "")
        + extension
    )

    destination = folder / filename

    uploaded_file.save(str(destination))

    file_size = destination.stat().st_size

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO uploads (
                project_id,
                filename,
                original_name,
                file_type,
                file_size,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                str(destination),
                original_name,
                "video",
                file_size,
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()

    log_activity(
        "video_uploaded",
        project_id,
        original_name
    )

    update_project_status(
        project_id,
        "clips_uploaded"
    )

    return {
        "filename": filename,
        "original_name": original_name,
        "file_size": file_size,
        "path": str(destination)
    }


# ============================================================
# 28. SAVE UPLOADED AUDIO
# ============================================================

def save_audio_file(project_id, uploaded_file):
    if not uploaded_file:
        raise ValueError("No audio file received.")

    original_name = clean_text(
        uploaded_file.filename,
        200
    )

    if not allowed_file(
        original_name,
        ALLOWED_AUDIO
    ):
        raise ValueError("Unsupported audio format.")

    folder = get_upload_folder(project_id)

    extension = Path(original_name).suffix.lower()

    filename = generate_id() + extension

    destination = folder / filename

    uploaded_file.save(str(destination))

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO uploads (
                project_id,
                filename,
                original_name,
                file_type,
                file_size,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                str(destination),
                original_name,
                "audio",
                destination.stat().st_size,
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()

    return str(destination)


# ============================================================
# 29. SAVE UPLOADED IMAGE
# ============================================================

def save_image_file(project_id, uploaded_file):
    if not uploaded_file:
        raise ValueError("No image received.")

    original_name = clean_text(
        uploaded_file.filename,
        200
    )

    if not allowed_file(
        original_name,
        ALLOWED_IMAGE
    ):
        raise ValueError("Unsupported image format.")

    folder = get_upload_folder(project_id)

    extension = Path(original_name).suffix.lower()

    filename = generate_id() + extension

    destination = folder / filename

    uploaded_file.save(str(destination))

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO uploads (
                project_id,
                filename,
                original_name,
                file_type,
                file_size,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                str(destination),
                original_name,
                "image",
                destination.stat().st_size,
                current_time()
            )
        )

        db.commit()

    finally:
        db.close()

    return str(destination)


# ============================================================
# 30. LIST UPLOADED FILES
# ============================================================

def list_project_uploads(project_id):
    db = get_db()

    try:
        rows = db.execute(
            """
            SELECT * FROM uploads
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
# 31. FFMPEG DETECTION
# ============================================================

def get_ffmpeg_path():
    return shutil.which("ffmpeg")


def ffmpeg_available():
    return get_ffmpeg_path() is not None


def get_ffprobe_path():
    return shutil.which("ffprobe")


# ============================================================
# 32. VIDEO FILE VALIDATION
# ============================================================

def validate_video_files(files):
    valid = []

    for file_path in files:
        path = Path(file_path)

        if not path.exists():
            continue

        if path.suffix.lower() not in ALLOWED_VIDEO:
            continue

        if path.stat().st_size <= 0:
            continue

        valid.append(path)

    return valid


# ============================================================
# 33. MERGE VIDEO CLIPS
# ============================================================

def merge_video_clips(
    project_id,
    clip_paths,
    output_name="final_video.mp4"
):
    ffmpeg = get_ffmpeg_path()

    if not ffmpeg:
        raise RuntimeError(
            "FFmpeg is not installed on this server."
        )

    valid_files = validate_video_files(
        clip_paths
    )

    if not valid_files:
        raise ValueError(
            "No valid video clips found."
        )

    root = create_project_directories(project_id)

    output_folder = root / "exports"

    output_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    output_file = (
        output_folder
        / safe_filename(
            Path(output_name).stem
        )
    ).with_suffix(".mp4")

    with tempfile.TemporaryDirectory() as temp_dir:
        list_file = Path(temp_dir) / "clips.txt"

        with open(
            list_file,
            "w",
            encoding="utf-8"
        ) as file:
            for clip in valid_files:
                escaped = str(clip.resolve()).replace(
                    "'",
                    "'\\''"
                )

                file.write(
                    f"file '{escaped}'\n"
                )

        command = [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(output_file)
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=1800
        )

        if result.returncode != 0:
            logger.error(result.stderr[-4000:])

            raise RuntimeError(
                "FFmpeg video merge failed."
            )

    update_project_status(
        project_id,
        "merged"
    )

    log_activity(
        "video_merged",
        project_id,
        str(output_file)
    )

    return str(output_file)


# ============================================================
# 34. ADD AUDIO TO VIDEO
# ============================================================

def add_audio_to_video(
    video_file,
    audio_file,
    output_file
):
    ffmpeg = get_ffmpeg_path()

    if not ffmpeg:
        raise RuntimeError("FFmpeg not installed.")

    video = Path(video_file)
    audio = Path(audio_file)
    output = Path(output_file)

    if not video.exists():
        raise FileNotFoundError("Video file not found.")

    if not audio.exists():
        raise FileNotFoundError("Audio file not found.")

    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    command = [
        ffmpeg,
        "-y",
        "-i", str(video),
        "-i", str(audio),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-shortest",
        "-movflags", "+faststart",
        str(output)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=1800
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Audio and video merge failed: "
            + result.stderr[-2000:]
        )

    return str(output)


# ============================================================
# 35. VIDEO INFORMATION
# ============================================================

def get_video_information(video_file):
    ffprobe = get_ffprobe_path()

    if not ffprobe:
        return {
            "available": False,
            "message": "FFprobe not installed."
        }

    path = Path(video_file)

    if not path.exists():
        raise FileNotFoundError("Video not found.")

    command = [
        ffprobe,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=60
    )

    if result.returncode != 0:
        raise RuntimeError("Video inspection failed.")

    return json.loads(result.stdout)


# ============================================================
# 36. CREATE PROJECT EXPORT ZIP
# ============================================================

def create_project_backup_zip(project_id):
    if not get_project(project_id):
        raise ValueError("Project not found.")

    root = project_path(project_id)

    if not root.exists():
        raise FileNotFoundError("Project folder missing.")

    zip_path = (
        BACKUP_DIR
        / f"{safe_filename(project_id)}_backup.zip"
    )

    with zipfile.ZipFile(
        zip_path,
        "w",
        zipfile.ZIP_DEFLATED
    ) as archive:

        for file_path in root.rglob("*"):
            if file_path.is_file():
                archive.write(
                    file_path,
                    arcname=str(
                        file_path.relative_to(root)
                    )
                )

    return str(zip_path)


# ============================================================
# 37. ENGINE STATUS
# ============================================================

def get_engine_status():
    return {
        "script_engine": True,
        "scene_engine": True,
        "voice_engine": EDGE_TTS_AVAILABLE,
        "audio_zip_engine": True,
        "video_upload_engine": True,
        "ffmpeg_available": ffmpeg_available(),
        "ffprobe_available": get_ffprobe_path() is not None,
        "database_available": DB_PATH.exists()
    }


# ============================================================
# END OF PART 2
# NEXT: PART 3 - DASHBOARD + API + BACKUP + DEPLOYMENT
# ============================================================
# ============================================================
# YOUTUBE AI STUDIO MASTER BACKUP PRO
# PART 3 OF 3
# DASHBOARD + API + BACKUP + DEPLOYMENT
# ============================================================


# ============================================================
# 38. DASHBOARD HTML
# ============================================================

DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>YouTube AI Studio PRO</title>

<style>
* {
    box-sizing: border-box;
}

body {
    margin: 0;
    padding: 0;
    background: #101827;
    color: #ffffff;
    font-family: Arial, sans-serif;
}

header {
    background: #17243a;
    padding: 20px;
    text-align: center;
    border-bottom: 2px solid #30415d;
}

header h1 {
    margin: 0;
    font-size: 25px;
}

header p {
    color: #b8c6dc;
    margin-bottom: 0;
}

.container {
    max-width: 1100px;
    margin: auto;
    padding: 18px;
}

.card {
    background: #1b2a41;
    border: 1px solid #344761;
    border-radius: 12px;
    padding: 18px;
    margin-bottom: 18px;
}

.card h2 {
    margin-top: 0;
    color: #65c8ff;
}

input, select, textarea {
    width: 100%;
    padding: 12px;
    margin: 7px 0 14px;
    border: 1px solid #50627c;
    border-radius: 7px;
    background: #101827;
    color: white;
}

textarea {
    min-height: 120px;
    resize: vertical;
}

button {
    background: #1685e5;
    border: none;
    padding: 12px 17px;
    border-radius: 7px;
    color: white;
    font-weight: bold;
    cursor: pointer;
    margin: 4px 2px;
}

button:hover {
    background: #0866bb;
}

button.danger {
    background: #c33b48;
}

button.secondary {
    background: #52647d;
}

.project {
    padding: 12px;
    margin: 9px 0;
    background: #263953;
    border-radius: 8px;
}

.status {
    color: #82e6a5;
    font-size: 13px;
}

.result {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    background: #101827;
    padding: 12px;
    border-radius: 7px;
    margin-top: 10px;
}

.small {
    color: #b8c6dc;
    font-size: 13px;
}

.grid {
    display: grid;
    grid-template-columns: repeat(
        auto-fit,
        minmax(220px, 1fr)
    );
    gap: 12px;
}

.hidden {
    display: none;
}

footer {
    text-align: center;
    padding: 25px;
    color: #9aabc1;
}
</style>
</head>

<body>

<header>
    <h1>🎬 YouTube AI Studio PRO</h1>
    <p>Script • Scenes • Voice • Audio • Video • Export</p>
</header>

<div class="container">

    <div class="card">
        <h2>📊 Studio Dashboard</h2>
        <div id="systemInfo" class="small">
            Loading system information...
        </div>
        <button onclick="refreshDashboard()">
            Refresh Dashboard
        </button>
    </div>

    <div class="card">
        <h2>🚀 Create New Project</h2>

        <label>Project Name</label>
        <input id="projectName"
               placeholder="My YouTube Project">

        <label>Video Topic</label>
        <textarea id="topic"
                  placeholder="Enter your video topic"></textarea>

        <div class="grid">
            <div>
                <label>Language</label>
                <select id="language">
                    <option>Hindi</option>
                    <option>English</option>
                    <option>Punjabi</option>
                    <option>Bengali</option>
                    <option>Tamil</option>
                    <option>Telugu</option>
                    <option>Marathi</option>
                </select>
            </div>

            <div>
                <label>Duration</label>
                <select id="duration">
                    <option>1 Minute</option>
                    <option>3 Minutes</option>
                    <option>5 Minutes</option>
                    <option>10 Minutes</option>
                </select>
            </div>

            <div>
                <label>Voice</label>
                <select id="voice">
                    <option>Hindi Male</option>
                    <option>Hindi Female</option>
                    <option>English Male</option>
                    <option>English Female</option>
                    <option>British Male</option>
                    <option>British Female</option>
                </select>
            </div>
        </div>

        <button onclick="createProject()">
            Create Project
        </button>

        <div id="createResult" class="result hidden"></div>
    </div>

    <div class="card">
        <h2>📁 Your Projects</h2>
        <button onclick="loadProjects()">
            Load Projects
        </button>
        <div id="projects"></div>
    </div>

    <div class="card">
        <h2>✍️ Script Generator</h2>

        <input id="scriptProjectId"
               placeholder="Project ID">

        <button onclick="generateScript()">
            Generate Script
        </button>

        <div id="scriptResult" class="result hidden"></div>
    </div>

    <div class="card">
        <h2>🎞️ Scene Generator</h2>

        <input id="sceneProjectId"
               placeholder="Project ID">

        <button onclick="generateScenes()">
            Generate Scenes
        </button>

        <div id="sceneResult" class="result hidden"></div>
    </div>

    <div class="card">
        <h2>🎤 Voice & Audio Generator</h2>

        <input id="audioProjectId"
               placeholder="Project ID">

        <select id="audioVoice">
            <option>Hindi Male</option>
            <option>Hindi Female</option>
            <option>English Male</option>
            <option>English Female</option>
            <option>British Male</option>
            <option>British Female</option>
        </select>

        <button onclick="generateAudio()">
            Generate Scene Audio
        </button>

        <button class="secondary"
                onclick="downloadAudio()">
            Download Audio ZIP
        </button>

        <div id="audioResult" class="result hidden"></div>
    </div>

    <div class="card">
        <h2>📤 Upload Video Clips</h2>

        <input id="uploadProjectId"
               placeholder="Project ID">

        <input id="videoFiles"
               type="file"
               accept="video/*"
               multiple>

        <button onclick="uploadVideos()">
            Upload Selected Clips
        </button>

        <div id="uploadResult" class="result hidden"></div>
    </div>

    <div class="card">
        <h2>🎬 Final Video Export</h2>

        <input id="mergeProjectId"
               placeholder="Project ID">

        <button onclick="mergeVideos()">
            Merge Uploaded Clips
        </button>

        <div id="mergeResult" class="result hidden"></div>
    </div>

    <div class="card">
        <h2>💾 Project Backup</h2>

        <input id="backupProjectId"
               placeholder="Project ID">

        <button onclick="downloadBackup()">
            Download Project Backup ZIP
        </button>

        <div id="backupResult" class="result hidden"></div>
    </div>

</div>

<footer>
    YouTube AI Studio PRO - Master Backup Edition
</footer>

<script>

async function api(url, options = {}) {
    const response = await fetch(url, options);
    const data = await response.json();

    if (!response.ok || !data.success) {
        throw new Error(data.message || "Request failed");
    }

    return data;
}

function showResult(id, text) {
    const element = document.getElementById(id);
    element.classList.remove("hidden");
    element.textContent = text;
}

async function refreshDashboard() {
    try {
        const data = await api("/api/system");

        document.getElementById("systemInfo").textContent =
            JSON.stringify(data.data, null, 2);

    } catch (error) {
        document.getElementById("systemInfo").textContent =
            error.message;
    }
}

async function createProject() {
    try {
        const payload = {
            name: document.getElementById("projectName").value,
            topic: document.getElementById("topic").value,
            language: document.getElementById("language").value,
            duration: document.getElementById("duration").value,
            voice: document.getElementById("voice").value
        };

        const data = await api("/api/projects", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(payload)
        });

        const project = data.data;

        showResult(
            "createResult",
            "Project created!\nProject ID: " + project.id
        );

        document.getElementById("scriptProjectId").value =
            project.id;

        document.getElementById("sceneProjectId").value =
            project.id;

        document.getElementById("audioProjectId").value =
            project.id;

        document.getElementById("uploadProjectId").value =
            project.id;

        document.getElementById("mergeProjectId").value =
            project.id;

        document.getElementById("backupProjectId").value =
            project.id;

        loadProjects();

    } catch (error) {
        showResult("createResult", error.message);
    }
}

async function loadProjects() {
    try {
        const data = await api("/api/projects");

        const container = document.getElementById("projects");
        container.innerHTML = "";

        data.data.forEach(project => {
            const item = document.createElement("div");
            item.className = "project";

            const title = document.createElement("strong");
            title.textContent = project.name;

            const details = document.createElement("p");
            details.textContent =
                "ID: " + project.id +
                " | Status: " + project.status;

            const button = document.createElement("button");
            button.textContent = "Use Project";

            button.onclick = () => {
                [
                    "scriptProjectId",
                    "sceneProjectId",
                    "audioProjectId",
                    "uploadProjectId",
                    "mergeProjectId",
                    "backupProjectId"
                ].forEach(id => {
                    document.getElementById(id).value =
                        project.id;
                });
            };

            item.appendChild(title);
            item.appendChild(details);
            item.appendChild(button);

            container.appendChild(item);
        });

    } catch (error) {
        document.getElementById("projects").textContent =
            error.message;
    }
}

async function generateScript() {
    try {
        const id =
            document.getElementById("scriptProjectId").value;

        const data = await api(
            "/api/projects/" + encodeURIComponent(id) +
            "/generate-script",
            { method: "POST" }
        );

        showResult(
            "scriptResult",
            data.data.script
        );

    } catch (error) {
        showResult("scriptResult", error.message);
    }
}

async function generateScenes() {
    try {
        const id =
            document.getElementById("sceneProjectId").value;

        const data = await api(
            "/api/projects/" + encodeURIComponent(id) +
            "/generate-scenes",
            { method: "POST" }
        );

        showResult(
            "sceneResult",
            JSON.stringify(data.data, null, 2)
        );

    } catch (error) {
        showResult("sceneResult", error.message);
    }
}

async function generateAudio() {
    try {
        const id =
            document.getElementById("audioProjectId").value;

        const voice =
            document.getElementById("audioVoice").value;

        const data = await api(
            "/api/projects/" + encodeURIComponent(id) +
            "/generate-audio",
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ voice })
            }
        );

        showResult(
            "audioResult",
            JSON.stringify(data.data, null, 2)
        );

    } catch (error) {
        showResult("audioResult", error.message);
    }
}

function downloadAudio() {
    const id =
        document.getElementById("audioProjectId").value;

    window.location.href =
        "/api/projects/" + encodeURIComponent(id) +
        "/audio.zip";
}

async function uploadVideos() {
    try {
        const id =
            document.getElementById("uploadProjectId").value;

        const files =
            document.getElementById("videoFiles").files;

        if (!files.length) {
            throw new Error("Select video clips first.");
        }

        const form = new FormData();

        for (const file of files) {
            form.append("videos", file);
        }

        const data = await api(
            "/api/projects/" + encodeURIComponent(id) +
            "/upload-videos",
            {
                method: "POST",
                body: form
            }
        );

        showResult(
            "uploadResult",
            JSON.stringify(data.data, null, 2)
        );

    } catch (error) {
        showResult("uploadResult", error.message);
    }
}

async function mergeVideos() {
    try {
        const id =
            document.getElementById("mergeProjectId").value;

        const data = await api(
            "/api/projects/" + encodeURIComponent(id) +
            "/merge-videos",
            { method: "POST" }
        );

        showResult(
            "mergeResult",
            JSON.stringify(data.data, null, 2)
        );

    } catch (error) {
        showResult("mergeResult", error.message);
    }
}

function downloadBackup() {
    const id =
        document.getElementById("backupProjectId").value;

    window.location.href =
        "/api/projects/" + encodeURIComponent(id) +
        "/backup.zip";
}

refreshDashboard();
loadProjects();

</script>

</body>
</html>
"""


# ============================================================
# 39. DASHBOARD ROUTE
# ============================================================

@app.route("/", methods=["GET"])
def home():
    return render_template_string(DASHBOARD_HTML)


# ============================================================
# 40. HEALTH CHECK
# ============================================================

@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({
        "success": True,
        "application": APP_NAME,
        "version": APP_VERSION,
        "status": "running",
        "time": current_time()
    })


# ============================================================
# 41. SYSTEM INFORMATION API
# ============================================================

@app.route("/api/system", methods=["GET"])
def system_information():
    info = get_system_info()

    info["engines"] = get_engine_status()

    return success_response(info)


# ============================================================
# 42. PROJECT LIST API
# ============================================================

@app.route("/api/projects", methods=["GET"])
def api_list_projects():
    return success_response(
        list_projects()
    )


# ============================================================
# 43. CREATE PROJECT API
# ============================================================

@app.route("/api/projects", methods=["POST"])
def api_create_project():
    data = request.get_json(
        silent=True
    ) or {}

    try:
        project = create_project(
            name=data.get("name", ""),
            topic=data.get("topic", ""),
            language=data.get("language", "Hindi"),
            duration=data.get("duration", "1 Minute"),
            voice=data.get("voice", "Hindi Male")
        )

        return success_response(
            project,
            "Project created successfully."
        )

    except Exception as error:
        logger.exception("Project creation failed.")
        return error_response(str(error), 500)


# ============================================================
# 44. GET SINGLE PROJECT API
# ============================================================

@app.route(
    "/api/projects/<project_id>",
    methods=["GET"]
)
def api_get_project(project_id):
    project = get_project(project_id)

    if not project:
        return error_response(
            "Project not found.",
            404
        )

    return success_response(project)


# ============================================================
# 45. UPDATE PROJECT API
# ============================================================

@app.route(
    "/api/projects/<project_id>",
    methods=["PUT"]
)
def api_update_project(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    data = request.get_json(
        silent=True
    ) or {}

    updated = update_project(
        project_id,
        data
    )

    if not updated:
        return error_response(
            "No valid project fields supplied."
        )

    return success_response(
        get_project(project_id),
        "Project updated."
    )


# ============================================================
# 46. DELETE PROJECT API
# ============================================================

@app.route(
    "/api/projects/<project_id>",
    methods=["DELETE"]
)
def api_delete_project(project_id):
    deleted = delete_project(project_id)

    if not deleted:
        return error_response(
            "Project not found.",
            404
        )

    return success_response(
        {},
        "Project deleted."
    )


# ============================================================
# 47. GENERATE SCRIPT API
# ============================================================

@app.route(
    "/api/projects/<project_id>/generate-script",
    methods=["POST"]
)
def api_generate_script(project_id):
    project = get_project(project_id)

    if not project:
        return error_response(
            "Project not found.",
            404
        )

    try:
        result = generate_script(
            project["topic"],
            project["language"],
            project["duration"]
        )

        save_project_script(
            project_id,
            result
        )

        update_project_status(
            project_id,
            "script_ready"
        )

        return success_response(
            result,
            "Script generated."
        )

    except Exception as error:
        logger.exception("Script generation failed.")
        return error_response(str(error), 500)


# ============================================================
# 48. GENERATE SCENES API
# ============================================================

@app.route(
    "/api/projects/<project_id>/generate-scenes",
    methods=["POST"]
)
def api_generate_scenes(project_id):
    project = get_project(project_id)

    if not project:
        return error_response(
            "Project not found.",
            404
        )

    script_data = get_project_script(project_id)

    if not script_data:
        script_data = generate_script(
            project["topic"],
            project["language"],
            project["duration"]
        )

        save_project_script(
            project_id,
            script_data
        )

    scenes = split_script_into_scenes(
        script_data["script"]
    )

    count = save_project_scenes(
        project_id,
        scenes
    )

    return success_response({
        "scene_count": count,
        "scenes": get_project_scenes(project_id)
    })


# ============================================================
# 49. GET SCENES API
# ============================================================

@app.route(
    "/api/projects/<project_id>/scenes",
    methods=["GET"]
)
def api_get_scenes(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    return success_response(
        get_project_scenes(project_id)
    )


# ============================================================
# 50. UPDATE SCENE API
# ============================================================

@app.route(
    "/api/scenes/<int:scene_id>",
    methods=["PUT"]
)
def api_update_scene(scene_id):
    data = request.get_json(
        silent=True
    ) or {}

    updated = update_scene(
        scene_id,
        data
    )

    if not updated:
        return error_response(
            "Scene not found or no valid fields."
        )

    return success_response(
        {"scene_id": scene_id},
        "Scene updated."
    )


# ============================================================
# 51. GENERATE AUDIO API
# ============================================================

@app.route(
    "/api/projects/<project_id>/generate-audio",
    methods=["POST"]
)
def api_generate_audio(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    if not EDGE_TTS_AVAILABLE:
        return error_response(
            "Edge TTS is not installed on server.",
            503
        )

    data = request.get_json(
        silent=True
    ) or {}

    voice = data.get(
        "voice",
        "Hindi Male"
    )

    try:
        generated = asyncio.run(
            generate_all_scene_audio(
                project_id,
                voice
            )
        )

        return success_response({
            "generated_count": len(generated),
            "files": generated
        })

    except Exception as error:
        logger.exception("Audio API failed.")
        return error_response(str(error), 500)


# ============================================================
# 52. AUDIO ZIP DOWNLOAD API
# ============================================================

@app.route(
    "/api/projects/<project_id>/audio.zip",
    methods=["GET"]
)
def api_audio_zip(project_id):
    try:
        zip_path = create_audio_zip(
            project_id
        )

        return send_file(
            zip_path,
            as_attachment=True,
            download_name="project_audio.zip"
        )

    except Exception as error:
        return error_response(str(error), 404)


# ============================================================
# 53. VIDEO UPLOAD API
# ============================================================

@app.route(
    "/api/projects/<project_id>/upload-videos",
    methods=["POST"]
)
def api_upload_videos(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    files = request.files.getlist("videos")

    if not files:
        return error_response(
            "No video files received."
        )

    uploaded = []
    errors = []

    for item in files:
        try:
            result = save_video_clip(
                project_id,
                item
            )

            uploaded.append(result)

        except Exception as error:
            errors.append({
                "filename": item.filename,
                "error": str(error)
            })

    return success_response({
        "uploaded": uploaded,
        "errors": errors,
        "uploaded_count": len(uploaded)
    })


# ============================================================
# 54. AUDIO UPLOAD API
# ============================================================

@app.route(
    "/api/projects/<project_id>/upload-audio",
    methods=["POST"]
)
def api_upload_audio(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    item = request.files.get("audio")

    if not item:
        return error_response(
            "Audio file missing."
        )

    try:
        saved = save_audio_file(
            project_id,
            item
        )

        return success_response({
            "path": saved
        })

    except Exception as error:
        return error_response(str(error))


# ============================================================
# 55. IMAGE UPLOAD API
# ============================================================

@app.route(
    "/api/projects/<project_id>/upload-image",
    methods=["POST"]
)
def api_upload_image(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    item = request.files.get("image")

    if not item:
        return error_response(
            "Image file missing."
        )

    try:
        saved = save_image_file(
            project_id,
            item
        )

        return success_response({
            "path": saved
        })

    except Exception as error:
        return error_response(str(error))


# ============================================================
# 56. LIST UPLOADS API
# ============================================================

@app.route(
    "/api/projects/<project_id>/uploads",
    methods=["GET"]
)
def api_list_uploads(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    return success_response(
        list_project_uploads(project_id)
    )


# ============================================================
# 57. MERGE VIDEOS API
# ============================================================

@app.route(
    "/api/projects/<project_id>/merge-videos",
    methods=["POST"]
)
def api_merge_videos(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    uploads = list_project_uploads(
        project_id
    )

    clip_paths = [
        item["filename"]
        for item in uploads
        if item["file_type"] == "video"
    ]

    try:
        output = merge_video_clips(
            project_id,
            clip_paths
        )

        return success_response({
            "output_file": output,
            "download_url": (
                "/api/projects/"
                + project_id
                + "/final-video"
            )
        })

    except Exception as error:
        logger.exception("Video merge failed.")
        return error_response(str(error), 500)


# ============================================================
# 58. FINAL VIDEO DOWNLOAD API
# ============================================================

@app.route(
    "/api/projects/<project_id>/final-video",
    methods=["GET"]
)
def api_final_video(project_id):
    output = (
        project_path(project_id)
        / "exports"
        / "final_video.mp4"
    )

    if not output.exists():
        return error_response(
            "Final video not found.",
            404
        )

    return send_file(
        output,
        as_attachment=True,
        download_name="final_video.mp4"
    )


# ============================================================
# 59. PROJECT BACKUP API
# ============================================================

@app.route(
    "/api/projects/<project_id>/backup.zip",
    methods=["GET"]
)
def api_project_backup(project_id):
    try:
        backup_file = create_project_backup_zip(
            project_id
        )

        return send_file(
            backup_file,
            as_attachment=True,
            download_name="project_backup.zip"
        )

    except Exception as error:
        return error_response(str(error), 404)


# ============================================================
# 60. PROJECT NOTES API
# ============================================================

@app.route(
    "/api/projects/<project_id>/notes",
    methods=["GET", "POST"]
)
def api_project_notes(project_id):
    if not get_project(project_id):
        return error_response(
            "Project not found.",
            404
        )

    if request.method == "POST":
        data = request.get_json(
            silent=True
        ) or {}

        note = data.get("note", "")

        if not add_project_note(
            project_id,
            note
        ):
            return error_response(
                "Could not save note."
            )

        return success_response(
            {},
            "Note saved."
        )

    return success_response(
        get_project_notes(project_id)
    )


# ============================================================
# 61. ACTIVITY LOG API
# ============================================================

@app.route(
    "/api/activity",
    methods=["GET"]
)
def api_activity():
    db = get_db()

    try:
        rows = db.execute(
            """
            SELECT * FROM activity_logs
            ORDER BY id DESC
            LIMIT 100
            """
        ).fetchall()

        return success_response([
            dict(row) for row in rows
        ])

    finally:
        db.close()


# ============================================================
# 62. ENGINE STATUS API
# ============================================================

@app.route(
    "/api/engines",
    methods=["GET"]
)
def api_engines():
    return success_response(
        get_engine_status()
    )


# ============================================================
# 63. BACKUP DATABASE
# ============================================================

def backup_database():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            "Database not found."
        )

    destination = (
        BACKUP_DIR
        / (
            "database_backup_"
            + datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            + ".db"
        )
    )

    source_db = sqlite3.connect(
        str(DB_PATH)
    )

    target_db = sqlite3.connect(
        str(destination)
    )

    try:
        source_db.backup(target_db)

    finally:
        target_db.close()
        source_db.close()

    return str(destination)


# ============================================================
# 64. DATABASE BACKUP API
# ============================================================

@app.route(
    "/api/database/backup",
    methods=["POST"]
)
def api_database_backup():
    try:
        backup_file = backup_database()

        return success_response({
            "backup_file": backup_file
        })

    except Exception as error:
        return error_response(
            str(error),
            500
        )


# ============================================================
# 65. APPLICATION DIAGNOSTICS
# ============================================================

def run_diagnostics():
    results = {
        "database": DB_PATH.exists(),
        "project_directory": PROJECT_DIR.exists(),
        "upload_directory": UPLOAD_DIR.exists(),
        "export_directory": EXPORT_DIR.exists(),
        "edge_tts": EDGE_TTS_AVAILABLE,
        "ffmpeg": ffmpeg_available(),
        "ffprobe": get_ffprobe_path() is not None
    }

    results["ready"] = all([
        results["database"],
        results["project_directory"],
        results["upload_directory"],
        results["export_directory"]
    ])

    return results


@app.route(
    "/api/diagnostics",
    methods=["GET"]
)
def api_diagnostics():
    return success_response(
        run_diagnostics()
    )


# ============================================================
# 66. ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def page_not_found(error):
    if request.path.startswith("/api/"):
        return error_response(
            "API endpoint not found.",
            404
        )

    return "Page not found.", 404


@app.errorhandler(413)
def upload_too_large(error):
    return error_response(
        "Upload exceeds maximum allowed size.",
        413
    )


@app.errorhandler(500)
def internal_server_error(error):
    logger.exception("Internal server error.")

    if request.path.startswith("/api/"):
        return error_response(
            "Internal server error.",
            500
        )

    return "Internal server error.", 500


# ============================================================
# 67. STARTUP INITIALIZATION
# ============================================================

def startup():
    logger.info(
        "Starting %s version %s",
        APP_NAME,
        APP_VERSION
    )

    init_database()

    logger.info(
        "Database initialization complete."
    )

    logger.info(
        "FFmpeg available: %s",
        ffmpeg_available()
    )

    logger.info(
        "Edge TTS available: %s",
        EDGE_TTS_AVAILABLE
    )

    logger.info(
        "Startup complete."
    )


# ============================================================
# 68. APPLICATION ENTRY POINT
# ============================================================

if __name__ == "__main__":
    startup()

    port = int(
        os.environ.get("PORT", 5000)
    )

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )


# ============================================================
# END OF PART 3
# END OF MASTER BACKUP PRO
# ============================================================
