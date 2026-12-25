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
# ============================================================
# PART 2: SCRIPT GENERATOR AND CREATOR TOOLS
# ============================================================

# ============================================================
# 13. SCRIPT TEMPLATES
# ============================================================

SCRIPT_TEMPLATES = {
    "motivational": {
        "name": "Motivational Story",
        "intro": "आज की कहानी हमें एक महत्वपूर्ण सीख देती है।",
        "ending": "याद रखिए, मेहनत और धैर्य से रास्ते बनते हैं।"
    },
    "village": {
        "name": "Village Story",
        "intro": "एक सुंदर से गाँव में एक नई सुबह की शुरुआत हुई।",
        "ending": "मेरा गाँव, मेरी पहचान।"
    },
    "educational": {
        "name": "Educational Video",
        "intro": "आज हम एक नया और उपयोगी विषय समझेंगे।",
        "ending": "जानकारी पसंद आई हो तो वीडियो साझा करें।"
    },
    "entertainment": {
        "name": "Entertainment Story",
        "intro": "आज की कहानी में एक दिलचस्प मोड़ आने वाला है।",
        "ending": "कहानी का अगला भाग और भी रोचक होगा।"
    },
    "travel": {
        "name": "Travel Video",
        "intro": "आज हम एक खूबसूरत जगह की यात्रा पर चलेंगे।",
        "ending": "ऐसी और यात्राओं के लिए जुड़े रहिए।"
    },
    "shorts": {
        "name": "YouTube Shorts",
        "intro": "रुकिए! आज की यह बात आपके काम आ सकती है।",
        "ending": "ऐसी जानकारी के लिए जुड़े रहिए।"
    }
}


# ============================================================
# 14. LANGUAGE TEXT LIBRARY
# ============================================================

TEXT_LIBRARY = {
    "Hindi": {
        "welcome": "आपका स्वागत है।",
        "subscribe": "चैनल को सब्सक्राइब जरूर करें।",
        "like": "वीडियो पसंद आए तो लाइक करें।",
        "share": "इसे अपने दोस्तों के साथ साझा करें।",
        "comment": "अपनी राय कमेंट में लिखें।",
        "thankyou": "वीडियो देखने के लिए धन्यवाद।"
    },
    "English": {
        "welcome": "Welcome to our channel.",
        "subscribe": "Please subscribe to our channel.",
        "like": "Please like this video.",
        "share": "Share this video with your friends.",
        "comment": "Write your thoughts in the comments.",
        "thankyou": "Thank you for watching."
    }
}


def get_language_text(language, key):
    language_data = TEXT_LIBRARY.get(
        language,
        TEXT_LIBRARY["Hindi"]
    )

    return language_data.get(
        key,
        TEXT_LIBRARY["Hindi"].get(key, "")
    )


# ============================================================
# 15. TOPIC ANALYSIS
# ============================================================

def analyze_topic(topic):
    topic = clean_text(topic, 2000)

    words = [
        word for word in re.split(r"\s+", topic)
        if word
    ]

    return {
        "topic": topic,
        "word_count": len(words),
        "character_count": len(topic),
        "keywords": words[:15],
        "is_empty": not bool(topic)
    }


# ============================================================
# 16. VIDEO SCRIPT GENERATOR
# ============================================================

def generate_script(
    topic,
    language="Hindi",
    style="motivational"
):
    topic = clean_text(topic, 2000)

    if not topic:
        return {
            "success": False,
            "error": "Please enter a video topic."
        }

    template = SCRIPT_TEMPLATES.get(
        style,
        SCRIPT_TEMPLATES["motivational"]
    )

    if language == "English":
        intro = "Welcome! Today we are exploring an interesting topic."
        body = (
            f"In this video, we will explore {topic}. "
            "We will understand its important points, "
            "useful lessons and practical ideas."
        )
        ending = (
            "Thank you for watching. "
            "Please like and subscribe for more videos."
        )
    else:
        intro = template["intro"]
        body = (
            f"आज हम {topic} के बारे में जानेंगे। "
            f"इस विषय के महत्वपूर्ण पहलुओं को समझेंगे। "
            f"इससे मिलने वाली सीख और उपयोगी जानकारी पर चर्चा करेंगे। "
            f"आइए इस विषय की शुरुआत करते हैं।"
        )
        ending = template["ending"]

    full_script = "\n\n".join([
        intro,
        body,
        ending
    ])

    return {
        "success": True,
        "topic": topic,
        "language": language,
        "style": style,
        "template": template["name"],
        "script": full_script,
        "word_count": len(full_script.split())
    }


# ============================================================
# 17. SCRIPT SECTION GENERATOR
# ============================================================

def generate_script_sections(topic, language="Hindi"):
    topic = clean_text(topic, 2000)

    if language == "English":
        sections = [
            ("Introduction", f"Welcome! Today's topic is {topic}."),
            ("Background", f"Let's understand the background of {topic}."),
            ("Main Point", f"Here are the important points about {topic}."),
            ("Explanation", f"Let's explore how {topic} works."),
            ("Conclusion", f"That was our guide to {topic}.")
        ]
    else:
        sections = [
            ("शुरुआत", f"आज का विषय है {topic}।"),
            ("परिचय", f"आइए {topic} को समझते हैं।"),
            ("मुख्य जानकारी", f"{topic} के कुछ महत्वपूर्ण पहलू हैं।"),
            ("विस्तार", f"अब इस विषय को थोड़ा विस्तार से समझते हैं।"),
            ("निष्कर्ष", f"आज हमने {topic} के बारे में सीखा।")
        ]

    return [
        {
            "section": title,
            "text": content
        }
        for title, content in sections
    ]


# ============================================================
# 18. SCENE PLANNER
# ============================================================

def make_scenes(topic, count=6, language="Hindi"):
    topic = clean_text(topic, 2000)

    count = max(1, min(int(count), 100))

    if language == "English":
        scene_titles = [
            "Opening Scene",
            "Topic Introduction",
            "Main Explanation",
            "Important Details",
            "Visual Story",
            "Final Message"
        ]
    else:
        scene_titles = [
            "शानदार शुरुआत",
            "विषय का परिचय",
            "मुख्य जानकारी",
            "महत्वपूर्ण दृश्य",
            "रोचक कहानी",
            "अंतिम संदेश"
        ]

    scenes = []

    for index in range(count):
        title = scene_titles[index % len(scene_titles)]

        if language == "English":
            narration = (
                f"Welcome to scene {index + 1}. "
                f"Today we are exploring {topic}. "
                "Let's continue our story."
            )

            visual = (
                f"Cinematic realistic visual for {topic}, "
                f"scene {index + 1}, detailed environment, "
                "smooth camera movement, natural lighting."
            )
        else:
            narration = (
                f"दृश्य {index + 1} में आपका स्वागत है। "
                f"आज हम {topic} को आगे समझेंगे। "
                "आइए कहानी को आगे बढ़ाते हैं।"
            )

            visual = (
                f"{topic} पर आधारित सिनेमैटिक दृश्य, "
                f"सीन {index + 1}, सुंदर वातावरण, "
                "नेचुरल लाइट और स्मूथ कैमरा मूवमेंट।"
            )

        scenes.append({
            "number": index + 1,
            "title": title,
            "narration": narration,
            "visual_prompt": visual,
            "duration": 10,
            "audio_file": "",
            "video_file": "",
            "status": "pending"
        })

    return scenes


# ============================================================
# 19. DURATION BASED SCENE PLANNER
# ============================================================

def scenes_for_duration(duration):
    return DURATION_OPTIONS.get(
        duration,
        DURATION_OPTIONS["1 Minute"]
    )


def generate_duration_scenes(
    topic,
    duration="1 Minute",
    language="Hindi"
):
    count = scenes_for_duration(duration)

    scenes = make_scenes(
        topic,
        count,
        language
    )

    for scene in scenes:
        scene["duration"] = 10

    return scenes


# ============================================================
# 20. VISUAL PROMPT GENERATOR
# ============================================================

def generate_visual_prompt(
    topic,
    scene_number=1,
    style="cinematic realistic",
    aspect_ratio="16:9"
):
    topic = clean_text(topic, 2000)

    scene_number = max(1, int(scene_number))

    return (
        f"{style}, {topic}, scene {scene_number}, "
        "high detail, natural lighting, "
        "professional cinematography, "
        "balanced composition, "
        f"{aspect_ratio} aspect ratio, "
        "smooth camera movement, "
        "visually clear storytelling"
    )


# ============================================================
# 21. IMAGE PROMPT GENERATOR
# ============================================================

def generate_image_prompt(
    topic,
    style="photorealistic",
    aspect_ratio="16:9"
):
    topic = clean_text(topic, 2000)

    return (
        f"{topic}, {style}, detailed background, "
        "professional composition, natural colors, "
        "high quality lighting, clear subject, "
        f"{aspect_ratio} aspect ratio"
    )


# ============================================================
# 22. THUMBNAIL PROMPT GENERATOR
# ============================================================

def generate_thumbnail_prompt(topic, language="Hindi"):
    topic = clean_text(topic, 1000)

    if language == "English":
        text_instruction = (
            "Use a short bold English headline, "
            "large readable typography."
        )
    else:
        text_instruction = (
            "Use a short bold Hindi headline, "
            "large readable Devanagari typography."
        )

    return (
        f"YouTube thumbnail about {topic}, "
        "eye-catching composition, "
        "strong visual subject, "
        "clear foreground and background, "
        "professional lighting, "
        f"{text_instruction} "
        "16:9 landscape composition"
    )


# ============================================================
# 23. YOUTUBE TITLE GENERATOR
# ============================================================

