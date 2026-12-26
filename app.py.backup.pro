
"""
YouTube AI Studio PRO
MASTER BACKUP
PART 1 OF 3

Core Engine
Database
Project Generator
Voice Engine
Future AI Configuration
"""

import os
import re
import io
import json
import uuid
import time
import zipfile
import asyncio
import sqlite3
import logging
import subprocess
import shutil

from pathlib import Path
from datetime import datetime, timedelta
from functools import wraps

import edge_tts

from flask import (
    Flask,
    request,
    jsonify,
    send_file,
    render_template_string,
    redirect,
    url_for
)

from werkzeug.utils import secure_filename


# =========================================================
# 1. APP CONFIGURATION
# =========================================================

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "CHANGE_THIS_SECRET_BEFORE_PUBLIC_DEPLOYMENT"
)

app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
VIDEO_DIR = BASE_DIR / "video"
IMAGE_DIR = BASE_DIR / "images"
OUTPUT_DIR = BASE_DIR / "output"
BACKUP_DIR = BASE_DIR / "backups"

for folder in (
    DATA_DIR,
    AUDIO_DIR,
    VIDEO_DIR,
    IMAGE_DIR,
    OUTPUT_DIR,
    BACKUP_DIR
):
    folder.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "studio.db"

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("YouTubeAIStudio")


# =========================================================
# 2. FUTURE AI PROVIDER CONFIGURATION
# =========================================================

AI_SETTINGS = {
    "text_provider": os.environ.get(
        "TEXT_AI_PROVIDER", "template"
    ),
    "image_provider": os.environ.get(
        "IMAGE_AI_PROVIDER", "not_configured"
    ),
    "video_provider": os.environ.get(
        "VIDEO_AI_PROVIDER", "not_configured"
    ),
    "music_provider": os.environ.get(
        "MUSIC_AI_PROVIDER", "not_configured"
    )
}

AI_API_KEYS = {
    "text": os.environ.get("TEXT_AI_API_KEY", ""),
    "image": os.environ.get("IMAGE_AI_API_KEY", ""),
    "video": os.environ.get("VIDEO_AI_API_KEY", ""),
    "music": os.environ.get("MUSIC_AI_API_KEY", "")
}

FUTURE_FEATURES = [
    "AI Script Generator",
    "AI Scene Planner",
    "AI Image Generation",
    "AI Video Generation",
    "Advanced Voice Studio",
    "AI Subtitle Generator",
    "AI Thumbnail Generator",
    "YouTube SEO Assistant",
    "Smart Video Editor",
    "Automatic Transitions",
    "Background Music Assistant",
    "Content Calendar",
    "USA Audience Targeting",
    "Village Story Mode",
    "Shorts Generator",
    "Project Backup and Restore",
    "One Click Final MP4 Export",
    "Future AI Model Integration"
]


# =========================================================
# 3. VOICE CONFIGURATION
# =========================================================

VOICE = {
    "Hindi Male": "hi-IN-MadhurNeural",
    "Hindi Female": "hi-IN-SwaraNeural",
    "English Male": "en-US-GuyNeural",
    "English Female": "en-US-JennyNeural"
}

DEFAULT_VOICE = VOICE["Hindi Male"]

ALLOWED_VOICES = set(VOICE.values())

VOICE_TIMEOUT = 90

MAX_SCRIPT_LENGTH = 5000

MAX_AUDIO_SIZE = 15 * 1024 * 1024

DURATIONS = {
    "1": 6,
    "3": 18,
    "5": 30,
    "10": 60
}

ALLOWED_VIDEO = {
    ".mp4",
    ".mov",
    ".mkv",
    ".webm"
}

ALLOWED_IMAGE = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp"
}

PROJECT_CACHE = {}


# =========================================================
# 4. GENERAL HELPERS
# =========================================================

def safe_id(value):
    value = re.sub(
        r"[^a-zA-Z0-9_-]",
        "",
        str(value or "")
    )

    return value[:80]


def clean_text(value, limit=5000):
    if value is None:
        return ""

    return str(value).strip()[:limit]


def validate_audio_setting(value, default=0):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default

    return max(-50, min(50, number))


def valid_project_id(project_id):
    return bool(
        re.fullmatch(
            r"[a-f0-9]{32}",
            str(project_id or "")
        )
    )


def json_response(
    success,
    message,
    status=200,
    **extra
):
    result = {
        "success": success,
        "message": message
    }

    result.update(extra)

    return jsonify(result), status


def allowed_file(filename, allowed_extensions):
    if not filename or "." not in filename:
        return False

    return (
        Path(filename).suffix.lower()
        in allowed_extensions
    )


def project_path(folder, filename):
    safe_name = secure_filename(filename)

    return folder / safe_name


# =========================================================
# 5. DATABASE ENGINE
# =========================================================