def generate_titles(topic, language="Hindi"):
    topic = clean_text(topic, 1000)

    if language == "English":
        return [
            f"The Complete Guide to {topic}",
            f"Everything You Should Know About {topic}",
            f"{topic}: Important Things to Understand",
            f"Learn About {topic} Today",
            f"An Interesting Story About {topic}"
        ]

    return [
        f"{topic} की पूरी जानकारी",
        f"{topic} के बारे में ये बातें जरूर जानें",
        f"{topic} की रोचक कहानी",
        f"{topic} से मिलने वाली महत्वपूर्ण सीख",
        f"आज जानिए {topic} का सच"
    ]


# ============================================================
# 24. YOUTUBE DESCRIPTION GENERATOR
# ============================================================

def generate_description(topic, language="Hindi"):
    topic = clean_text(topic, 1000)

    if language == "English":
        return (
            f"Welcome to our video about {topic}.\n\n"
            "In this video, we explore useful information "
            "and interesting points about this topic.\n\n"
            "Subscribe for more content.\n"
            "#YouTube #Learning #Video"
        )

    return (
        f"इस वीडियो में हम {topic} के बारे में "
        "महत्वपूर्ण जानकारी साझा कर रहे हैं।\n\n"
        "वीडियो पसंद आए तो लाइक और शेयर करें। "
        "ऐसी और वीडियो के लिए चैनल सब्सक्राइब करें।\n\n"
        "#YouTube #Hindi #Knowledge"
    )


# ============================================================
# 25. YOUTUBE TAG GENERATOR
# ============================================================

def generate_tags(topic):
    topic = clean_text(topic, 1000)

    words = [
        word.strip(".,!?;:#")
        for word in topic.split()
        if word.strip(".,!?;:#")
    ]

    tags = [
        topic,
        "youtube",
        "youtube video",
        "new video",
        "creator",
        "video content"
    ]

    tags.extend(words)

    unique_tags = []

    for tag in tags:
        if tag and tag.lower() not in [
            item.lower() for item in unique_tags
        ]:
            unique_tags.append(tag)

    return unique_tags[:30]


# ============================================================
# 26. HASHTAG GENERATOR
# ============================================================

def generate_hashtags(topic):
    topic = clean_text(topic, 1000)

    words = re.findall(r"[a-zA-Z0-9\u0900-\u097F]+", topic)

    hashtags = [
        "#" + word
        for word in words[:8]
        if len(word) > 1
    ]

    hashtags.extend([
        "#YouTube",
        "#Video",
        "#Creator"
    ])

    return list(dict.fromkeys(hashtags))


# ============================================================
# 27. YOUTUBE SEO PACKAGE
# ============================================================

def generate_seo_package(topic, language="Hindi"):
    return {
        "titles": generate_titles(topic, language),
        "description": generate_description(topic, language),
        "tags": generate_tags(topic),
        "hashtags": generate_hashtags(topic),
        "thumbnail_prompt": generate_thumbnail_prompt(
            topic,
            language
        )
    }


# ============================================================
# 28. YOUTUBE SHORTS SCRIPT
# ============================================================

def generate_shorts_script(topic, language="Hindi"):
    topic = clean_text(topic, 1000)

    if language == "English":
        parts = [
            f"Stop scrolling! Today: {topic}.",
            f"Here is one interesting thing about {topic}.",
            "Remember this useful point.",
            "Follow for more short videos."
        ]
    else:
        parts = [
            f"रुकिए! आज बात करते हैं {topic} की।",
            f"{topic} के बारे में एक रोचक बात जानिए।",
            "इस महत्वपूर्ण बात को याद रखिए।",
            "ऐसी और जानकारी के लिए जुड़े रहिए।"
        ]

    return {
        "topic": topic,
        "format": "vertical 9:16",
        "estimated_duration": "20-30 seconds",
        "script": parts
    }


# ============================================================
# 29. BACKGROUND MUSIC PLANNER
# ============================================================

MUSIC_STYLES = {
    "village": "soft Indian folk instrumental",
    "motivational": "inspiring cinematic instrumental",
    "sad": "gentle emotional piano instrumental",
    "travel": "uplifting travel background music",
    "educational": "light calm background music",
    "suspense": "subtle suspense instrumental",
    "happy": "cheerful upbeat instrumental"
}


def generate_music_plan(style="motivational"):
    style = clean_text(style, 100)

    music = MUSIC_STYLES.get(
        style,
        MUSIC_STYLES["motivational"]
    )

    return {
        "style": style,
        "suggestion": music,
        "volume": "low under narration",
        "note": (
            "Use music that you own or have permission to use."
        )
    }


# ============================================================
# 30. SEVEN DAY CONTENT CALENDAR
# ============================================================

def generate_content_calendar(channel_topic):
    channel_topic = clean_text(channel_topic, 1000)

    ideas = [
        "Introduction video",
        "Interesting facts",
        "Short story",
        "Behind the scenes",
        "Educational video",
        "Audience question",
        "Weekly highlights"
    ]

    calendar = []

    start = date.today()

    for index, idea in enumerate(ideas):
        calendar.append({
            "day": index + 1,
            "date": (start + timedelta(days=index)).isoformat(),
            "idea": idea,
            "channel_topic": channel_topic
        })

    return calendar


# ============================================================
# 31. SIX PART VILLAGE STORY
# ============================================================

def generate_village_story():
    story = [
        {
            "scene": 1,
            "title": "गाँव की सुबह",
            "description": (
                "सूरज की पहली किरणें गाँव के खेतों "
                "और घरों को रोशन करती हैं।"
            )
        },
        {
            "scene": 2,
            "title": "गाँव की जिंदगी",
            "description": (
                "बच्चे स्कूल जाते हैं और गाँव के लोग "
                "अपने रोजमर्रा के काम शुरू करते हैं।"
            )
        },
        {
            "scene": 3,
            "title": "गाँव का परिवार",
            "description": (
                "परिवार के लोग मिलकर दिन की शुरुआत "
                "करते हैं और एक-दूसरे की मदद करते हैं।"
            )
        },
        {
            "scene": 4,
            "title": "किसानों की मेहनत",
            "description": (
                "किसान खेतों में मेहनत करते हैं। "
                "ट्रैक्टर खेतों में चलता है।"
            )
        },
        {
            "scene": 5,
            "title": "सुंदर गाँव की शाम",
            "description": (
                "सूरज ढलता है और गाँव में "
                "एक सुंदर सुनहरी शाम दिखाई देती है।"
            )
        },
        {
            "scene": 6,
            "title": "मेरा गाँव मेरी पहचान",
            "description": (
                "गाँव की संस्कृति, अपनापन और "
                "परंपराएँ हमारी पहचान हैं।"
            )
        }
    ]

    return story


# ============================================================
# 32. CREATOR ASSISTANT
# ============================================================

def creator_assistant(message):
    message = clean_text(message, 3000)

    if not message:
        return "कृपया अपना सवाल लिखें।"

    lower = message.lower()

    if "title" in lower or "टाइटल" in message:
        return "अपने वीडियो का मुख्य विषय बताइए। मैं टाइटल के सुझाव बना सकता हूँ।"

    if "thumbnail" in lower or "थंबनेल" in message:
        return "वीडियो का विषय बताइए। मैं Thumbnail Prompt बना सकता हूँ।"

    if "script" in lower or "स्क्रिप्ट" in message:
        return "अपना वीडियो विषय लिखिए। मैं एक शुरुआती स्क्रिप्ट तैयार कर सकता हूँ।"

    if "seo" in lower:
        return "वीडियो का विषय देकर SEO पैकेज तैयार करें।"

    if "shorts" in lower:
        return "YouTube Shorts के लिए छोटा विषय लिखिए।"

    return (
        "YouTube AI Studio Creator Assistant में आपका स्वागत है। "
        "आप Script, SEO, Thumbnail, Shorts और Video Planning "
        "के लिए अपने विषय का नाम लिख सकते हैं।"
    )


# ============================================================
# 33. SCENE PROMPT PACKAGE
# ============================================================

def generate_scene_prompt_package(topic, count=6):
    scenes = make_scenes(topic, count)

    package = []

    for scene in scenes:
        package.append({
            "number": scene["number"],
            "title": scene["title"],
            "voice_over": scene["narration"],
            "image_prompt": scene["visual_prompt"],
            "video_prompt": (
                scene["visual_prompt"]
                + " cinematic motion, smooth transitions"
            )
        })

    return package


# ============================================================
# 34. SCRIPT FILE EXPORT
# ============================================================

def export_script_text(project_id, script):
    root = create_project_folders(project_id)

    filename = (
        "script_"
        + datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        + ".txt"
    )

    path = root / "scripts" / filename

    path.write_text(
        clean_text(script, 100000),
        encoding="utf-8"
    )

    save_asset(
        project_id,
        "script",
        filename,
        script
    )

    return str(path)


# ============================================================
# 35. CREATOR TOOLS SUMMARY
# ============================================================

def creator_tools_summary():
    return {
        "script_generator": True,
        "scene_planner": True,
        "visual_prompts": True,
        "image_prompts": True,
        "thumbnail_prompts": True,
        "title_generator": True,
        "description_generator": True,
        "tag_generator": True,
        "hashtag_generator": True,
        "seo_package": True,
        "shorts_script": True,
        "music_planner": True,
        "content_calendar": True,
        "village_story": True,
        "creator_assistant": True
    }


# ============================================================
# END OF PART 2
# NEXT: AUDIO ENGINE + EDGE TTS + ZIP EXPORT
# ============================================================
# ============================================================
# PART 3: VOICE AND AUDIO ENGINE
# ============================================================

# ============================================================
# 36. VOICE ENGINE CONFIGURATION
# ============================================================

VOICE_ENGINE_NAME = "Edge TTS"

DEFAULT_VOICE = VOICE_OPTIONS["Hindi Male"]

VOICE_RATE = "+0%"
VOICE_VOLUME = "+0%"
VOICE_PITCH = "+0Hz"


def get_voice_name(voice_name):
    return VOICE_OPTIONS.get(
        voice_name,
        DEFAULT_VOICE
    )


def voice_engine_status():
    return {
        "engine": VOICE_ENGINE_NAME,
        "available": EDGE_TTS_AVAILABLE,
        "voices": list(VOICE_OPTIONS.keys())
    }


# ============================================================
# 37. ASYNC TEXT TO SPEECH
# ============================================================

async def create_tts_audio(
    text,
    output_path,
    voice=DEFAULT_VOICE,
    rate=VOICE_RATE,
    volume=VOICE_VOLUME,
    pitch=VOICE_PITCH
):
    if not EDGE_TTS_AVAILABLE:
        raise RuntimeError(
            "edge-tts is not installed."
        )

    text = clean_text(text, 50000)

    if not text:
        raise ValueError("Audio text cannot be empty.")

    output_path = Path(output_path)
    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    selected_voice = get_voice_name(voice)

    communicator = edge_tts.Communicate(
        text,
        selected_voice,
        rate=rate,
        volume=volume,
        pitch=pitch
    )

    await communicator.save(str(output_path))

    if not output_path.exists():
        raise RuntimeError("Audio file was not created.")

    if output_path.stat().st_size == 0:
        raise RuntimeError("Generated audio file is empty.")

    return str(output_path)


# ============================================================
# 38. SYNCHRONOUS TTS HELPER
# ============================================================

def run_tts(
    text,
    output_path,
    voice=DEFAULT_VOICE
):
    try:
        return asyncio.run(
            create_tts_audio(
                text,
                output_path,
                voice
            )
        )

    except RuntimeError as error:
        if "asyncio.run" not in str(error):
            raise

        loop = asyncio.new_event_loop()

        try:
            return loop.run_until_complete(
                create_tts_audio(
                    text,
                    output_path,
                    voice
                )
            )
        finally:
            loop.close()


# ============================================================
# 39. SCENE AUDIO GENERATION
# ============================================================