def get_db():
    connection = sqlite3.connect(
        str(DB_PATH),
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    return connection


def init_database():

    with get_db() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                topic TEXT NOT NULL,
                language TEXT DEFAULT 'Hindi',
                duration TEXT DEFAULT '1',
                voice TEXT DEFAULT 'Hindi Male',
                scenes TEXT DEFAULT '[]',
                created_at TEXT,
                updated_at TEXT
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                content TEXT,
                created_at TEXT
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        db.commit()


init_database()


# =========================================================
# 6. PROJECT STORAGE
# =========================================================

def save_project(project):

    project["updated_at"] = (
        datetime.utcnow().isoformat()
    )

    with get_db() as db:

        db.execute("""
            INSERT OR REPLACE INTO projects
            (
                id,
                title,
                topic,
                language,
                duration,
                voice,
                scenes,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            project["id"],
            project["title"],
            project["topic"],
            project["language"],
            project["duration"],
            project["voice"],
            json.dumps(
                project["scenes"],
                ensure_ascii=False
            ),
            project.get(
                "created_at",
                datetime.utcnow().isoformat()
            ),
            project["updated_at"]
        ))

        db.commit()

    PROJECT_CACHE[project["id"]] = project

    return project


def get_project(project_id):

    project_id = safe_id(project_id)

    if not valid_project_id(project_id):
        return None

    if project_id in PROJECT_CACHE:
        return PROJECT_CACHE[project_id]

    with get_db() as db:

        row = db.execute(
            "SELECT * FROM projects WHERE id=?",
            (project_id,)
        ).fetchone()

    if not row:
        return None

    try:
        scenes = json.loads(
            row["scenes"] or "[]"
        )
    except (TypeError, ValueError):
        scenes = []

    project = dict(row)

    project["scenes"] = scenes

    PROJECT_CACHE[project_id] = project

    return project


def list_projects():

    with get_db() as db:

        rows = db.execute(
            """
            SELECT id, title, topic, created_at
            FROM projects
            ORDER BY created_at DESC
            """
        ).fetchall()

    return [
        dict(row)
        for row in rows
    ]


# =========================================================
# 7. SCRIPT GENERATION FOUNDATION
# =========================================================

def create_script(
    topic,
    language="Hindi",
    duration="1"
):

    topic = clean_text(topic, 500)

    language = (
        clean_text(language, 30)
        or "Hindi"
    )

    if not topic:
        return ""

    if language.lower().startswith("english"):

        return (
            f"Welcome to this video about {topic}. "
            f"Let's explore the story, important facts, "
            f"and useful details. Stay until the end "
            f"for the most important takeaway."
        )

    return (
        f"नमस्कार दोस्तों! आज हम बात करेंगे "
        f"{topic} के बारे में। "
        f"इस वीडियो में हम इसकी कहानी, जरूरी जानकारी "
        f"और खास बातें आसान भाषा में समझेंगे। "
        f"वीडियो को अंत तक जरूर देखिए।"
    )


def make_scenes(
    topic,
    language="Hindi",
    duration="1"
):

    topic = clean_text(topic, 500)

    language = (
        clean_text(language, 30)
        or "Hindi"
    )

    count = DURATIONS.get(
        str(duration),
        6
    )

    scenes = []

    for number in range(1, count + 1):

        if language.lower().startswith("english"):

            narration = (
                f"Scene {number}: Discover an important "
                f"part of {topic}. Show the subject clearly "
                f"with cinematic visuals and natural movement."
            )

            visual = (
                f"Cinematic realistic video about {topic}, "
                f"scene {number}, natural lighting, "
                f"high detail, smooth camera movement."
            )

        else:

            narration = (
                f"सीन {number}: {topic} से जुड़ी एक खास बात "
                f"दिखाइए। दृश्य साफ, आकर्षक और कहानी से जुड़ा हो।"
            )

            visual = (
                f"{topic} पर आधारित सिनेमैटिक दृश्य, "
                f"सीन {number}, प्राकृतिक रोशनी, "
                f"वास्तविक वातावरण और स्मूद कैमरा मूवमेंट।"
            )

        scenes.append({
            "number": number,
            "title": f"Scene {number}",
            "narration": narration,
            "visual_prompt": visual,
            "image_prompt": visual,
            "video_prompt": visual,
            "audio_file": "",
            "video_file": "",
            "image_file": ""
        })

    return scenes


def create_seo(topic, language="Hindi"):

    topic = clean_text(topic, 500)

    if language.lower().startswith("english"):

        return {
            "title": f"{topic} | Complete Guide",
            "description": (
                f"Explore {topic} in this video. "
                "Subscribe for more informative videos."
            ),
            "tags": [
                topic,
                "YouTube",
                "video",
                "guide"
            ],
            "hashtags": [
                "#YouTube",
                "#Explore",
                "#Learn"
            ]
        }

    return {
        "title": f"{topic} | पूरी जानकारी",
        "description": (
            f"इस वीडियो में जानिए {topic} से जुड़ी खास बातें। "
            "ऐसे ही वीडियो के लिए चैनल को सब्सक्राइब करें।"
        ),
        "tags": [
            topic,
            "Hindi video",
            "जानकारी",
            "YouTube"
        ],
        "hashtags": [
            "#Hindi",
            "#YouTube",
            "#जानकारी"
        ]
    }


# =========================================================
# 8. CONTENT CALENDAR
# =========================================================

def create_calendar(
    topic,
    days=7,
    language="Hindi"
):

    topic = clean_text(topic, 300)

    days = max(
        1,
        min(30, int(days))
    )

    calendar = []

    for day in range(1, days + 1):

        calendar.append({
            "day": day,
            "topic": f"{topic} - Part {day}",
            "format": (
                "Shorts"
                if day % 2 == 0
                else "Long Video"
            ),
            "task": (
                "Script, scenes, voice and editing"
            )
        })

    return calendar


# =========================================================
# 9. THUMBNAIL AND IMAGE PROMPTS
# =========================================================

def create_thumbnail_prompt(
    topic,
    language="Hindi"
):

    topic = clean_text(topic, 300)

    return (
        f"Create a professional YouTube thumbnail "
        f"about {topic}. "
        "Strong visual focus, cinematic lighting, "
        "high contrast, clear subject, attractive "
        "composition, 16:9 format. "
        "Keep space for a short readable title."
    )


def create_image_prompts(topic, scenes):

    prompts = []

    for scene in scenes:

        prompts.append({
            "scene": scene["number"],
            "prompt": scene["image_prompt"]
        })

    return prompts


# =========================================================
# 10. VILLAGE STORY MODE
# =========================================================

def village_story(language="Hindi"):

    scenes = [

        {
            "number": 1,
            "title": "सुबह का गाँव",
            "narration": (
                "सुबह की पहली किरण के साथ गाँव जाग उठता है।"
            ),
            "visual_prompt": (
                "सुबह का सुंदर भारतीय गाँव, "
                "सूर्योदय, खेत और कच्चे घर।"
            )
        },

        {
            "number": 2,
            "title": "गाँव की जिंदगी",
            "narration": (
                "गाँव की गलियों में जिंदगी "
                "अपनी रफ्तार से चलती है।"
            ),
            "visual_prompt": (
                "भारतीय गाँव की गलियाँ, बच्चे, "
                "घर और रोजमर्रा की जिंदगी।"
            )
        },

        {
            "number": 3,
            "title": "खेतों की रौनक",
            "narration": (
                "खेतों की हरियाली गाँव की असली पहचान है।"
            ),
            "visual_prompt": (
                "हरे-भरे खेत, पेड़, किसान "
                "और ग्रामीण वातावरण।"
            )
        },

        {
            "number": 4,
            "title": "किसानों की मेहनत",
            "narration": (
                "किसानों की मेहनत से खेतों में खुशहाली आती है।"
            ),
            "visual_prompt": (
                "किसान खेतों में मेहनत करते हुए, "
                "ट्रैक्टर और हरे खेत।"
            )
        },

        {
            "number": 5,
            "title": "गाँव की शाम",
            "narration": (
                "सूरज ढलते ही गाँव का नजारा "
                "और भी खूबसूरत हो जाता है।"
            ),
            "visual_prompt": (
                "सुंदर भारतीय गाँव का सूर्यास्त, "
                "सुनहरी रोशनी और शांत खेत।"
            )
        },

        {
            "number": 6,
            "title": "मेरा गाँव मेरी पहचान",
            "narration": (
                "मेरा गाँव, मेरी पहचान। "
                "यही मेरी मिट्टी, यही मेरा सम्मान।"
            ),
            "visual_prompt": (
                "भारतीय गाँव का भावनात्मक सिनेमैटिक दृश्य, "
                "सूर्यास्त और गाँव का रास्ता।"
            )
        }

    ]

    return scenes


# =========================================================
# 11. ADVANCED VOICE ENGINE
# =========================================================

async def create_voice_audio(
    text,
    voice=DEFAULT_VOICE,
    rate=0,
    pitch=0,
    volume=0
):

    text = clean_text(
        text,
        MAX_SCRIPT_LENGTH
    )

    if not text:
        raise ValueError(
            "Voice text cannot be empty."
        )

    if voice not in ALLOWED_VOICES:
        raise ValueError(
            "Selected voice is not allowed."
        )

    rate = validate_audio_setting(rate)
    pitch = validate_audio_setting(pitch)
    volume = validate_audio_setting(volume)

    audio_data = io.BytesIO()

    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=f"{rate:+d}%",
        pitch=f"{pitch:+d}Hz",
        volume=f"{volume:+d}%"
    )

    async for chunk in communicate.stream():

        if chunk["type"] == "audio":

            audio_data.write(
                chunk["data"]
            )

            if audio_data.tell() > MAX_AUDIO_SIZE:
                raise ValueError(
                    "Generated audio exceeds the size limit."
                )

    audio_data.seek(0)

    if audio_data.getbuffer().nbytes == 0:
        raise ValueError(
            "Voice service returned empty audio."
        )

    return audio_data


async def save_speech(
    text,
    output_file,
    voice=DEFAULT_VOICE,
    rate=0,
    pitch=0,
    volume=0
):

    audio = await create_voice_audio(
        text=text,
        voice=voice,
        rate=rate,
        pitch=pitch,
        volume=volume
    )

    with open(output_file, "wb") as file:
        file.write(audio.read())

    return str(output_file)


def generate_audio_file(
    text,
    output_file,
    voice=DEFAULT_VOICE,
    rate=0,
    pitch=0,
    volume=0
):

    return asyncio.run(
        asyncio.wait_for(
            save_speech(
                text,
                output_file,
                voice,
                rate,
                pitch,
                volume
            ),
            timeout=VOICE_TIMEOUT
        )
    )


# =========================================================
# END OF BACKUP PART 1
# PART 2 CONTINUES BELOW THIS SECTION
# =========================================================

# =========================================================
# YOUTUBE AI STUDIO PRO
# MASTER BACKUP - PART 2 OF 3
# FLASK ROUTES | VOICE API | VIDEO WORKFLOW | CREATOR TOOLS
# Paste directly below PART 1.
# =========================================================


# =========================================================
# 12. HEALTH AND SYSTEM STATUS
# =========================================================

@app.route("/health", methods=["GET"])
def health():

    ffmpeg_available = bool(shutil.which("ffmpeg"))

    return jsonify({
        "status": "online",
        "app": "YouTube AI Studio PRO",
        "database": DB_PATH.exists(),
        "ffmpeg": ffmpeg_available,
        "voice_engine": "Edge TTS",
        "ai_providers": AI_SETTINGS,
        "future_features": FUTURE_FEATURES
    })


@app.route("/api/status", methods=["GET"])
def api_status():

    return jsonify({
        "success": True,
        "project": "YouTube AI Studio PRO",
        "version": "PRO-FUTURE",
        "voice_options": list(VOICE.keys()),
        "ai_settings": AI_SETTINGS,
        "features": FUTURE_FEATURES
    })


# =========================================================
# 13. CREATE PROJECT AND SCENES
# =========================================================

@app.route("/generate", methods=["POST"])
def generate_project():

    data = request.get_json(silent=True) or request.form

    topic = clean_text(data.get("topic"), 500)
    language = clean_text(
        data.get("language", "Hindi"), 30
    )
    duration = clean_text(
        data.get("duration", "1"), 10
    )
    voice = clean_text(
        data.get("voice", "Hindi Male"), 50
    )

    if not topic:
        return json_response(
            False,
            "Please enter a video topic.",
            400
        )

    if duration not in DURATIONS:
        duration = "1"

    if voice not in VOICE:
        voice = "Hindi Male"

    now = datetime.utcnow().isoformat()

    project = {
        "id": uuid.uuid4().hex,
        "title": topic[:100],
        "topic": topic,
        "language": language,
        "duration": duration,
        "voice": voice,
        "script": create_script(
            topic, language, duration
        ),
        "scenes": make_scenes(
            topic, language, duration
        ),
        "seo": create_seo(topic, language),
        "thumbnail_prompt": create_thumbnail_prompt(
            topic, language
        ),
        "created_at": now,
        "updated_at": now,
        "uploaded_videos": [],
        "uploaded_images": [],
        "final_video": ""
    }

    save_project(project)

    return jsonify({
        "success": True,
        "message": "Project created successfully.",
        "project": project
    })


@app.route("/project/<project_id>", methods=["GET"])
def project_details(project_id):

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    return jsonify({
        "success": True,
        "project": project
    })


@app.route("/projects", methods=["GET"])
def projects_page():

    projects = list_projects()

    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Your Projects</title>
        <meta name="viewport"
              content="width=device-width, initial-scale=1">
    </head>
    <body>
        <h1>Your Projects</h1>

        <ul>
        {% for p in projects %}
            <li>
                <a href="/project/{{ p.id }}">
                    {{ p.title }}
                </a>
                — {{ p.created_at }}
            </li>
        {% else %}
            <li>No projects created yet.</li>
        {% endfor %}
        </ul>

        <a href="/">Back to Studio</a>
    </body>
    </html>
    """, projects=projects)


# =========================================================
# 14. ADVANCED VOICE GENERATOR API
# =========================================================

@app.route("/generate_voice", methods=["POST"])
def generate_voice():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_response(
            False,
            "Send voice settings as JSON.",
            400
        )

    text_value = clean_text(
        data.get("text"),
        MAX_SCRIPT_LENGTH
    )

    voice = clean_text(
        data.get("voice", DEFAULT_VOICE),
        100
    )

    if not text_value:
        return json_response(
            False,
            "Enter text for voice generation.",
            400
        )

    if voice not in ALLOWED_VOICES:
        return json_response(
            False,
            "Selected voice is not allowed.",
            400
        )

    rate = validate_audio_setting(
        data.get("rate", 0)
    )
    pitch = validate_audio_setting(
        data.get("pitch", 0)
    )
    volume = validate_audio_setting(
        data.get("volume", 0)
    )

    try:

        audio = asyncio.run(
            asyncio.wait_for(
                create_voice_audio(
                    text_value,
                    voice,
                    rate,
                    pitch,
                    volume
                ),
                timeout=VOICE_TIMEOUT
            )
        )

        return send_file(
            audio,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="YouTube_AI_Voice.mp3"
        )

    except asyncio.TimeoutError:

        return json_response(
            False,
            "Voice generation timed out.",
            504
        )

    except ValueError as error:

        return json_response(
            False,
            str(error),
            400
        )

    except Exception:

        logger.exception(
            "Advanced voice generation failed"
        )

        return json_response(
            False,
            "Voice service is temporarily unavailable.",
            502
        )


# =========================================================
# 15. GENERATE AUDIO FOR A PROJECT SCENE
# =========================================================

@app.route(
    "/audio/<project_id>/<int:number>",
    methods=["POST", "GET"]
)
def generate_scene_audio(project_id, number):

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    scene = next(
        (
            item for item in project["scenes"]
            if int(item.get("number", 0)) == number
        ),
        None
    )

    if not scene:
        return json_response(
            False,
            "Scene not found.",
            404
        )

    data = request.get_json(silent=True) or {}

    narration = clean_text(
        data.get(
            "text",
            scene.get("narration", "")
        ),
        MAX_SCRIPT_LENGTH
    )

    voice_label = clean_text(
        data.get(
            "voice",
            project.get("voice", "Hindi Male")
        ),
        50
    )

    if voice_label in VOICE:
        voice_id = VOICE[voice_label]
    else:
        voice_id = voice_label

    if voice_id not in ALLOWED_VOICES:
        voice_id = DEFAULT_VOICE

    rate = validate_audio_setting(
        data.get("rate", 0)
    )
    pitch = validate_audio_setting(
        data.get("pitch", 0)
    )
    volume = validate_audio_setting(
        data.get("volume", 0)
    )

    if not narration:
        return json_response(
            False,
            "Scene narration is empty.",
            400
        )

    filename = (
        f"{project_id}_scene_{number}.mp3"
    )

    output_file = AUDIO_DIR / filename

    try:

        generate_audio_file(
            narration,
            output_file,
            voice_id,
            rate,
            pitch,
            volume
        )

        scene["audio_file"] = filename

        save_project(project)

        return jsonify({
            "success": True,
            "message": "Scene voice generated.",
            "audio_url": f"/audio-file/{filename}",
            "filename": filename
        })

    except asyncio.TimeoutError:

        return json_response(
            False,
            "Voice generation timed out.",
            504
        )

    except Exception:

        logger.exception(
            "Scene audio generation failed"
        )

        return json_response(
            False,
            "Could not generate scene audio.",
            502
        )


@app.route(
    "/audio-file/<filename>",
    methods=["GET"]
)
def audio_file(filename):

    safe_name = secure_filename(filename)

    file_path = AUDIO_DIR / safe_name

    if not file_path.is_file():
        return json_response(
            False,
            "Audio file not found.",
            404
        )

    return send_file(
        file_path,
        mimetype="audio/mpeg",
        as_attachment=True,
        download_name=safe_name
    )


# =========================================================
# 16. EXPORT PROJECT AUDIO ZIP
# =========================================================

@app.route("/zip/<project_id>", methods=["GET"])
def audio_zip(project_id):

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    memory_file = io.BytesIO()

    added = 0

    with zipfile.ZipFile(
        memory_file,
        "w",
        zipfile.ZIP_DEFLATED
    ) as archive:

        for scene in project["scenes"]:

            filename = secure_filename(
                scene.get("audio_file", "")
            )

            if not filename:
                continue

            file_path = AUDIO_DIR / filename

            if file_path.is_file():

                archive.write(
                    file_path,
                    arcname=filename
                )

                added += 1

    if added == 0:
        return json_response(
            False,
            "Generate scene audio before creating the ZIP.",
            400
        )

    memory_file.seek(0)

    return send_file(
        memory_file,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{project_id}_audio.zip"
    )


# =========================================================
# 17. VIDEO AND IMAGE UPLOADS
# =========================================================

@app.route("/upload-videos", methods=["POST"])
def upload_videos():

    project_id = safe_id(
        request.form.get("project_id", "")
    )

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    files = request.files.getlist("videos")

    if not files:
        return json_response(
            False,
            "Select video files first.",
            400
        )

    uploaded = []

    for file in files[:60]:

        if not file or not file.filename:
            continue

        if not allowed_file(
            file.filename,
            ALLOWED_VIDEO
        ):
            continue

        original_name = secure_filename(
            file.filename
        )

        filename = (
            f"{uuid.uuid4().hex}_{original_name}"
        )

        destination = VIDEO_DIR / filename

        file.save(destination)

        uploaded.append({
            "filename": filename,
            "original_name": original_name,
            "size": destination.stat().st_size
        })

    if not uploaded:
        return json_response(
            False,
            "No supported video files were uploaded.",
            400
        )

    project["uploaded_videos"] = (
        project.get("uploaded_videos", [])
        + uploaded
    )

    save_project(project)

    return jsonify({
        "success": True,
        "uploaded": uploaded,
        "message": "Video uploads completed."
    })


@app.route("/upload-images", methods=["POST"])
def upload_images():

    project_id = safe_id(
        request.form.get("project_id", "")
    )

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    files = request.files.getlist("images")

    if not files:
        return json_response(
            False,
            "Select image files first.",
            400
        )

    uploaded = []

    for file in files[:60]:

        if not file or not file.filename:
            continue

        if not allowed_file(
            file.filename,
            ALLOWED_IMAGE
        ):
            continue

        original_name = secure_filename(
            file.filename
        )

        filename = (
            f"{uuid.uuid4().hex}_{original_name}"
        )

        destination = IMAGE_DIR / filename

        file.save(destination)

        uploaded.append({
            "filename": filename,
            "original_name": original_name
        })

    if not uploaded:
        return json_response(
            False,
            "No supported image files were uploaded.",
            400
        )

    project["uploaded_images"] = (
        project.get("uploaded_images", [])
        + uploaded
    )

    save_project(project)

    return jsonify({
        "success": True,
        "uploaded": uploaded,
        "message": "Image uploads completed."
    })


@app.route(
    "/video-file/<filename>",
    methods=["GET"]
)
def video_file(filename):

    safe_name = secure_filename(filename)

    file_path = VIDEO_DIR / safe_name

    if not file_path.is_file():
        return json_response(
            False,
            "Video file not found.",
            404
        )

    return send_file(
        file_path,
        as_attachment=True
    )


# =========================================================
# 18. AUTOMATIC VIDEO MERGE WITH FFMPEG
# =========================================================

@app.route(
    "/merge/<project_id>",
    methods=["POST", "GET"]
)
def merge_videos(project_id):

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    if not shutil.which("ffmpeg"):
        return json_response(
            False,
            "FFmpeg is not installed on the server.",
            503
        )

    uploaded = project.get(
        "uploaded_videos",
        []
    )

    if not uploaded:
        return json_response(
            False,
            "Upload video clips before merging.",
            400
        )

    valid_files = []

    for item in uploaded:

        filename = secure_filename(
            item.get("filename", "")
        )

        file_path = VIDEO_DIR / filename

        if file_path.is_file():
            valid_files.append(file_path)

    if not valid_files:
        return json_response(
            False,
            "No valid video clips found.",
            400
        )

    list_file = (
        OUTPUT_DIR / f"{project_id}_concat.txt"
    )

    output_file = (
        OUTPUT_DIR / f"{project_id}_final.mp4"
    )

    try:

        with open(
            list_file,
            "w",
            encoding="utf-8"
        ) as file:

            for video in valid_files:

                safe_path = (
                    str(video.resolve())
                    .replace("'", "'\\''")
                )

                file.write(
                    f"file '{safe_path}'\n"
                )

        command = [
            "ffmpeg",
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

        if (
            result.returncode != 0
            or not output_file.exists()
        ):

            logger.error(
                "FFmpeg error: %s",
                result.stderr[-2000:]
            )

            return json_response(
                False,
                "Video merge failed. Check clip formats and FFmpeg logs.",
                500
            )

        project["final_video"] = (
            output_file.name
        )

        save_project(project)

        return jsonify({
            "success": True,
            "message": "Video merge completed.",
            "download_url": (
                f"/final-video/{output_file.name}"
            )
        })

    except subprocess.TimeoutExpired:

        return json_response(
            False,
            "Video editing timed out.",
            504
        )

    except Exception:

        logger.exception(
            "Video merge failed"
        )

        return json_response(
            False,
            "Video merge failed.",
            500
        )


@app.route(
    "/final-video/<filename>",
    methods=["GET"]
)
def final_video(filename):

    safe_name = secure_filename(filename)

    file_path = OUTPUT_DIR / safe_name

    if not file_path.is_file():
        return json_response(
            False,
            "Final video not found.",
            404
        )

    return send_file(
        file_path,
        mimetype="video/mp4",
        as_attachment=True,
        download_name=safe_name
    )


# =========================================================
# 19. CREATOR TOOLS API
# =========================================================

@app.route(
    "/tools/shorts",
    methods=["POST"]
)
def shorts_tool():

    data = request.get_json(silent=True) or {}

    topic = clean_text(
        data.get("topic"),
        500
    )

    if not topic:
        return json_response(
            False,
            "Enter a Shorts topic.",
            400
        )

    return jsonify({
        "success": True,
        "format": "Vertical 9:16",
        "topic": topic,
        "script": create_script(
            topic,
            "Hindi",
            "1"
        ),
        "scenes": make_scenes(
            topic,
            "Hindi",
            "1"
        )
    })


@app.route(
    "/tools/thumbnail",
    methods=["POST"]
)
def thumbnail_tool():

    data = request.get_json(silent=True) or {}

    topic = clean_text(
        data.get("topic"),
        500
    )

    if not topic:
        return json_response(
            False,
            "Enter a topic.",
            400
        )

    return jsonify({
        "success": True,
        "prompt": create_thumbnail_prompt(topic)
    })


@app.route(
    "/tools/images",
    methods=["POST"]
)
def images_tool():

    data = request.get_json(silent=True) or {}

    topic = clean_text(
        data.get("topic"),
        500
    )

    if not topic:
        return json_response(
            False,
            "Enter a topic.",
            400
        )

    scenes = make_scenes(
        topic,
        clean_text(
            data.get("language", "Hindi"),
            30
        ),
        clean_text(
            data.get("duration", "1"),
            10
        )
    )

    return jsonify({
        "success": True,
        "prompts": create_image_prompts(
            topic,
            scenes
        ),
        "provider_status": AI_SETTINGS["image_provider"]
    })


@app.route(
    "/tools/seo",
    methods=["POST"]
)
def seo_tool():

    data = request.get_json(silent=True) or {}

    topic = clean_text(
        data.get("topic"),
        500
    )

    if not topic:
        return json_response(
            False,
            "Enter a topic.",
            400
        )

    language = clean_text(
        data.get("language", "Hindi"),
        30
    )

    return jsonify({
        "success": True,
        "seo": create_seo(
            topic,
            language
        )
    })


@app.route(
    "/tools/calendar",
    methods=["POST"]
)
def calendar_tool():

    data = request.get_json(silent=True) or {}

    topic = clean_text(
        data.get("topic"),
        300
    )

    if not topic:
        return json_response(
            False,
            "Enter a topic.",
            400
        )

    try:
        days = int(data.get("days", 7))
    except (TypeError, ValueError):
        days = 7

    return jsonify({
        "success": True,
        "calendar": create_calendar(
            topic,
            days,
            clean_text(
                data.get("language", "Hindi"),
                30
            )
        )
    })


@app.route(
    "/tools/village",
    methods=["GET", "POST"]
)
def village_tool():

    return jsonify({
        "success": True,
        "title": "Village Story Mode",
        "scenes": village_story()
    })


@app.route(
    "/tools/assistant",
    methods=["POST"]
)
def creator_assistant():

    data = request.get_json(silent=True) or {}

    question = clean_text(
        data.get("question"),
        1000
    )

    if not question:
        return json_response(
            False,
            "Enter your question.",
            400
        )

    return jsonify({
        "success": True,
        "answer": (
            "Creator Assistant: Start with a strong hook, "
            "keep scenes focused, use clear narration, "
            "review the final video, and use media you have "
            "permission to publish. This basic assistant uses "
            "built-in guidance; connect a text AI API for "
            "live AI conversations."
        )
    })


# =========================================================
# 20. PRIVATE REVIEW AND UPLOAD PREPARATION
# =========================================================

@app.route(
    "/review/<project_id>",
    methods=["GET"]
)
def review_project(project_id):

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    return jsonify({
        "success": True,
        "project_title": project["title"],
        "script": project.get("script", ""),
        "scenes": project.get("scenes", []),
        "seo": project.get("seo", {}),
        "final_video": project.get("final_video", ""),
        "upload_status": (
            "Preparation only; YouTube API not connected."
        )
    })


@app.route(
    "/api/upload-preparation/<project_id>",
    methods=["GET"]
)
def upload_preparation(project_id):

    project = get_project(project_id)

    if not project:
        return json_response(
            False,
            "Project not found.",
            404
        )

    seo = project.get("seo", {})

    final_video = project.get(
        "final_video",
        ""
    )

    video_exists = bool(
        final_video
        and (OUTPUT_DIR / secure_filename(final_video)).is_file()
    )

    return jsonify({
        "success": True,
        "project_id": project_id,
        "title": seo.get(
            "title",
            project.get("title", "")
        ),
        "description": seo.get(
            "description",
            ""
        ),
        "tags": seo.get("tags", []),
        "hashtags": seo.get("hashtags", []),
        "final_video": final_video,
        "final_video_ready": video_exists,
        "youtube_upload_connected": False,
        "message": (
            "Upload preparation is ready. "
            "YouTube API authorization is not connected."
        )
    })


# =========================================================
# END OF BACKUP PART 2
# PART 3 WILL CONTINUE BELOW THIS SECTION
# =========================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# BACKUP PART 3
# Dashboard UI + Main Application Start
# ============================================================

@app.route("/")
def home():
    return app.response_class(
        response=r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>YouTube AI Studio PRO</title>
<style>
*{box-sizing:border-box}
body{
    margin:0;
    background:#10131c;
    color:#f5f5f5;
    font-family:Arial,sans-serif;
}
header{
    background:#1c2232;
    padding:18px;
    text-align:center;
    border-bottom:2px solid #6758ff;
}
header h1{margin:0;color:#a99cff}
header p{color:#c4c4d0}
.container{padding:15px;max-width:1000px;margin:auto}
.card{
    background:#1c2232;
    border:1px solid #343b50;
    border-radius:12px;
    padding:16px;
    margin-bottom:15px;
}
h2{font-size:19px;color:#a99cff}
label{display:block;margin-top:12px;color:#ddd}
input,select,textarea{
    width:100%;
    padding:12px;
    margin-top:6px;
    border-radius:8px;
    border:1px solid #444b61;
    background:#10131c;
    color:white;
    font-size:15px;
}
button{
    width:100%;
    padding:13px;
    margin-top:13px;
    border:0;
    border-radius:8px;
    background:#6758ff;
    color:white;
    font-size:15px;
    font-weight:bold;
}
button:active{opacity:.8}
.secondary{background:#30394d}
#result{
    white-space:pre-wrap;
    overflow-wrap:anywhere;
    line-height:1.5;
    color:#b9ffcf;
}
.small{font-size:12px;color:#aaa}
.grid{
    display:grid;
    grid-template-columns:repeat(auto-fit,minmax(140px,1fr));
    gap:10px;
}
.tool{
    background:#252d40;
    border-radius:10px;
    padding:13px;
    text-align:center;
}
a{color:#b9adff}
footer{text-align:center;padding:20px;color:#888}
</style>
</head>
<body>

<header>
<h1>🎬 YouTube AI Studio PRO</h1>
<p>All-in-One Creator Automation Dashboard</p>
</header>

<div class="container">

<div class="card">
<h2>🚀 AI Script & Project Generator</h2>

<label>Channel Name</label>
<input id="channel" placeholder="Enter your channel name">

<label>Video Topic</label>
<textarea id="topic" rows="3" placeholder="Enter your video topic"></textarea>

<label>Video Duration</label>
<select id="duration">
<option value="1 Minute">1 Minute</option>
<option value="3 Minutes">3 Minutes</option>
<option value="5 Minutes">5 Minutes</option>
<option value="10 Minutes">10 Minutes</option>
</select>

<label>Language</label>
<select id="language">
<option value="English">English</option>
<option value="Hindi">Hindi</option>
</select>

<label>Voice</label>
<select id="voice">
<option value="English Male">English Male</option>
<option value="English Female">English Female</option>
<option value="Hindi Male">Hindi Male</option>
<option value="Hindi Female">Hindi Female</option>
</select>

<button onclick="generateProject()">Generate Project & Scenes</button>
<div id="result"></div>
</div>

<div class="card">
<h2>🧰 Creator Tools</h2>
<div class="grid">
<div class="tool">📝 Script Generator</div>
<div class="tool">🎙️ Voice Studio</div>
<div class="tool">🎞️ Video Editor</div>
<div class="tool">🖼️ Image Prompts</div>
<div class="tool">📱 Shorts Planner</div>
<div class="tool">🎨 Thumbnail Ideas</div>
<div class="tool">🔎 SEO Assistant</div>
<div class="tool">📅 Content Calendar</div>
<div class="tool">🌎 USA Audience Planner</div>
<div class="tool">🌾 Village Story Planner</div>
<div class="tool">📦 Final Video Export</div>
<div class="tool">💾 Project Backup</div>
</div>
<p class="small">
These tools use the routes and template features available in this application.
External AI generation and YouTube publishing require their own API connections.
</p>
</div>

<div class="card">
<h2>📂 Your Projects</h2>
<button class="secondary" onclick="loadProjects()">Refresh Projects</button>
<div id="projects">Tap Refresh Projects to load your projects.</div>
</div>

<div class="card">
<h2>🩺 System Status</h2>
<button class="secondary" onclick="loadStatus()">Check System Status</button>
<div id="status"></div>
</div>

<div class="card">
<h2>📌 How to Use</h2>
<p>1. Enter your channel name.</p>
<p>2. Enter your video topic.</p>
<p>3. Select duration, language and voice.</p>
<p>4. Generate your project and scenes.</p>
<p>5. Open the project to continue your creator workflow.</p>
</div>

</div>

<footer>
YouTube AI Studio PRO — Creator Dashboard
</footer>

<script>
async function generateProject(){
    const result=document.getElementById("result");
    const topic=document.getElementById("topic").value.trim();

    if(!topic){
        result.innerText="Please enter a video topic.";
        return;
    }

    result.innerText="Generating your project...";

    const data={
        channel_name:document.getElementById("channel").value,
        topic:topic,
        duration:document.getElementById("duration").value,
        language:document.getElementById("language").value,
        voice:document.getElementById("voice").value
    };

    try{
        const response=await fetch("/generate",{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify(data)
        });

        const output=await response.json();

        if(!response.ok){
            result.innerText="Error: "+JSON.stringify(output);
            return;
        }

        result.innerText=JSON.stringify(output,null,2);

        if(output.project_id){
            result.innerText+="\n\nOpen Project:\n/project/"+output.project_id;
        }
    }catch(error){
        result.innerText="Connection error: "+error.message;
    }
}

async function loadProjects(){
    const box=document.getElementById("projects");
    box.innerText="Loading projects...";

    try{
        const response=await fetch("/projects");
        const data=await response.json();
        box.innerText=JSON.stringify(data,null,2);
    }catch(error){
        box.innerText="Could not load projects: "+error.message;
    }
}

async function loadStatus(){
    const box=document.getElementById("status");
    box.innerText="Checking...";

    try{
        const response=await fetch("/api/status");
        const data=await response.json();
        box.innerText=JSON.stringify(data,null,2);
    }catch(error){
        box.innerText="Status check failed: "+error.message;
    }
}
</script>

</body>
</html>
""",
        mimetype="text/html"
    )


# ============================================================
# APPLICATION START
# ============================================================

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )

# ============================================================
# END OF BACKUP PART 3
# ============================================================