def generate_scene_audio(
    project_id,
    scene_number,
    voice=None
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = project.get("scenes", [])

    scene = next(
        (
            item for item in scenes
            if int(item["scene_number"]) == int(scene_number)
        ),
        None
    )

    if not scene:
        raise ValueError("Scene not found.")

    narration = scene.get("narration", "")

    if not narration:
        raise ValueError("Scene narration is empty.")

    selected_voice = voice or project.get(
        "voice",
        "Hindi Male"
    )

    root = create_project_folders(project_id)

    audio_folder = root / "audio"
    audio_folder.mkdir(exist_ok=True)

    filename = (
        f"scene_{int(scene_number):03d}_"
        f"{safe_filename(project_id[:8])}.mp3"
    )

    output_path = audio_folder / filename

    run_tts(
        narration,
        output_path,
        selected_voice
    )

    db = get_db()

    try:
        db.execute(
            """
            UPDATE scenes
            SET audio_file = ?, status = ?
            WHERE project_id = ? AND scene_number = ?
            """,
            (
                filename,
                "audio_ready",
                project_id,
                int(scene_number)
            )
        )

        db.commit()

    finally:
        db.close()

    save_asset(
        project_id,
        "scene_audio",
        filename,
        ""
    )

    log_activity(
        "scene_audio_generated",
        project_id,
        f"Scene {scene_number}"
    )

    return str(output_path)


# ============================================================
# 40. GENERATE ALL SCENE AUDIO
# ============================================================

def generate_all_scene_audio(
    project_id,
    voice=None
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = project.get("scenes", [])

    if not scenes:
        raise ValueError("No scenes found.")

    results = []

    for scene in scenes:
        try:
            path = generate_scene_audio(
                project_id,
                scene["scene_number"],
                voice
            )

            results.append({
                "scene": scene["scene_number"],
                "success": True,
                "file": Path(path).name
            })

        except Exception as error:
            logger.exception(
                "Scene audio generation failed."
            )

            results.append({
                "scene": scene["scene_number"],
                "success": False,
                "error": str(error)
            })

    successful = sum(
        1 for item in results
        if item["success"]
    )

    if successful:
        update_project_status(
            project_id,
            "audio_ready"
        )

    return {
        "total": len(results),
        "successful": successful,
        "failed": len(results) - successful,
        "results": results
    }


# ============================================================
# 41. COMBINED SCRIPT AUDIO
# ============================================================

def generate_combined_audio(
    project_id,
    voice=None
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = project.get("scenes", [])

    if not scenes:
        raise ValueError("No scenes available.")

    narration_parts = []

    for scene in scenes:
        narration = clean_text(
            scene.get("narration", ""),
            10000
        )

        if narration:
            narration_parts.append(narration)

    combined_text = "\n\n".join(
        narration_parts
    )

    if not combined_text:
        raise ValueError("No narration text found.")

    selected_voice = voice or project.get(
        "voice",
        "Hindi Male"
    )

    root = create_project_folders(project_id)

    output_path = (
        root / "audio" / "complete_voice.mp3"
    )

    run_tts(
        combined_text,
        output_path,
        selected_voice
    )

    save_asset(
        project_id,
        "combined_audio",
        output_path.name,
        ""
    )

    log_activity(
        "combined_audio_generated",
        project_id,
        output_path.name
    )

    return str(output_path)


# ============================================================
# 42. AUDIO FILE INFORMATION
# ============================================================

def get_audio_info(project_id):
    root = project_folder(project_id)
    audio_folder = root / "audio"

    if not audio_folder.exists():
        return []

    files = []

    for path in sorted(audio_folder.glob("*.mp3")):
        files.append({
            "name": path.name,
            "size": path.stat().st_size,
            "size_kb": round(
                path.stat().st_size / 1024,
                2
            )
        })

    return files


# ============================================================
# 43. AUDIO ZIP EXPORT
# ============================================================

def create_audio_zip(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    root = project_folder(project_id)
    audio_folder = root / "audio"

    if not audio_folder.exists():
        raise ValueError("Audio folder does not exist.")

    audio_files = list(
        audio_folder.glob("*.mp3")
    )

    if not audio_files:
        raise ValueError("No audio files available.")

    zip_path = (
        root / "exports" / "all_audio.zip"
    )

    zip_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with zipfile.ZipFile(
        zip_path,
        "w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        for audio_file in audio_files:
            archive.write(
                audio_file,
                arcname=audio_file.name
            )

    return str(zip_path)


# ============================================================
# 44. AUDIO CLEANUP
# ============================================================

def cleanup_audio(project_id):
    root = project_folder(project_id)
    audio_folder = root / "audio"

    if not audio_folder.exists():
        return 0

    removed = 0

    for path in audio_folder.glob("*.tmp"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            logger.warning(
                "Could not remove temporary audio file."
            )

    return removed


# ============================================================
# 45. AUDIO STATUS
# ============================================================

def audio_status(project_id):
    project = get_project(project_id)

    if not project:
        return {
            "success": False,
            "error": "Project not found."
        }

    scenes = project.get("scenes", [])

    completed = sum(
        1 for scene in scenes
        if scene.get("audio_file")
    )

    return {
        "success": True,
        "total_scenes": len(scenes),
        "audio_completed": completed,
        "audio_pending": len(scenes) - completed,
        "percentage": round(
            completed / len(scenes) * 100,
            2
        ) if scenes else 0
    }


# ============================================================
# 46. AUDIO ENGINE SUMMARY
# ============================================================

def audio_engine_summary():
    return {
        "tts_engine": VOICE_ENGINE_NAME,
        "available": EDGE_TTS_AVAILABLE,
        "voice_options": VOICE_OPTIONS,
        "scene_audio": True,
        "combined_audio": True,
        "audio_zip": True,
        "audio_status": True
    }


# ============================================================
# END OF PART 3
# NEXT: VIDEO UPLOAD + FFMPEG + EXPORT SYSTEM
# ============================================================

# ============================================================
# PART 4: VIDEO STUDIO, FFMPEG AND EXPORT SYSTEM
# ============================================================

# ============================================================
# 47. VIDEO ENGINE CONFIGURATION
# ============================================================

VIDEO_ENGINE = "FFmpeg"

VIDEO_WIDTH = 1280
VIDEO_HEIGHT = 720
VIDEO_FPS = 30
VIDEO_CODEC = "libx264"
VIDEO_AUDIO_CODEC = "aac"
VIDEO_PRESET = "veryfast"
VIDEO_CRF = 23


def ffmpeg_path():
    return shutil.which("ffmpeg")


def ffprobe_path():
    return shutil.which("ffprobe")


def video_engine_status():
    return {
        "engine": VIDEO_ENGINE,
        "ffmpeg_available": bool(ffmpeg_path()),
        "ffprobe_available": bool(ffprobe_path()),
        "video_width": VIDEO_WIDTH,
        "video_height": VIDEO_HEIGHT,
        "fps": VIDEO_FPS
    }


# ============================================================
# 48. VIDEO FILE VALIDATION
# ============================================================

def validate_video_file(filename):
    if not filename:
        return False

    return allowed_file(
        filename,
        ALLOWED_VIDEO_EXTENSIONS
    )


def validate_audio_file(filename):
    return allowed_file(
        filename,
        ALLOWED_AUDIO_EXTENSIONS
    )


def validate_image_file(filename):
    return allowed_file(
        filename,
        ALLOWED_IMAGE_EXTENSIONS
    )


def get_file_size(path):
    path = Path(path)

    if not path.exists():
        return 0

    return path.stat().st_size


def format_file_size(size):
    size = float(size)

    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.2f} {unit}"

        size /= 1024

    return f"{size:.2f} TB"


# ============================================================
# 49. VIDEO UPLOAD MANAGER
# ============================================================

def upload_video_file(project_id, file_storage):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    if not file_storage:
        raise ValueError("No video file selected.")

    original_name = clean_text(
        file_storage.filename,
        250
    )

    if not validate_video_file(original_name):
        raise ValueError(
            "Unsupported video format."
        )

    root = create_project_folders(project_id)
    video_folder = root / "videos"
    video_folder.mkdir(parents=True, exist_ok=True)

    extension = Path(original_name).suffix.lower()
    filename = f"{make_id()}{extension}"
    destination = video_folder / filename

    file_storage.save(str(destination))

    size = get_file_size(destination)

    if size == 0:
        destination.unlink(missing_ok=True)
        raise ValueError("Uploaded file is empty.")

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
                filename,
                original_name,
                "video",
                size,
                current_time()
            )
        )

        db.commit()

    except Exception:
        destination.unlink(missing_ok=True)
        db.rollback()
        raise

    finally:
        db.close()

    log_activity(
        "video_uploaded",
        project_id,
        filename
    )

    return {
        "filename": filename,
        "original_name": original_name,
        "size": size,
        "size_readable": format_file_size(size)
    }


# ============================================================
# 50. VIDEO CLIP LIST
# ============================================================

def list_video_clips(project_id):
    project = get_project(project_id)

    if not project:
        return []

    root = project_folder(project_id)
    video_folder = root / "videos"

    if not video_folder.exists():
        return []

    clips = []

    for path in sorted(video_folder.iterdir()):
        if path.is_file() and validate_video_file(path.name):
            clips.append({
                "filename": path.name,
                "size": path.stat().st_size,
                "size_readable": format_file_size(
                    path.stat().st_size
                )
            })

    return clips


# ============================================================
# 51. VIDEO CLIP DELETE
# ============================================================

def delete_video_clip(project_id, filename):
    project = get_project(project_id)

    if not project:
        return False

    filename = safe_filename(
        Path(filename).stem
    ) + Path(filename).suffix.lower()

    if not validate_video_file(filename):
        return False

    path = project_folder(project_id) / "videos" / filename

    if not path.exists():
        return False

    path.unlink()

    db = get_db()

    try:
        db.execute(
            """
            DELETE FROM uploads
            WHERE project_id = ?
            AND filename = ?
            """,
            (project_id, filename)
        )

        db.commit()

    finally:
        db.close()

    log_activity(
        "video_deleted",
        project_id,
        filename
    )

    return True


# ============================================================
# 52. VIDEO METADATA
# ============================================================

def get_video_metadata(path):
    path = Path(path)

    if not path.exists():
        raise ValueError("Video file not found.")

    probe = ffprobe_path()

    if not probe:
        return {
            "available": False,
            "filename": path.name,
            "size": get_file_size(path),
            "message": "FFprobe is not installed."
        }

    command = [
        probe,
        "-v", "error",
        "-show_entries",
        "format=duration,format_name,size",
        "-show_entries",
        "stream=codec_name,width,height,r_frame_rate",
        "-of", "json",
        str(path)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=60
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Unable to read video information."
        )

    metadata = json.loads(result.stdout)

    return {
        "available": True,
        "filename": path.name,
        "metadata": metadata
    }


# ============================================================
# 53. VIDEO DURATION
# ============================================================

def get_video_duration(path):
    try:
        data = get_video_metadata(path)

        if not data.get("available"):
            return None

        duration = data.get(
            "metadata", {}
        ).get("format", {}).get("duration")

        return float(duration) if duration else None

    except Exception:
        logger.exception(
            "Video duration detection failed."
        )
        return None


# ============================================================
# 54. FFMPEG COMMAND RUNNER
# ============================================================

def run_ffmpeg(command, timeout=1800):
    executable = ffmpeg_path()

    if not executable:
        raise RuntimeError(
            "FFmpeg is not installed on the server."
        )

    command = list(command)

    command[0] = executable

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout
    )

    if result.returncode != 0:
        logger.error(
            "FFmpeg error: %s",
            result.stderr[-3000:]
        )

        raise RuntimeError(
            "FFmpeg processing failed. "
            "Check the video format and server logs."
        )

    return result


# ============================================================
# 55. VIDEO NORMALIZATION
# ============================================================

def normalize_video(
    input_path,
    output_path,
    width=VIDEO_WIDTH,
    height=VIDEO_HEIGHT,
    fps=VIDEO_FPS
):
    input_path = Path(input_path)
    output_path = Path(output_path)

    if not input_path.exists():
        raise ValueError("Input video not found.")

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    command = [
        "ffmpeg",
        "-y",
        "-i", str(input_path),
        "-map", "0:v:0",
        "-an",
        "-vf",
        (
            f"scale={width}:{height}:"
            "force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1"
        ),
        "-r", str(fps),
        "-c:v", VIDEO_CODEC,
        "-preset", VIDEO_PRESET,
        "-crf", str(VIDEO_CRF),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_path)
    ]

    run_ffmpeg(command)

    if not output_path.exists():
        raise RuntimeError(
            "Normalized video was not created."
        )

    return str(output_path)


# ============================================================
# 56. VIDEO CONCATENATION
# ============================================================

def merge_video_clips(
    project_id,
    filenames=None
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    executable = ffmpeg_path()

    if not executable:
        raise RuntimeError(
            "FFmpeg is missing. Install it on Render."
        )

    root = project_folder(project_id)
    video_folder = root / "videos"
    export_folder = root / "exports"
    temp_folder = export_folder / "normalized"

    export_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    if filenames:
        selected = []

        for name in filenames:
            safe_name = (
                safe_filename(Path(name).stem)
                + Path(name).suffix.lower()
            )

            if not validate_video_file(safe_name):
                raise ValueError("Invalid video filename.")

            path = video_folder / safe_name

            if path.exists():
                selected.append(path)

    else:
        selected = sorted(
            path for path in video_folder.iterdir()
            if path.is_file()
            and validate_video_file(path.name)
        )

    if not selected:
        raise ValueError(
            "Upload at least one video clip first."
        )

    temp_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    normalized_files = []

    for index, source in enumerate(selected, start=1):
        target = (
            temp_folder /
            f"clip_{index:04d}.mp4"
        )

        normalize_video(
            source,
            target
        )

        normalized_files.append(target)

    concat_file = export_folder / "concat_list.txt"

    with concat_file.open(
        "w",
        encoding="utf-8"
    ) as handle:

        for path in normalized_files:
            safe_path = str(path.resolve()).replace(
                "'", "'\\''"
            )

            handle.write(
                f"file '{safe_path}'\n"
            )

    output_path = (
        export_folder / "final_video.mp4"
    )

    command = [
        "ffmpeg",
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-an",
        "-c:v", VIDEO_CODEC,
        "-preset", VIDEO_PRESET,
        "-crf", str(VIDEO_CRF),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_path)
    ]

    run_ffmpeg(command)

    if not output_path.exists():
        raise RuntimeError(
            "Final video export failed."
        )

    update_project_status(
        project_id,
        "merged"
    )

    save_asset(
        project_id,
        "final_video",
        output_path.name,
        ""
    )

    log_activity(
        "video_merged",
        project_id,
        output_path.name
    )

    return {
        "filename": output_path.name,
        "path": str(output_path),
        "size": get_file_size(output_path),
        "size_readable": format_file_size(
            get_file_size(output_path)
        )
    }


# ============================================================
# 57. SUBTITLE TIME FORMAT
# ============================================================

def srt_timestamp(seconds):
    seconds = max(0, float(seconds))

    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    whole_seconds = int(seconds % 60)
    milliseconds = int(
        (seconds - int(seconds)) * 1000
    )

    return (
        f"{hours:02d}:"
        f"{minutes:02d}:"
        f"{whole_seconds:02d},"
        f"{milliseconds:03d}"
    )


# ============================================================
# 58. SRT SUBTITLE GENERATOR
# ============================================================

def generate_srt_content(scenes):
    entries = []
    current_time_seconds = 0

    for index, scene in enumerate(scenes, start=1):
        narration = clean_text(
            scene.get("narration", ""),
            5000
        )

        duration = max(
            1,
            int(scene.get("duration", 10))
        )

        if not narration:
            current_time_seconds += duration
            continue

        start = current_time_seconds
        end = current_time_seconds + duration

        entries.append(
            f"{index}\n"
            f"{srt_timestamp(start)} --> "
            f"{srt_timestamp(end)}\n"
            f"{narration}\n"
        )

        current_time_seconds = end

    return "\n".join(entries)


def export_project_subtitles(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = project.get("scenes", [])

    if not scenes:
        raise ValueError("No scenes available.")

    content = generate_srt_content(scenes)

    root = create_project_folders(project_id)
    export_folder = root / "exports"

    output_path = (
        export_folder / "subtitles.srt"
    )

    output_path.write_text(
        content,
        encoding="utf-8"
    )

    save_asset(
        project_id,
        "subtitle",
        output_path.name,
        ""
    )

    return str(output_path)


# ============================================================
# 59. PROJECT STORAGE INFORMATION
# ============================================================

def project_storage_info(project_id):
    root = project_folder(project_id)

    if not root.exists():
        return {
            "exists": False,
            "size": 0,
            "files": 0
        }

    total_size = 0
    file_count = 0

    for path in root.rglob("*"):
        if path.is_file():
            total_size += path.stat().st_size
            file_count += 1

    return {
        "exists": True,
        "size": total_size,
        "size_readable": format_file_size(total_size),
        "files": file_count
    }


# ============================================================
# 60. PROJECT BACKUP ZIP
# ============================================================

def create_project_backup(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    root = project_folder(project_id)
    backup_folder = root / "backups"

    backup_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    filename = (
        "project_backup_"
        + datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        + ".zip"
    )

    output_path = backup_folder / filename

    with zipfile.ZipFile(
        output_path,
        "w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        for path in root.rglob("*"):
            if not path.is_file():
                continue

            if backup_folder in path.parents:
                continue

            archive.write(
                path,
                arcname=str(path.relative_to(root))
            )

        archive.writestr(
            "project_info.json",
            json_dump(project)
        )

    log_activity(
        "project_backup_created",
        project_id,
        filename
    )

    return str(output_path)


# ============================================================
# 61. EXPORT HISTORY
# ============================================================

def get_export_history(project_id):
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

        return [
            dict(row)
            for row in rows
        ]

    finally:
        db.close()


# ============================================================
# 62. VIDEO STUDIO SUMMARY
# ============================================================

def video_studio_summary(project_id):
    return {
        "engine": video_engine_status(),
        "clips": list_video_clips(project_id),
        "storage": project_storage_info(project_id),
        "exports": get_export_history(project_id)
    }


# ============================================================
# 63. FUTURE FEATURE REGISTRY
# ============================================================

# These are extension points and roadmap entries.
# They are NOT active integrations until implemented.

FUTURE_FEATURES = {
    "ai_video_generation": {
        "status": "requires_external_provider",
        "description": "AI-generated video clips"
    },
    "ai_image_generation": {
        "status": "requires_external_provider",
        "description": "AI-generated images"
    },
    "youtube_upload": {
        "status": "requires_google_oauth",
        "description": "Upload videos to YouTube"
    },
    "youtube_analytics": {
        "status": "requires_youtube_api",
        "description": "Channel and video analytics"
    },
    "automatic_captions": {
        "status": "planned",
        "description": "Speech recognition subtitles"
    },
    "translation": {
        "status": "planned",
        "description": "Multi-language translation"
    },
    "background_removal": {
        "status": "planned",
        "description": "Image background removal"
    },
    "video_scheduling": {
        "status": "requires_youtube_api",
        "description": "Schedule video publication"
    },
    "cloud_storage": {
        "status": "requires_storage_provider",
        "description": "Remote media storage"
    },
    "team_workspace": {
        "status": "planned",
        "description": "Multiple creator workspaces"
    },
    "podcast_creator": {
        "status": "planned",
        "description": "Podcast script and audio workflow"
    },
    "thumbnail_editor": {
        "status": "planned",
        "description": "Thumbnail composition tools"
    },
    "video_transitions": {
        "status": "planned",
        "description": "Video transition effects"
    },
    "video_watermark": {
        "status": "planned",
        "description": "Add creator watermark"
    },
    "batch_export": {
        "status": "planned",
        "description": "Export multiple projects"
    }
}


def get_future_features():
    return FUTURE_FEATURES


# ============================================================
# 64. VIDEO STUDIO FEATURE SUMMARY
# ============================================================

def video_feature_summary():
    return {
        "video_upload": True,
        "multiple_clip_manager": True,
        "video_metadata": True,
        "video_normalization": True,
        "ffmpeg_merge": bool(ffmpeg_path()),
        "mp4_export": True,
        "srt_subtitles": True,
        "project_backup": True,
        "storage_report": True,
        "export_history": True,
        "future_features": len(FUTURE_FEATURES)
    }


# ============================================================
# END OF PART 4
# NEXT: DASHBOARD + API ROUTES + FINAL APP RUN
# ============================================================
# ============================================================
# PART 5: DASHBOARD, API ROUTES AND FINAL APP RUN
# ============================================================

import inspect


# ============================================================
# 65. API RESPONSE HELPERS
# ============================================================

def api_success(data=None, message="Success"):
    return jsonify({
        "success": True,
        "message": message,
        "data": data
    })


def api_error(message, status=400):
    return jsonify({
        "success": False,
        "error": str(message)
    }), status


def get_request_data():
    return request.get_json(silent=True) or {}


def get_project_or_error(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    return project


def smart_call(function, values):
    """
    Calls an existing helper using only supported parameters.
    This helps connect helpers with different parameter names.
    """
    signature = inspect.signature(function)
    kwargs = {}
    positional = []

    aliases = {
        "project_name": "name",
        "title": "name",
        "video_topic": "topic",
        "video_title": "topic",
        "duration_minutes": "duration",
        "video_duration": "duration",
        "voice_name": "voice",
        "voice_id": "voice",
        "lang": "language",
        "scene_count": "count",
        "number_of_scenes": "count",
        "channel": "channel_name"
    }

    for parameter in signature.parameters.values():

        if parameter.kind == inspect.Parameter.VAR_POSITIONAL:
            continue

        if parameter.kind == inspect.Parameter.VAR_KEYWORD:
            continue

        key = parameter.name

        if key not in values:
            key = aliases.get(parameter.name, parameter.name)

        if key in values:
            value = values[key]

            if parameter.kind == inspect.Parameter.POSITIONAL_ONLY:
                positional.append(value)
            else:
                kwargs[parameter.name] = value

        elif parameter.default is inspect.Parameter.empty:
            raise ValueError(
                "Missing required input: " + parameter.name
            )

    return function(*positional, **kwargs)


def json_safe(value):
    if isinstance(value, Path):
        return str(value)

    if isinstance(value, dict):
        return {
            str(key): json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]

    return value


# ============================================================
# 66. MOBILE DASHBOARD
# ============================================================

DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport"
content="width=device-width, initial-scale=1.0">

<title>YouTube AI Studio PRO</title>

<style>
* {
    box-sizing: border-box;
}

body {
    margin: 0;
    background: #101522;
    color: #f5f7ff;
    font-family: Arial, sans-serif;
}

header {
    padding: 18px;
    background: #182238;
    border-bottom: 1px solid #293650;
}

header h1 {
    margin: 0;
    font-size: 23px;
}

header p {
    color: #aebbd1;
    margin-bottom: 0;
}

.container {
    width: 100%;
    max-width: 1050px;
    margin: auto;
    padding: 15px;
}

.card {
    background: #19243a;
    border: 1px solid #2c3a55;
    border-radius: 13px;
    padding: 16px;
    margin-bottom: 15px;
}

.card h2 {
    font-size: 18px;
    margin-top: 0;
}

input, select, textarea {
    width: 100%;
    padding: 12px;
    margin: 7px 0 13px;
    border-radius: 8px;
    border: 1px solid #41516e;
    background: #101a2d;
    color: white;
    font-size: 15px;
}

textarea {
    min-height: 100px;
    resize: vertical;
}

button {
    padding: 12px 16px;
    border: 0;
    border-radius: 8px;
    background: #477cff;
    color: white;
    font-size: 14px;
    font-weight: bold;
    margin: 4px 3px 4px 0;
    cursor: pointer;
}

button.secondary {
    background: #35435e;
}

button.danger {
    background: #b83b4a;
}

button:disabled {
    opacity: 0.5;
}

.status {
    padding: 12px;
    background: #101a2d;
    border-radius: 8px;
    margin: 10px 0;
    overflow-wrap: anywhere;
}

.small {
    color: #aebbd1;
    font-size: 13px;
}

.grid {
    display: grid;
    grid-template-columns: repeat(
        auto-fit,
        minmax(140px, 1fr)
    );
    gap: 10px;
}

.stat {
    background: #202e48;
    padding: 14px;
    border-radius: 10px;
}

.stat strong {
    display: block;
    font-size: 21px;
    margin-bottom: 5px;
}

#output {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

@media (max-width: 480px) {
    header h1 {
        font-size: 20px;
    }

    .container {
        padding: 10px;
    }

    .card {
        padding: 13px;
    }

    button {
        width: 100%;
        margin: 5px 0;
    }
}
</style>
</head>

<body>

<header>
    <h1>🎬 YouTube AI Studio PRO</h1>
    <p>All-in-One Creator Dashboard</p>
</header>

<div class="container">

    <div class="card">
        <h2>📊 Studio Status</h2>

        <div class="grid">
            <div class="stat">
                <strong id="serverStatus">...</strong>
                <span class="small">Server</span>
            </div>

            <div class="stat">
                <strong id="ffmpegStatus">...</strong>
                <span class="small">FFmpeg</span>
            </div>

            <div class="stat">
                <strong id="projectCount">...</strong>
                <span class="small">Projects</span>
            </div>
        </div>
    </div>

    <div class="card">
        <h2>📝 Create New Project</h2>

        <label>Project Name</label>
        <input id="projectName"
        placeholder="My YouTube Project">

        <label>Video Topic</label>
        <textarea id="topic"
        placeholder="Enter your video topic"></textarea>

        <label>Language</label>
        <select id="language">
            <option>Hindi</option>
            <option>English</option>
        </select>

        <label>Duration</label>
        <select id="duration">
            <option value="1">1 Minute</option>
            <option value="3">3 Minutes</option>
            <option value="5">5 Minutes</option>
            <option value="10">10 Minutes</option>
        </select>

        <label>Voice</label>
        <select id="voice">
            <option value="hi-IN-SwaraNeural">
                Hindi Female
            </option>
            <option value="hi-IN-MadhurNeural">
                Hindi Male
            </option>
            <option value="en-US-JennyNeural">
                English Female
            </option>
            <option value="en-US-GuyNeural">
                English Male
            </option>
        </select>

        <button onclick="createProject()">
            Create Project
        </button>
    </div>

    <div class="card">
        <h2>📁 My Projects</h2>

        <button class="secondary"
        onclick="loadProjects()">
            Refresh Projects
        </button>

        <div id="projects"></div>
    </div>

    <div class="card">
        <h2>🛠️ Selected Project</h2>

        <div id="selectedProject" class="status">
            No project selected.
        </div>

        <button onclick="generateScenes()">
            Generate Scenes
        </button>

        <button onclick="generateAudio()">
            Generate All Audio
        </button>

        <button onclick="mergeVideos()">
            Merge Video Clips
        </button>

        <button onclick="downloadSubtitles()">
            Create Subtitles
        </button>

        <button onclick="downloadBackup()">
            Create Project Backup
        </button>

        <button class="secondary"
        onclick="loadSelectedProject()">
            Refresh Project
        </button>
    </div>

    <div class="card">
        <h2>🎥 Upload Video Clip</h2>

        <input type="file"
        id="videoFile"
        accept="video/*">

        <button onclick="uploadVideo()">
            Upload Video
        </button>

        <div id="clipList"></div>
    </div>

    <div class="card">
        <h2>📦 Creator Tools</h2>

        <button onclick="runTool('seo')">
            SEO Package
        </button>

        <button onclick="runTool('shorts')">
            Shorts Script
        </button>

        <button onclick="runTool('thumbnail')">
            Thumbnail Prompt
        </button>

        <button onclick="runTool('calendar')">
            Content Calendar
        </button>

        <button onclick="runTool('village')">
            Village Story
        </button>

        <button onclick="runTool('assistant')">
            Creator Assistant
        </button>
    </div>

    <div class="card">
        <h2>📋 Output</h2>
        <div id="output" class="status">
            Ready.
        </div>
    </div>

    <p class="small">
        Note: External AI video generation and direct
        YouTube publishing need separate provider/API
        connections. FFmpeg must be installed on the server.
    </p>

</div>

<script>
let currentProjectId = null;

function showOutput(value) {
    const output = document.getElementById("output");

    if (typeof value === "string") {
        output.textContent = value;
    } else {
        output.textContent = JSON.stringify(
            value, null, 2
        );
    }
}

async function api(url, options = {}) {
    const response = await fetch(url, options);

    let result;

    try {
        result = await response.json();
    } catch (error) {
        throw new Error("Server returned an invalid response.");
    }

    if (!response.ok || result.success === false) {
        throw new Error(
            result.error || "Request failed."
        );
    }

    return result;
}

async function loadStatus() {
    try {
        const result = await api("/health");

        document.getElementById("serverStatus")
            .textContent = "Online";

        document.getElementById("ffmpegStatus")
            .textContent = result.data.ffmpeg ? "Ready" : "Missing";

        document.getElementById("projectCount")
            .textContent = result.data.projects;
    } catch (error) {
        document.getElementById("serverStatus")
            .textContent = "Error";
    }
}

async function createProject() {
    try {
        const data = {
            name: document.getElementById("projectName").value,
            topic: document.getElementById("topic").value,
            language: document.getElementById("language").value,
            duration: document.getElementById("duration").value,
            voice: document.getElementById("voice").value
        };

        const result = await api("/api/projects", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(data)
        });

        currentProjectId = result.data.id;

        showOutput(result);

        await loadProjects();
        await loadSelectedProject();

    } catch (error) {
        showOutput(error.message);
    }
}

async function loadProjects() {
    try {
        const result = await api("/api/projects");
        const container = document.getElementById("projects");

        container.textContent = "";

        result.data.forEach(project => {
            const item = document.createElement("div");
            item.className = "status";

            const title = document.createElement("strong");
            title.textContent = project.name || project.topic || "Project";

            const selectButton = document.createElement("button");
            selectButton.textContent = "Open";
            selectButton.onclick = () => {
                currentProjectId = project.id;
                loadSelectedProject();
            };

            item.appendChild(title);
            item.appendChild(selectButton);
            container.appendChild(item);
        });

        document.getElementById("projectCount")
            .textContent = result.data.length;

    } catch (error) {
        showOutput(error.message);
    }
}

async function loadSelectedProject() {
    if (!currentProjectId) {
        showOutput("Select a project first.");
        return;
    }

    try {
        const result = await api(
            "/api/project/" + encodeURIComponent(currentProjectId)
        );

        document.getElementById("selectedProject")
            .textContent = JSON.stringify(result.data, null, 2);

        await loadClips();

    } catch (error) {
        showOutput(error.message);
    }
}

async function generateScenes() {
    if (!currentProjectId) {
        showOutput("Select a project first.");
        return;
    }

    try {
        const result = await api(
            "/api/project/" + currentProjectId + "/scenes",
            {method: "POST"}
        );

        showOutput(result);
        await loadSelectedProject();

    } catch (error) {
        showOutput(error.message);
    }
}

async function generateAudio() {
    if (!currentProjectId) {
        showOutput("Select a project first.");
        return;
    }

    try {
        const result = await api(
            "/api/project/" + currentProjectId + "/audio/all",
            {method: "POST"}
        );

        showOutput(result);

    } catch (error) {
        showOutput(error.message);
    }
}

async function uploadVideo() {
    if (!currentProjectId) {
        showOutput("Select a project first.");
        return;
    }

    const file = document.getElementById("videoFile").files[0];

    if (!file) {
        showOutput("Choose a video file first.");
        return;
    }

    const form = new FormData();
    form.append("file", file);

    try {
        const result = await api(
            "/api/project/" + currentProjectId + "/upload",
            {
                method: "POST",
                body: form
            }
        );

        showOutput(result);
        await loadClips();

    } catch (error) {
        showOutput(error.message);
    }
}

async function loadClips() {
    if (!currentProjectId) return;

    try {
        const result = await api(
            "/api/project/" + currentProjectId + "/clips"
        );

        const container = document.getElementById("clipList");
        container.textContent = "";

        result.data.forEach(clip => {
            const item = document.createElement("div");
            item.className = "status";
            item.textContent =
                clip.filename + " - " + clip.size_readable;

            container.appendChild(item);
        });

    } catch (error) {
        showOutput(error.message);
    }
}

async function mergeVideos() {
    if (!currentProjectId) {
        showOutput("Select a project first.");
        return;
    }

    try {
        const result = await api(
            "/api/project/" + currentProjectId + "/merge",
            {method: "POST"}
        );

        showOutput(result);

    } catch (error) {
        showOutput(error.message);
    }
}

async function downloadSubtitles() {
    if (!currentProjectId) {
        showOutput("Select a project first.");
        return;
    }

    try {
        const result = await api(
            "/api/project/" + currentProjectId + "/subtitles",
            {method: "POST"}
        );

        window.location.href = result.data.download_url;

    } catch (error) {
        showOutput(error.message);
    }
}

async function downloadBackup() {
    if (!currentProjectId) {
        showOutput("Select a project first.");
        return;
    }

    try {
        const result = await api(
            "/api/project/" + currentProjectId + "/backup"
        );

        window.location.href = result.data.download_url;

    } catch (error) {
        showOutput(error.message);
    }
}

async function runTool(tool) {
    const topic = document.getElementById("topic").value;

    try {
        const result = await api(
            "/api/tools/" + tool,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({topic: topic})
            }
        );

        showOutput(result.data);

    } catch (error) {
        showOutput(error.message);
    }
}

loadStatus();
loadProjects();
</script>

</body>
</html>
"""


# ============================================================
# 67. MAIN DASHBOARD ROUTE
# ============================================================

@app.route("/", methods=["GET"])
def dashboard():
    return render_template_string(DASHBOARD_HTML)


# ============================================================
# 68. HEALTH CHECK
# ============================================================

@app.route("/health", methods=["GET"])
def health_check():
    try:
        db = get_db()

        try:
            row = db.execute(
                "SELECT COUNT(*) AS total FROM projects"
            ).fetchone()

            project_count = row["total"]

        finally:
            db.close()

        return api_success({
            "status": "online",
            "projects": project_count,
            "ffmpeg": bool(ffmpeg_path()),
            "ffprobe": bool(ffprobe_path()),
            "tts": EDGE_TTS_AVAILABLE
        }, "Server is running.")

    except Exception as error:
        logger.exception("Health check failed.")
        return api_error(str(error), 500)


# ============================================================
# 69. CREATE AND LIST PROJECTS
# ============================================================

@app.route("/api/projects", methods=["GET", "POST"])
def projects_api():

    if request.method == "GET":
        try:
            projects = list_projects()
            return api_success(json_safe(projects))

        except Exception as error:
            logger.exception("Project list failed.")
            return api_error(str(error), 500)

    data = get_request_data()

    name = clean_text(
        data.get("name") or "New YouTube Project",
        150
    )

    topic = clean_text(
        data.get("topic", ""),
        2000
    )

    language = clean_text(
        data.get("language", "Hindi"),
        40
    )

    duration = data.get("duration", "1")
    voice = clean_text(
        data.get("voice", "hi-IN-SwaraNeural"),
        100
    )

    if not topic:
        return api_error("Please enter a video topic.")

    try:
        project = smart_call(
            create_project,
            {
                "name": name,
                "topic": topic,
                "language": language,
                "duration": duration,
                "voice": voice
            }
        )

        return api_success(
            json_safe(project),
            "Project created successfully."
        )

    except Exception as error:
        logger.exception("Project creation failed.")
        return api_error(str(error), 500)


# ============================================================
# 70. SINGLE PROJECT DETAILS
# ============================================================

@app.route(
    "/api/project/<project_id>",
    methods=["GET", "DELETE"]
)
def single_project_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return api_error("Project not found.", 404)

        if request.method == "GET":
            return api_success(json_safe(project))

        deleted = delete_project(project_id)

        if not deleted:
            return api_error("Unable to delete project.")

        return api_success(
            {"project_id": project_id},
            "Project deleted."
        )

    except Exception as error:
        logger.exception("Project operation failed.")
        return api_error(str(error), 500)


# ============================================================
# 71. GENERATE AND SAVE PROJECT SCENES
# ============================================================

@app.route(
    "/api/project/<project_id>/scenes",
    methods=["GET", "POST"]
)
def project_scenes_api(project_id):

    try:
        project = get_project_or_error(project_id)

        if request.method == "GET":
            return api_success(
                json_safe(project.get("scenes", []))
            )

        topic = project.get("topic", "")
        language = project.get("language", "Hindi")
        duration = project.get("duration", "1")

        scenes = smart_call(
            generate_duration_scenes,
            {
                "topic": topic,
                "language": language,
                "duration": duration
            }
        )

        if not isinstance(scenes, list) or not scenes:
            return api_error("Scene generator returned no scenes.")

        save_scenes(project_id, scenes)

        updated_project = get_project(project_id)

        return api_success(
            json_safe(updated_project.get("scenes", [])),
            "Scenes generated and saved."
        )

    except Exception as error:
        logger.exception("Scene generation failed.")
        return api_error(str(error), 500)


# ============================================================
# 72. GENERATE ONE SCENE AUDIO
# ============================================================

@app.route(
    "/api/project/<project_id>/audio/<int:scene_number>",
    methods=["POST"]
)
def one_scene_audio_api(project_id, scene_number):

    try:
        get_project_or_error(project_id)

        result = generate_scene_audio(
            project_id,
            scene_number
        )

        return api_success(
            json_safe(result),
            "Scene audio generated."
        )

    except Exception as error:
        logger.exception("Single scene audio failed.")
        return api_error(str(error), 500)


# ============================================================
# 73. GENERATE ALL SCENE AUDIO
# ============================================================

@app.route(
    "/api/project/<project_id>/audio/all",
    methods=["POST"]
)
def all_audio_api(project_id):

    try:
        get_project_or_error(project_id)

        result = generate_all_scene_audio(project_id)

        return api_success(
            json_safe(result),
            "Audio generation finished."
        )

    except Exception as error:
        logger.exception("All audio generation failed.")
        return api_error(str(error), 500)


# ============================================================
# 74. GENERATE COMBINED AUDIO
# ============================================================

@app.route(
    "/api/project/<project_id>/audio/combined",
    methods=["POST"]
)
def combined_audio_api(project_id):

    try:
        get_project_or_error(project_id)

        result = generate_combined_audio(project_id)

        return api_success(
            json_safe(result),
            "Combined audio created."
        )

    except Exception as error:
        logger.exception("Combined audio failed.")
        return api_error(str(error), 500)


# ============================================================
# 75. DOWNLOAD AUDIO ZIP
# ============================================================

@app.route(
    "/api/project/<project_id>/audio.zip",
    methods=["GET"]
)
def audio_zip_api(project_id):

    try:
        get_project_or_error(project_id)

        result = create_audio_zip(project_id)

        if isinstance(result, (str, Path)):
            return send_file(
                str(result),
                as_attachment=True,
                download_name="project_audio.zip"
            )

        return send_file(
            result,
            as_attachment=True,
            download_name="project_audio.zip",
            mimetype="application/zip"
        )

    except Exception as error:
        logger.exception("Audio ZIP failed.")
        return api_error(str(error), 500)


# ============================================================
# 76. UPLOAD VIDEO
# ============================================================

@app.route(
    "/api/project/<project_id>/upload",
    methods=["POST"]
)
def upload_video_api(project_id):

    try:
        get_project_or_error(project_id)

        uploaded_file = request.files.get("file")

        if not uploaded_file:
            return api_error("Select a video file.")

        result = upload_video_file(
            project_id,
            uploaded_file
        )

        return api_success(
            json_safe(result),
            "Video uploaded."
        )

    except Exception as error:
        logger.exception("Video upload failed.")
        return api_error(str(error), 500)


# ============================================================
# 77. LIST VIDEO CLIPS
# ============================================================

@app.route(
    "/api/project/<project_id>/clips",
    methods=["GET"]
)
def project_clips_api(project_id):

    try:
        get_project_or_error(project_id)

        clips = list_video_clips(project_id)

        return api_success(json_safe(clips))

    except Exception as error:
        logger.exception("Clip listing failed.")
        return api_error(str(error), 500)


# ============================================================
# 78. DELETE VIDEO CLIP
# ============================================================

@app.route(
    "/api/project/<project_id>/clips/<filename>",
    methods=["DELETE"]
)
def delete_clip_api(project_id, filename):

    try:
        get_project_or_error(project_id)

        result = delete_video_clip(
            project_id,
            filename
        )

        if not result:
            return api_error("Clip not found.", 404)

        return api_success(
            {"filename": filename},
            "Clip deleted."
        )

    except Exception as error:
        logger.exception("Clip deletion failed.")
        return api_error(str(error), 500)


# ============================================================
# 79. MERGE VIDEO CLIPS
# ============================================================

@app.route(
    "/api/project/<project_id>/merge",
    methods=["POST"]
)
def merge_video_api(project_id):

    try:
        get_project_or_error(project_id)

        data = get_request_data()
        filenames = data.get("filenames")

        result = merge_video_clips(
            project_id,
            filenames
        )

        result["download_url"] = (
            "/api/project/"
            + project_id
            + "/download/"
            + result["filename"]
        )

        return api_success(
            json_safe(result),
            "Video merge completed."
        )

    except Exception as error:
        logger.exception("Video merge failed.")
        return api_error(str(error), 500)


# ============================================================
# 80. DOWNLOAD PROJECT EXPORTS
# ============================================================

@app.route(
    "/api/project/<project_id>/download/<filename>",
    methods=["GET"]
)
def download_project_file(project_id, filename):

    try:
        get_project_or_error(project_id)

        safe_name = safe_filename(
            Path(filename).stem
        ) + Path(filename).suffix.lower()

        if safe_name != filename:
            return api_error("Invalid filename.", 400)

        allowed_names = {
            "final_video.mp4",
            "subtitles.srt"
        }

        if filename not in allowed_names:
            return api_error("File is not available.", 404)

        path = project_folder(project_id) / "exports" / filename

        if not path.exists() or not path.is_file():
            return api_error("Export file not found.", 404)

        return send_file(
            str(path),
            as_attachment=True,
            download_name=filename
        )

    except Exception as error:
        logger.exception("File download failed.")
        return api_error(str(error), 500)


# ============================================================
# 81. GENERATE SUBTITLES
# ============================================================

@app.route(
    "/api/project/<project_id>/subtitles",
    methods=["GET", "POST"]
)
def project_subtitles_api(project_id):

    try:
        get_project_or_error(project_id)

        path = export_project_subtitles(project_id)

        if request.method == "GET":
            return send_file(
                path,
                as_attachment=True,
                download_name="subtitles.srt"
            )

        return api_success({
            "filename": "subtitles.srt",
            "download_url": (
                "/api/project/"
                + project_id
                + "/download/subtitles.srt"
            )
        }, "Subtitles generated.")

    except Exception as error:
        logger.exception("Subtitle export failed.")
        return api_error(str(error), 500)


# ============================================================
# 82. CREATE PROJECT BACKUP
# ============================================================

@app.route(
    "/api/project/<project_id>/backup",
    methods=["GET", "POST"]
)
def project_backup_api(project_id):

    try:
        get_project_or_error(project_id)

        path = create_project_backup(project_id)

        return send_file(
            path,
            as_attachment=True,
            download_name=Path(path).name
        )

    except Exception as error:
        logger.exception("Project backup failed.")
        return api_error(str(error), 500)


# ============================================================
# 83. EXPORT HISTORY
# ============================================================

@app.route(
    "/api/project/<project_id>/exports",
    methods=["GET"]
)
def project_exports_api(project_id):

    try:
        get_project_or_error(project_id)

        result = get_export_history(project_id)

        return api_success(json_safe(result))

    except Exception as error:
        logger.exception("Export history failed.")
        return api_error(str(error), 500)


# ============================================================
# 84. VIDEO STUDIO SUMMARY
# ============================================================

@app.route(
    "/api/project/<project_id>/studio",
    methods=["GET"]
)
def project_studio_api(project_id):

    try:
        get_project_or_error(project_id)

        result = video_studio_summary(project_id)

        return api_success(json_safe(result))

    except Exception as error:
        logger.exception("Studio summary failed.")
        return api_error(str(error), 500)


# ============================================================
# 85. FUTURE FEATURE LIST
# ============================================================

@app.route(
    "/api/future-features",
    methods=["GET"]
)
def future_features_api():

    return api_success(
        get_future_features()
    )


# ============================================================
# 86. FEATURE SUMMARY
# ============================================================

@app.route(
    "/api/features",
    methods=["GET"]
)
def features_api():

    return api_success({
        "creator_tools": creator_tools_summary(),
        "audio": audio_engine_summary(),
        "video": video_feature_summary(),
        "future": get_future_features()
    })


# ============================================================
# 87. CREATOR TOOL ROUTES
# ============================================================

@app.route(
    "/api/tools/<tool_name>",
    methods=["POST"]
)
def creator_tools_api(tool_name):

    data = get_request_data()

    topic = clean_text(
        data.get("topic", ""),
        2000
    )

    language = clean_text(
        data.get("language", "Hindi"),
        40
    )

    channel_name = clean_text(
        data.get("channel_name", ""),
        150
    )

    if not topic:
        return api_error("Enter a topic first.")

    tools_map = {
        "seo": generate_seo_package,
        "shorts": generate_shorts_script,
        "thumbnail": generate_thumbnail_prompt,
        "images": generate_image_prompt,
        "calendar": generate_content_calendar,
        "village": generate_village_story,
        "assistant": creator_assistant
    }

    function = tools_map.get(tool_name)

    if not function:
        return api_error("Unknown creator tool.", 404)

    try:
        result = smart_call(
            function,
            {
                "topic": topic,
                "language": language,
                "channel_name": channel_name,
                "name": channel_name
            }
        )

        return api_success(
            json_safe(result),
            "Creator tool completed."
        )

    except Exception as error:
        logger.exception("Creator tool failed.")
        return api_error(str(error), 500)


# ============================================================
# 88. PROJECT STORAGE REPORT
# ============================================================

@app.route(
    "/api/project/<project_id>/storage",
    methods=["GET"]
)
def project_storage_api(project_id):

    try:
        get_project_or_error(project_id)

        return api_success(
            project_storage_info(project_id)
        )

    except Exception as error:
        logger.exception("Storage report failed.")
        return api_error(str(error), 500)


# ============================================================
# 89. GLOBAL ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def page_not_found(error):
    if request.path.startswith("/api/"):
        return api_error("API route not found.", 404)

    return "Page not found.", 404


@app.errorhandler(413)
def upload_too_large(error):
    return api_error(
        "Uploaded file is too large.",
        413
    )


@app.errorhandler(500)
def internal_server_error(error):
    logger.exception("Internal server error.")

    if request.path.startswith("/api/"):
        return api_error(
            "Internal server error.",
            500
        )

    return "Internal server error.", 500


# ============================================================
# 90. FINAL APPLICATION START
# ============================================================

# ============================================================
# PART 6: SYSTEM DIAGNOSTICS, SECURITY AND DEPLOYMENT CHECKS
# ============================================================

import sys
import platform
import importlib.util


# ============================================================
# 91. SERVER CONFIGURATION
# ============================================================

APP_VERSION = "6.0.0"

APP_CONFIG = {
    "name": "YouTube AI Studio PRO",
    "version": APP_VERSION,
    "environment": (
        "Render"
        if os.environ.get("RENDER")
        else "Standard Python"
    ),
    "debug": False,
    "upload_limit_mb": 500
}

app.config["MAX_CONTENT_LENGTH"] = (
    APP_CONFIG["upload_limit_mb"] * 1024 * 1024
)

app.config["DEBUG"] = False


# ============================================================
# 92. SECURITY HEADERS
# ============================================================

@app.after_request
def add_security_headers(response):

    response.headers["X-Content-Type-Options"] = "nosniff"

    response.headers["X-Frame-Options"] = "SAMEORIGIN"

    response.headers["Referrer-Policy"] = (
        "strict-origin-when-cross-origin"
    )

    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )

    response.headers["Cache-Control"] = (
        "no-store"
    )

    return response


# ============================================================
# 93. PYTHON ENVIRONMENT CHECK
# ============================================================

def python_environment_check():

    return {
        "python_version": platform.python_version(),
        "python_implementation": (
            platform.python_implementation()
        ),
        "operating_system": platform.system(),
        "platform": platform.platform(),
        "minimum_version_ok": (
            sys.version_info >= (3, 9)
        )
    }


# ============================================================
# 94. PACKAGE AVAILABILITY CHECK
# ============================================================

def package_availability_check():

    packages = [
        "flask",
        "edge_tts",
        "sqlite3",
        "json",
        "zipfile",
        "asyncio"
    ]

    results = {}

    for package in packages:

        try:
            results[package] = (
                importlib.util.find_spec(package)
                is not None
            )

        except (ImportError, ValueError):
            results[package] = False

    return results


# ============================================================
# 95. DATABASE CONNECTION CHECK
# ============================================================

def database_connection_check():

    try:
        db = get_db()

        try:
            db.execute("SELECT 1").fetchone()

        finally:
            db.close()

        return {
            "available": True,
            "status": "connected"
        }

    except Exception as error:

        logger.exception(
            "Database connection check failed."
        )

        return {
            "available": False,
            "status": "error",
            "message": str(error)[:300]
        }


# ============================================================
# 96. MEDIA ENGINE CHECK
# ============================================================

def media_engine_check():

    return {
        "ffmpeg": {
            "available": bool(ffmpeg_path())
        },
        "ffprobe": {
            "available": bool(ffprobe_path())
        },
        "text_to_speech": {
            "available": bool(EDGE_TTS_AVAILABLE)
        },
        "video_codec": VIDEO_CODEC,
        "audio_codec": VIDEO_AUDIO_CODEC,
        "resolution": (
            f"{VIDEO_WIDTH}x{VIDEO_HEIGHT}"
        ),
        "fps": VIDEO_FPS
    }


# ============================================================
# 97. SYSTEM DIAGNOSTICS
# ============================================================

def get_system_diagnostics():

    database = database_connection_check()

    return {
        "application": APP_CONFIG,
        "python": python_environment_check(),
        "packages": package_availability_check(),
        "database": database,
        "media": media_engine_check(),
        "checks": {
            "database_ready": database["available"],
            "ffmpeg_ready": bool(ffmpeg_path()),
            "tts_ready": bool(EDGE_TTS_AVAILABLE)
        }
    }


# ============================================================
# 98. SYSTEM STATUS API
# ============================================================

@app.route(
    "/api/system/diagnostics",
    methods=["GET"]
)
def system_diagnostics_api():

    try:

        result = get_system_diagnostics()

        return api_success(
            json_safe(result),
            "System diagnostics completed."
        )

    except Exception as error:

        logger.exception(
            "System diagnostics failed."
        )

        return api_error(
            str(error),
            500
        )


# ============================================================
# 99. READINESS CHECK API
# ============================================================

@app.route(
    "/api/system/ready",
    methods=["GET"]
)
def system_ready_api():

    database = database_connection_check()

    ready = database["available"]

    return api_success({
        "ready": ready,
        "database": database["available"],
        "ffmpeg": bool(ffmpeg_path()),
        "tts": bool(EDGE_TTS_AVAILABLE)
    }, "Readiness check completed.")


# ============================================================
# 100. APPLICATION INFORMATION API
# ============================================================

@app.route(
    "/api/system/info",
    methods=["GET"]
)
def system_info_api():

    return api_success({
        "application": APP_CONFIG["name"],
        "version": APP_VERSION,
        "environment": APP_CONFIG["environment"],
        "debug": False,
        "upload_limit_mb": (
            APP_CONFIG["upload_limit_mb"]
        ),
        "video_engine": VIDEO_ENGINE
    })


# ============================================================
# 101. UPLOAD LIMIT INFORMATION
# ============================================================

@app.route(
    "/api/system/limits",
    methods=["GET"]
)
def system_limits_api():

    return api_success({
        "maximum_upload_mb": (
            APP_CONFIG["upload_limit_mb"]
        ),
        "supported_video_formats": sorted(
            ALLOWED_VIDEO_EXTENSIONS
        ),
        "supported_audio_formats": sorted(
            ALLOWED_AUDIO_EXTENSIONS
        ),
        "supported_image_formats": sorted(
            ALLOWED_IMAGE_EXTENSIONS
        )
    })


# ============================================================
# 102. APPLICATION FEATURE STATUS
# ============================================================

def get_application_feature_status():

    return {
        "project_management": True,
        "script_generation": True,
        "scene_generation": True,
        "voice_generation": bool(EDGE_TTS_AVAILABLE),
        "audio_zip_export": True,
        "video_upload": True,
        "video_merge": bool(ffmpeg_path()),
        "subtitle_export": True,
        "project_backup": True,
        "seo_tools": True,
        "shorts_script": True,
        "thumbnail_prompts": True,
        "content_calendar": True,
        "village_story_generator": True,
        "youtube_direct_upload": False,
        "external_ai_video_generation": False
    }


@app.route(
    "/api/system/features",
    methods=["GET"]
)
def system_features_api():

    return api_success(
        get_application_feature_status()
    )


# ============================================================
# 103. DEPLOYMENT CHECKLIST
# ============================================================

def get_deployment_checklist():

    database = database_connection_check()

    return {
        "flask_app_available": app is not None,
        "database_connected": database["available"],
        "ffmpeg_installed": bool(ffmpeg_path()),
        "ffprobe_installed": bool(ffprobe_path()),
        "edge_tts_installed": bool(EDGE_TTS_AVAILABLE),
        "debug_disabled": not app.debug,
        "upload_limit_configured": (
            app.config.get("MAX_CONTENT_LENGTH")
            is not None
        ),
        "python_version_supported": (
            sys.version_info >= (3, 9)
        )
    }


@app.route(
    "/api/system/deployment-check",
    methods=["GET"]
)
def deployment_check_api():

    try:

        result = get_deployment_checklist()

        passed = sum(
            1 for value in result.values()
            if value is True
        )

        total = len(result)

        return api_success({
            "checks": result,
            "passed": passed,
            "total": total,
            "all_passed": passed == total
        }, "Deployment checklist completed.")

    except Exception as error:

        logger.exception(
            "Deployment checklist failed."
        )

        return api_error(
            str(error),
            500
        )


# ============================================================
# 104. FINAL APPLICATION START
# ============================================================

if __name__ == "__main__":

    port = int(
        os.environ.get("PORT", 10000)
    )

    logger.info(
        "Starting %s version %s",
        APP_CONFIG["name"],
        APP_VERSION
    )

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )


# ============================================================
# END OF PART 6
# END OF MASTER BACKUP FILE
# ============================================================
        host="0.0.0.0",
        port=port,
        debug=False
    )


# ============================================================
# END OF PART 5
# END OF MASTER BACKUP FILE
# ============================================================
