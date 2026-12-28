
# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 1 OF 3
# BASE SETUP + DATABASE + AGENTS + PRIVACY + VOICE
# ============================================================

import os
import re
import io
import json
import uuid
import time
import sqlite3
import zipfile
import shutil
import logging
import asyncio
import subprocess

from datetime import datetime, timedelta
from pathlib import Path
from functools import wraps

from flask import (
    Flask,
    request,
    jsonify,
    render_template_string,
    send_file,
    send_from_directory
)

# ============================================================
# 1. APPLICATION SETUP
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
VIDEO_DIR = BASE_DIR / "video"
IMAGE_DIR = BASE_DIR / "images"
OUTPUT_DIR = BASE_DIR / "output"
BACKUP_DIR = BASE_DIR / "backups"
UPLOAD_DIR = BASE_DIR / "uploads"

for folder in [
    DATA_DIR,
    AUDIO_DIR,
    VIDEO_DIR,
    IMAGE_DIR,
    OUTPUT_DIR,
    BACKUP_DIR,
    UPLOAD_DIR
]:
    folder.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "youtube_studio.db"

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
app.config["JSON_SORT_KEYS"] = False

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "youtube-ai-studio-local-secret-change-me"
)

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("youtube_ai_studio")

APP_NAME = "YouTube AI Studio PRO"
APP_VERSION = "3.0"

# ============================================================
# 2. ENVIRONMENT SETTINGS
# ============================================================

TEXT_PROVIDER = os.environ.get(
    "TEXT_PROVIDER",
    "template"
)

IMAGE_PROVIDER = os.environ.get(
    "IMAGE_PROVIDER",
    "not_configured"
)

MUSIC_PROVIDER = os.environ.get(
    "MUSIC_PROVIDER",
    "not_configured"
)

VIDEO_PROVIDER = os.environ.get(
    "VIDEO_PROVIDER",
    "not_configured"
)

# ============================================================
# 3. DATABASE CONNECTION
# ============================================================

def get_db():
    connection = sqlite3.connect(
        str(DB_PATH),
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")

    return connection


def init_database():

    connection = get_db()

    connection.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            title TEXT,
            topic TEXT,
            channel TEXT,
            language TEXT,
            duration TEXT,
            created TEXT,
            project_json TEXT
        );

        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT,
            note TEXT,
            created TEXT
        );

        CREATE TABLE IF NOT EXISTS agent_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT,
            agent_name TEXT,
            task TEXT,
            result TEXT,
            status TEXT,
            created TEXT
        );

        CREATE TABLE IF NOT EXISTS privacy_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT,
            message TEXT,
            created TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_projects_created
        ON projects(created);

        CREATE INDEX IF NOT EXISTS idx_tasks_project
        ON agent_tasks(project_id);
    """)

    # Migrate older databases safely.
    columns = [
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(projects)"
        ).fetchall()
    ]

    if "project_json" not in columns:
        connection.execute(
            "ALTER TABLE projects ADD COLUMN project_json TEXT"
        )

    connection.commit()
    connection.close()


init_database()

# ============================================================
# 4. PROJECT STORAGE
# ============================================================

PROJECTS = {}


def clean_text(value, default=""):

    if value is None:
        return default

    value = str(value).strip()

    return value[:10000]


def safe_filename(value):

    value = clean_text(value, "file")

    value = re.sub(
        r"[^a-zA-Z0-9_.-]",
        "_",
        value
    )

    return value[:150]


def save_project(project_id, project):

    if not project_id or not isinstance(project, dict):
        raise ValueError("Invalid project data")

    project["id"] = str(project_id)

    PROJECTS[str(project_id)] = project

    connection = get_db()

    connection.execute("""
        INSERT INTO projects (
            id,
            title,
            topic,
            channel,
            language,
            duration,
            created,
            project_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT(id) DO UPDATE SET
            title = excluded.title,
            topic = excluded.topic,
            channel = excluded.channel,
            language = excluded.language,
            duration = excluded.duration,
            created = excluded.created,
            project_json = excluded.project_json
    """, (
        str(project_id),
        clean_text(project.get("title")),
        clean_text(project.get("topic")),
        clean_text(project.get("channel")),
        clean_text(project.get("language")),
        clean_text(project.get("duration")),
        clean_text(
            project.get("created")
            or datetime.now().isoformat()
        ),
        json.dumps(project, ensure_ascii=False)
    ))

    connection.commit()
    connection.close()

    return project


def get_project(project_id):

    project_id = clean_text(project_id)

    if not project_id:
        return None

    if project_id in PROJECTS:
        return PROJECTS[project_id]

    connection = get_db()

    row = connection.execute(
        "SELECT * FROM projects WHERE id = ?",
        (project_id,)
    ).fetchone()

    connection.close()

    if not row:
        return None

    try:
        if row["project_json"]:
            project = json.loads(row["project_json"])
        else:
            project = {
                "id": row["id"],
                "title": row["title"],
                "topic": row["topic"],
                "channel": row["channel"],
                "language": row["language"],
                "duration": row["duration"],
                "created": row["created"],
                "scenes": [],
                "videos": [],
                "video_clips": []
            }

    except (ValueError, TypeError):
        logger.exception("Project JSON could not be loaded")
        return None

    PROJECTS[project_id] = project

    return project


def get_all_projects():

    connection = get_db()

    rows = connection.execute("""
        SELECT id, title, topic, channel,
               language, duration, created
        FROM projects
        ORDER BY created DESC
    """).fetchall()

    connection.close()

    return [dict(row) for row in rows]


def delete_project(project_id):

    project_id = clean_text(project_id)

    if not project_id:
        return False

    connection = get_db()

    connection.execute(
        "DELETE FROM projects WHERE id = ?",
        (project_id,)
    )

    connection.execute(
        "DELETE FROM notes WHERE project_id = ?",
        (project_id,)
    )

    connection.execute(
        "DELETE FROM agent_tasks WHERE project_id = ?",
        (project_id,)
    )

    connection.commit()
    connection.close()

    PROJECTS.pop(project_id, None)

    return True


# ============================================================
# 5. JSON REQUEST HELPERS
# ============================================================

def get_json():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {}

    return data


def get_topic(data):

    return clean_text(
        data.get("topic")
        or data.get("video_topic")
        or data.get("title")
        or data.get("prompt")
        or "My New YouTube Video"
    )


# ============================================================
# 6. AI AGENT TEAM
# ============================================================

AGENTS = {

    "Master Agent": {
        "role": "Main project coordinator",
        "description": "Coordinates all creator agents."
    },

    "YouTube Agent": {
        "role": "YouTube content specialist",
        "description": "Plans YouTube videos and Shorts."
    },

    "Instagram Agent": {
        "role": "Instagram content specialist",
        "description": "Plans Instagram Reels and posts."
    },

    "Script & Story Agent": {
        "role": "Script writer",
        "description": "Creates stories, scripts and narration."
    },

    "Thumbnail & Visual Agent": {
        "role": "Visual planner",
        "description": "Creates thumbnail and image prompts."
    },

    "Audio Agent": {
        "role": "Voice and audio planner",
        "description": "Plans narration and audio scenes."
    },

    "Video Editing Agent": {
        "role": "Video production planner",
        "description": "Organizes video clips and editing."
    },

    "Planning & Research Agent": {
        "role": "Content researcher",
        "description": "Creates content calendars and research."
    }
}


AGENT_ALIASES = {

    "master": "Master Agent",
    "youtube": "YouTube Agent",
    "instagram": "Instagram Agent",
    "script": "Script & Story Agent",
    "thumbnail": "Thumbnail & Visual Agent",
    "audio": "Audio Agent",
    "video": "Video Editing Agent",
    "planning": "Planning & Research Agent"
}


def normalize_agent_name(agent_name):

    agent_name = clean_text(agent_name)

    if agent_name in AGENTS:
        return agent_name

    return AGENT_ALIASES.get(
        agent_name.lower(),
        "Master Agent"
    )


def agent_reply(agent_name, message):

    agent_name = normalize_agent_name(agent_name)

    message = clean_text(message)

    if not message:
        message = "Please help me plan my next video."

    agent = AGENTS[agent_name]

    return {
        "success": True,
        "agent": agent_name,
        "role": agent["role"],
        "message": message,
        "reply": (
            agent["description"]
            + " Your request has been received: "
            + message
        ),
        "provider": TEXT_PROVIDER,
        "created": datetime.now().isoformat()
    }


def save_agent_task(
    project_id,
    agent_name,
    task,
    result="",
    status="completed"
):

    connection = get_db()

    connection.execute("""
        INSERT INTO agent_tasks (
            project_id,
            agent_name,
            task,
            result,
            status,
            created
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        clean_text(project_id),
        normalize_agent_name(agent_name),
        clean_text(task),
        clean_text(result),
        clean_text(status),
        datetime.now().isoformat()
    ))

    connection.commit()
    connection.close()


# ============================================================
# 7. PRIVACY SECRETARY
# ============================================================

def privacy_secretary(
    category,
    message
):

    category = clean_text(category, "general")
    message = clean_text(message)

    connection = get_db()

    connection.execute("""
        INSERT INTO privacy_notes (
            category,
            message,
            created
        )
        VALUES (?, ?, ?)
    """, (
        category,
        message,
        datetime.now().isoformat()
    ))

    connection.commit()
    connection.close()

    return {
        "success": True,
        "message": "Privacy note saved."
    }


def get_privacy_notes():

    connection = get_db()

    rows = connection.execute("""
        SELECT * FROM privacy_notes
        ORDER BY id DESC
        LIMIT 100
    """).fetchall()

    connection.close()

    return [dict(row) for row in rows]


# ============================================================
# 8. VOICE ENGINE SETTINGS
# ============================================================

VOICE_OPTIONS = {

    "Hindi Male": "hi-IN-MadhurNeural",

    "Hindi Female": "hi-IN-SwaraNeural",

    "English Male": "en-US-GuyNeural",

    "English Female": "en-US-JennyNeural"
}


def get_voice_id(voice_name):

    voice_name = clean_text(
        voice_name,
        "Hindi Male"
    )

    return VOICE_OPTIONS.get(
        voice_name,
        VOICE_OPTIONS["Hindi Male"]
    )


def get_audio_path(project_id, scene_number):

    project_id = safe_filename(project_id)

    scene_number = int(scene_number)

    filename = (
        f"{project_id}_scene_{scene_number:02d}.mp3"
    )

    return AUDIO_DIR / filename


async def generate_edge_audio(
    text,
    output_path,
    voice="Hindi Male"
):

    try:
        import edge_tts

        voice_id = get_voice_id(voice)

        communicate = edge_tts.Communicate(
            text=str(text),
            voice=voice_id
        )

        await communicate.save(str(output_path))

        return {
            "success": True,
            "path": str(output_path)
        }

    except Exception as error:

        logger.exception("Voice generation failed")

        return {
            "success": False,
            "error": str(error)
        }


def generate_audio(
    text,
    output_path,
    voice="Hindi Male"
):

    return asyncio.run(
        generate_edge_audio(
            text,
            output_path,
            voice
        )
    )


# ============================================================
# END OF PART 1
# PART 2 WILL CONTINUE BELOW THIS CODE
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 2 OF 3
# PROJECT GENERATOR + CREATOR TOOLS + API ROUTES
# ============================================================

# ============================================================
# 1. SCENE PLANNER
# ============================================================

def make_scenes(topic, duration="1", language="English"):

    topic = clean_text(topic, "My Video")
    duration = str(duration)

    scene_count = {
        "1": 6,
        "3": 12,
        "5": 20,
        "10": 30
    }.get(duration, 6)

    scenes = []

    for number in range(1, scene_count + 1):

        scenes.append({
            "scene_number": number,
            "title": f"Scene {number}: {topic}",
            "text": (
                f"Welcome to scene {number}. "
                f"Today we are exploring {topic}. "
                "Let's discover something interesting together."
            ),
            "image_prompt": (
                f"Cinematic realistic visual about {topic}, "
                f"scene {number}, high quality, 16:9, "
                "no text, no watermark."
            ),
            "video_prompt": (
                f"Create a cinematic video scene about {topic}, "
                f"scene {number}, natural motion, 16:9."
            ),
            "audio_file": "",
            "video_file": ""
        })

    return scenes


def make_project_scenes(topic, duration, language):

    return make_scenes(
        topic,
        duration,
        language
    )


def get_scene_text(scene):

    if isinstance(scene, dict):
        return clean_text(
            scene.get("text")
            or scene.get("script")
            or scene.get("narration")
        )

    return clean_text(scene)


# ============================================================
# 2. PROJECT VALIDATION
# ============================================================

def project_or_error(project_id):

    project = get_project(project_id)

    if not project:

        return None, (
            jsonify({
                "success": False,
                "error": "Project not found."
            }),
            404
        )

    return project, None


# ============================================================
# 3. GENERATOR ROUTE
# ============================================================

@app.route("/generate", methods=["POST"])
def generate():

    data = get_json()

    topic = get_topic(data)

    channel = clean_text(
        data.get("channel")
        or data.get("channel_name")
        or "My YouTube Channel"
    )

    duration = str(data.get("duration", "1"))

    if duration not in ("1", "3", "5", "10"):
        duration = "1"

    language = clean_text(
        data.get("language") or "English"
    )

    voice = clean_text(
        data.get("voice") or "Hindi Male"
    )

    project_id = uuid.uuid4().hex

    scenes = make_project_scenes(
        topic,
        duration,
        language
    )

    project = {
        "id": project_id,
        "channel": channel,
        "topic": topic,
        "title": topic,
        "duration": duration,
        "language": language,
        "voice": voice,
        "scenes": scenes,
        "videos": [],
        "video_clips": [],
        "created": datetime.now().isoformat(),
        "created_at": datetime.now().isoformat(),
        "status": "Created",
        "review_status": "Not reviewed",
        "upload_status": "Not uploaded"
    }

    save_project(project_id, project)

    return jsonify({
        "success": True,
        "message": "Project created successfully.",
        "project": project
    })


# ============================================================
# 4. PROJECT ROUTES
# ============================================================

@app.route("/projects", methods=["GET"])
def projects():

    return jsonify({
        "success": True,
        "projects": get_all_projects()
    })


@app.route("/project/<project_id>", methods=["GET"])
def project_detail(project_id):

    project, error_response = project_or_error(project_id)

    if error_response:
        return error_response

    return jsonify({
        "success": True,
        "project": project
    })


@app.route("/project/<project_id>/delete", methods=["POST"])
def project_delete(project_id):

    project = get_project(project_id)

    if not project:
        return jsonify({
            "success": False,
            "error": "Project not found."
        }), 404

    delete_project(project_id)

    return jsonify({
        "success": True,
        "message": "Project deleted."
    })


# ============================================================
# 5. SCENE AUDIO GENERATOR
# ============================================================

@app.route("/project/<project_id>/scene-audio", methods=["POST"])
def scene_audio(project_id):

    project, error_response = project_or_error(project_id)

    if error_response:
        return error_response

    data = get_json()

    scene_number = data.get("scene_number")

    try:
        scene_number = int(scene_number)
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "error": "Valid scene number is required."
        }), 400

    scenes = project.get("scenes", [])

    if scene_number < 1 or scene_number > len(scenes):
        return jsonify({
            "success": False,
            "error": "Scene number is out of range."
        }), 400

    scene = scenes[scene_number - 1]

    text_value = get_scene_text(scene)

    if not text_value:
        return jsonify({
            "success": False,
            "error": "Scene narration is empty."
        }), 400

    voice = clean_text(
        data.get("voice") or project.get("voice"),
        "Hindi Male"
    )

    audio_path = get_audio_path(
        project_id,
        scene_number
    )

    result = generate_audio(
        text_value,
        audio_path,
        voice
    )

    if not result.get("success"):
        return jsonify(result), 500

    scene["audio_file"] = audio_path.name

    save_project(project_id, project)

    return jsonify({
        "success": True,
        "message": "Scene audio generated.",
        "scene_number": scene_number,
        "audio_file": audio_path.name,
        "audio_url": f"/audio/{audio_path.name}"
    })


# ============================================================
# 6. FULL PROJECT AUDIO
# ============================================================

@app.route("/project/<project_id>/generate-all-audio", methods=["POST"])
def generate_all_audio(project_id):

    project, error_response = project_or_error(project_id)

    if error_response:
        return error_response

    data = get_json()

    voice = clean_text(
        data.get("voice") or project.get("voice"),
        "Hindi Male"
    )

    generated = []

    for index, scene in enumerate(
        project.get("scenes", []),
        start=1
    ):

        text_value = get_scene_text(scene)

        if not text_value:
            continue

        audio_path = get_audio_path(
            project_id,
            index
        )

        result = generate_audio(
            text_value,
            audio_path,
            voice
        )

        if not result.get("success"):
            return jsonify({
                "success": False,
                "scene_number": index,
                "error": result.get("error")
            }), 500

        scene["audio_file"] = audio_path.name

        generated.append(audio_path.name)

    save_project(project_id, project)

    return jsonify({
        "success": True,
        "message": "Project audio generation completed.",
        "files": generated,
        "count": len(generated)
    })


# ============================================================
# 7. AUDIO FILE SERVING
# ============================================================

@app.route("/audio/<path:filename>", methods=["GET"])
def serve_audio(filename):

    return send_from_directory(
        str(AUDIO_DIR),
        safe_filename(filename)
    )


# ============================================================
# 8. AUDIO ZIP EXPORT
# ============================================================

@app.route("/project/<project_id>/audio-zip", methods=["GET"])
def audio_zip(project_id):

    project, error_response = project_or_error(project_id)

    if error_response:
        return error_response

    zip_buffer = io.BytesIO()

    added = 0

    with zipfile.ZipFile(
        zip_buffer,
        "w",
        zipfile.ZIP_DEFLATED
    ) as archive:

        for index, scene in enumerate(
            project.get("scenes", []),
            start=1
        ):

            filename = scene.get("audio_file")

            if not filename:
                continue

            path = AUDIO_DIR / safe_filename(filename)

            if path.exists() and path.is_file():

                archive.write(
                    path,
                    arcname=f"Scene_{index:02d}.mp3"
                )

                added += 1

    if added == 0:
        return jsonify({
            "success": False,
            "error": "No generated audio files found."
        }), 404

    zip_buffer.seek(0)

    return send_file(
        zip_buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{project_id}_audio.zip"
    )


# ============================================================
# 9. THUMBNAIL PROMPT
# ============================================================

@app.route("/tools/thumbnail", methods=["POST"])
def thumbnail_tool():

    data = get_json()

    topic = get_topic(data)

    prompt = (
        f"Create a professional YouTube thumbnail about {topic}. "
        "High contrast, cinematic lighting, clear main subject, "
        "professional composition, 16:9, no watermark."
    )

    return jsonify({
        "success": True,
        "topic": topic,
        "prompt": prompt,
        "image_provider": IMAGE_PROVIDER
    })


# ============================================================
# 10. IMAGE PROMPT
# ============================================================

@app.route("/tools/image-prompt", methods=["POST"])
def image_prompt_tool():

    data = get_json()

    topic = get_topic(data)

    return jsonify({
        "success": True,
        "prompt": (
            f"Photorealistic cinematic image of {topic}, "
            "detailed environment, natural lighting, "
            "professional camera composition, no text, "
            "no watermark."
        )
    })


# ============================================================
# 11. SEO GENERATOR
# ============================================================

@app.route("/tools/seo", methods=["POST"])
def seo_tool():

    data = get_json()

    topic = get_topic(data)

    words = re.findall(
        r"[\w]+",
        topic.lower()
    )

    tags = list(dict.fromkeys(words))[:15]

    return jsonify({
        "success": True,
        "title": topic,
        "description": (
            f"Discover {topic} in this video. "
            "Watch, learn and subscribe for more content."
        ),
        "tags": tags,
        "hashtags": [
            "#" + tag for tag in tags[:5]
        ]
    })


# ============================================================
# 12. SHORTS PLANNER
# ============================================================

@app.route("/tools/shorts", methods=["POST"])
def shorts_tool():

    data = get_json()

    topic = get_topic(data)

    return jsonify({
        "success": True,
        "topic": topic,
        "format": "9:16",
        "duration": "30-60 seconds",
        "script": (
            f"Here is something interesting about {topic}. "
            "Stay until the end to discover more."
        ),
        "caption": topic,
        "hashtags": [
            "#Shorts",
            "#YouTubeShorts",
            "#AI"
        ]
    })


# ============================================================
# 13. BACKGROUND MUSIC PLANNER
# ============================================================

@app.route("/tools/music", methods=["POST"])
def music_tool():

    data = get_json()

    mood = clean_text(
        data.get("mood") or "Cinematic"
    )

    return jsonify({
        "success": True,
        "mood": mood,
        "music_provider": MUSIC_PROVIDER,
        "message": (
            "Music plan created. No music file is generated "
            "unless a music provider is configured."
        )
    })


# ============================================================
# 14. CONTENT CALENDAR
# ============================================================

@app.route("/tools/calendar", methods=["POST"])
def calendar_tool():

    data = get_json()

    topic = get_topic(data)

    try:
        days = int(data.get("days", 7))
    except (TypeError, ValueError):
        days = 7

    days = max(1, min(days, 30))

    calendar = []

    for day in range(days):

        date_value = (
            datetime.now() + timedelta(days=day)
        ).strftime("%Y-%m-%d")

        calendar.append({
            "day": day + 1,
            "date": date_value,
            "topic": f"{topic} - Part {day + 1}",
            "format": (
                "Short" if day % 2 == 0
                else "Long Video"
            )
        })

    return jsonify({
        "success": True,
        "calendar": calendar
    })


# ============================================================
# 15. VILLAGE STORY MODE
# ============================================================

def village_story(topic, language="Hindi"):

    topic = clean_text(
        topic,
        "Beautiful Indian Village"
    )

    scenes = []

    story_parts = [
        "सुबह का सुंदर गाँव",
        "खेतों में मेहनत करते किसान",
        "गाँव की गलियाँ और घर",
        "परिवार और गाँव की परंपराएँ",
        "शाम का शांत वातावरण",
        "गाँव की खूबसूरत यादें"
    ]

    for index, part in enumerate(
        story_parts,
        start=1
    ):

        scenes.append({
            "scene_number": index,
            "title": part,
            "text": (
                f"{topic}। {part}। "
                "यह हमारे गाँव की सुंदर कहानी है।"
            ),
            "image_prompt": (
                f"Realistic Indian village scene, {part}, "
                "cinematic photography, 16:9, no text."
            )
        })

    return {
        "title": topic,
        "language": language,
        "scenes": scenes
    }


@app.route("/tools/village", methods=["POST"])
def village_tool():

    data = get_json()

    topic = get_topic(data)

    return jsonify({
        "success": True,
        "story": village_story(topic)
    })


# ============================================================
# 16. CREATOR ASSISTANT
# ============================================================

@app.route("/tools/assistant", methods=["POST"])
def creator_assistant():

    data = get_json()

    question = clean_text(
        data.get("question")
        or data.get("message")
    )

    if not question:
        return jsonify({
            "success": False,
            "error": "Question is required."
        }), 400

    result = agent_reply(
        "Master Agent",
        question
    )

    return jsonify(result)


# ============================================================
# 17. AGENT CHAT
# ============================================================

@app.route("/agents/chat", methods=["POST"])
def agents_chat():

    data = get_json()

    agent_name = clean_text(
        data.get("agent")
        or "master"
    )

    message = clean_text(
        data.get("message")
        or data.get("question")
    )

    if not message:
        return jsonify({
            "success": False,
            "error": "Message is required."
        }), 400

    result = agent_reply(
        agent_name,
        message
    )

    save_agent_task(
        "",
        result["agent"],
        message,
        result["reply"]
    )

    return jsonify(result)


# ============================================================
# 18. AGENT LIST
# ============================================================

@app.route("/agents", methods=["GET"])
def agents_list():

    return jsonify({
        "success": True,
        "agents": AGENTS
    })


# ============================================================
# 19. VIDEO UPLOAD
# ============================================================

@app.route("/upload-videos", methods=["POST"])
def upload_videos():

    project_id = clean_text(
        request.form.get("project_id")
    )

    if not project_id:
        return jsonify({
            "success": False,
            "error": "Project ID is required."
        }), 400

    project, error_response = project_or_error(project_id)

    if error_response:
        return error_response

    files = request.files.getlist("videos")

    if not files:
        return jsonify({
            "success": False,
            "error": "No video files selected."
        }), 400

    saved_files = []

    for index, uploaded_file in enumerate(
        files,
        start=1
    ):

        if not uploaded_file or not uploaded_file.filename:
            continue

        original_name = safe_filename(
            uploaded_file.filename
        )

        if not original_name.lower().endswith(
            (".mp4", ".mov", ".webm", ".mkv")
        ):
            continue

        filename = (
            f"{project_id}_clip_{index:02d}_"
            f"{original_name}"
        )

        destination = VIDEO_DIR / filename

        uploaded_file.save(destination)

        saved_files.append(filename)

    if not saved_files:
        return jsonify({
            "success": False,
            "error": "No valid video files uploaded."
        }), 400

    project["video_clips"] = saved_files

    save_project(project_id, project)

    return jsonify({
        "success": True,
        "message": "Videos uploaded successfully.",
        "files": saved_files
    })


# ============================================================
# 20. VIDEO FILE SERVING
# ============================================================

@app.route("/video/<path:filename>", methods=["GET"])
def serve_video(filename):

    return send_from_directory(
        str(VIDEO_DIR),
        safe_filename(filename)
    )


# ============================================================
# 21. VIDEO MERGE
# ============================================================

@app.route("/merge/<project_id>", methods=["POST"])
def merge_video(project_id):

    project, error_response = project_or_error(project_id)

    if error_response:
        return error_response

    clips = project.get("video_clips", [])

    if not clips:
        return jsonify({
            "success": False,
            "error": "No video clips uploaded."
        }), 400

    ffmpeg = shutil.which("ffmpeg")

    if not ffmpeg:
        return jsonify({
            "success": False,
            "error": "FFmpeg is not installed on this server."
        }), 500

    valid_paths = []

    for filename in clips:

        path = VIDEO_DIR / safe_filename(filename)

        if path.exists() and path.is_file():
            valid_paths.append(path)

    if not valid_paths:
        return jsonify({
            "success": False,
            "error": "No valid video files found."
        }), 404

    list_file = OUTPUT_DIR / (
        safe_filename(project_id) + "_concat.txt"
    )

    output_file = OUTPUT_DIR / (
        safe_filename(project_id) + "_final.mp4"
    )

    try:

        with open(
            list_file,
            "w",
            encoding="utf-8"
        ) as file:

            for path in valid_paths:

                safe_path = str(path.resolve()).replace(
                    "'", "'\\''"
                )

                file.write(
                    f"file '{safe_path}'\n"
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
            "-c",
            "copy",
            str(output_file)
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=600
        )

        if result.returncode != 0:

            logger.error(result.stderr[-3000:])

            return jsonify({
                "success": False,
                "error": "FFmpeg could not merge these clips."
            }), 500

        project["final_video"] = output_file.name
        project["status"] = "Video merged"

        save_project(project_id, project)

        return jsonify({
            "success": True,
            "message": "Video merge completed.",
            "final_video": output_file.name,
            "download_url": (
                f"/download/{output_file.name}"
            )
        })

    except subprocess.TimeoutExpired:

        return jsonify({
            "success": False,
            "error": "Video merge timed out."
        }), 504

    except Exception:

        logger.exception("Video merge failed")

        return jsonify({
            "success": False,
            "error": "Unexpected video merge error."
        }), 500


# ============================================================
# 22. FINAL VIDEO DOWNLOAD
# ============================================================

@app.route("/download/<path:filename>", methods=["GET"])
def download_final_video(filename):

    filename = safe_filename(filename)

    path = OUTPUT_DIR / filename

    if not path.exists() or not path.is_file():
        return jsonify({
            "success": False,
            "error": "File not found."
        }), 404

    return send_file(
        path,
        as_attachment=True,
        download_name=filename
    )


# ============================================================
# 23. PROJECT BACKUP EXPORT
# ============================================================

@app.route("/project/<project_id>/backup", methods=["GET"])
def project_backup(project_id):

    project, error_response = project_or_error(project_id)

    if error_response:
        return error_response

    buffer = io.BytesIO()

    with zipfile.ZipFile(
        buffer,
        "w",
        zipfile.ZIP_DEFLATED
    ) as archive:

        archive.writestr(
            "project.json",
            json.dumps(
                project,
                ensure_ascii=False,
                indent=2
            )
        )

        for folder in [
            AUDIO_DIR,
            VIDEO_DIR,
            IMAGE_DIR
        ]:

            for path in folder.glob("*"):

                if (
                    path.is_file()
                    and project_id in path.name
                ):

                    archive.write(
                        path,
                        arcname=f"{folder.name}/{path.name}"
                    )

    buffer.seek(0)

    return send_file(
        buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{project_id}_backup.zip"
    )


# ============================================================
# 24. PRIVACY NOTES API
# ============================================================

@app.route("/privacy/notes", methods=["GET"])
def privacy_notes_api():

    return jsonify({
        "success": True,
        "notes": get_privacy_notes()
    })


@app.route("/privacy/notes", methods=["POST"])
def privacy_notes_add():

    data = get_json()

    result = privacy_secretary(
        data.get("category", "general"),
        data.get("message", "")
    )

    return jsonify(result)


# ============================================================
# 25. HEALTH AND STATUS API
# ============================================================

@app.route("/health", methods=["GET"])
def health():

    return jsonify({
        "success": True,
        "status": "healthy",
        "app": APP_NAME,
        "version": APP_VERSION,
        "database": "connected",
        "text_provider": TEXT_PROVIDER,
        "image_provider": IMAGE_PROVIDER,
        "music_provider": MUSIC_PROVIDER,
        "video_provider": VIDEO_PROVIDER,
        "timestamp": datetime.now().isoformat()
    })


@app.route("/api/status", methods=["GET"])
def api_status():

    return jsonify({
        "success": True,
        "app": APP_NAME,
        "version": APP_VERSION,
        "agents": len(AGENTS),
        "projects": len(get_all_projects()),
        "voice_options": list(VOICE_OPTIONS.keys()),
        "features": [
            "Project Generator",
            "Scene Planner",
            "Voice Studio",
            "Audio ZIP",
            "Thumbnail",
            "Image Prompt",
            "SEO",
            "Shorts",
            "Music Planner",
            "Calendar",
            "Village Story",
            "Creator Assistant",
            "Agent Chat",
            "Video Upload",
            "Video Merge",
            "Project Backup",
            "Privacy Secretary"
        ]
    })


# ============================================================
# END OF PART 2
# PART 3 WILL CONTAIN THE DASHBOARD HTML + JAVASCRIPT
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 3 OF 3
# COMPLETE DASHBOARD + HTML + JAVASCRIPT
# ============================================================

# ============================================================
# 1. MAIN DASHBOARD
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
    background: #101522;
    color: #f1f5f9;
    font-family: Arial, sans-serif;
}

header {
    padding: 22px 15px;
    text-align: center;
    background: linear-gradient(120deg,#182c50,#40266c);
}

header h1 {
    margin: 0;
    font-size: 25px;
}

header p {
    color: #cbd5e1;
    font-size: 13px;
}

.container {
    max-width: 1100px;
    margin: auto;
    padding: 14px;
}

.card {
    background: #1c2638;
    border: 1px solid #344258;
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 15px;
}

h2 {
    font-size: 19px;
    margin-top: 0;
    color: #93c5fd;
}

h3 {
    font-size: 15px;
}

input, select, textarea {
    width: 100%;
    background: #101827;
    color: white;
    border: 1px solid #475569;
    border-radius: 7px;
    padding: 12px;
    margin: 7px 0 12px;
    font-size: 14px;
}

textarea {
    min-height: 90px;
    resize: vertical;
}

button {
    background: #2563eb;
    color: white;
    border: 0;
    padding: 11px 14px;
    border-radius: 7px;
    margin: 4px 3px 4px 0;
    font-size: 13px;
    cursor: pointer;
}

button.secondary {
    background: #475569;
}

button.green {
    background: #15803d;
}

button.orange {
    background: #b45309;
}

button.red {
    background: #b91c1c;
}

button:disabled {
    opacity: .5;
    cursor: not-allowed;
}

.grid {
    display: grid;
    grid-template-columns: repeat(auto-fit,minmax(220px,1fr));
    gap: 12px;
}

.result {
    background: #0b1220;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 12px;
    margin-top: 12px;
    overflow-wrap: anywhere;
}

.small {
    color: #94a3b8;
    font-size: 12px;
}

.status {
    padding: 10px;
    border-radius: 7px;
    background: #172554;
    margin: 10px 0;
    overflow-wrap: anywhere;
}

.scene {
    border: 1px solid #475569;
    padding: 12px;
    border-radius: 8px;
    margin: 10px 0;
}

.scene p {
    line-height: 1.5;
}

audio {
    width: 100%;
    margin-top: 8px;
}

footer {
    text-align: center;
    color: #94a3b8;
    padding: 25px;
    font-size: 12px;
}

@media(max-width:500px) {
    header h1 {
        font-size: 21px;
    }

    .container {
        padding: 9px;
    }

    .card {
        padding: 12px;
    }

    button {
        margin-bottom: 7px;
    }
}
</style>
</head>

<body>

<header>
    <h1>🎬 YouTube AI Studio PRO</h1>
    <p>Script • Scenes • Voice • Clips • Editing • Export</p>
    <p>All-in-One Creator Automation Dashboard</p>
</header>

<div class="container">

<div class="status" id="status">
    Welcome! Your Creator Studio is ready.
</div>

<!-- GENERATOR -->

<div class="card">
<h2>🚀 AI Script & Project Generator</h2>

<label>Channel Name</label>
<input id="channel" placeholder="My YouTube Channel">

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
<option>English</option>
<option>Hindi</option>
</select>
</div>

<div>
<label>Voice</label>
<select id="voice">
<option>Hindi Male</option>
<option>Hindi Female</option>
<option>English Male</option>
<option>English Female</option>
</select>
</div>

</div>

<button class="green" onclick="generateProject()">
Create New Project
</button>

<div id="generatorResult" class="result">
No project created yet.
</div>
</div>

<!-- PROJECTS -->

<div class="card">
<h2>📁 Project Manager</h2>
<button onclick="loadProjects()">Refresh Projects</button>
<div id="projectsList" class="result">
Click Refresh Projects to load saved projects.
</div>
</div>

<!-- SCENES -->

<div class="card">
<h2>🎬 Scene Planner & Voice Studio</h2>
<p class="small">Select a project to generate scene narration audio.</p>

<input id="sceneProject" placeholder="Project ID">

<button onclick="loadProject()">
Load Project Scenes
</button>

<button class="green" onclick="generateAllAudio()">
Generate All Scene Audio
</button>

<div id="sceneResult" class="result">
Project scenes will appear here.
</div>
</div>

<!-- AUDIO -->

<div class="card">
<h2>🔊 All Audio ZIP Export</h2>
<input id="audioProject" placeholder="Project ID">
<button onclick="downloadAudioZip()">
Download Audio ZIP
</button>
</div>

<!-- THUMBNAIL -->

<div class="card">
<h2>🖼️ Thumbnail Generator</h2>
<textarea id="thumbnailTopic" placeholder="Thumbnail topic"></textarea>
<button onclick="makeThumbnail()">Create Thumbnail Prompt</button>
<div id="thumbnailResult" class="result"></div>
</div>

<!-- IMAGE PROMPT -->

<div class="card">
<h2>🎨 Image Prompt Studio</h2>
<textarea id="imageTopic" placeholder="Describe your image topic"></textarea>
<button onclick="makeImagePrompt()">Generate Image Prompt</button>
<div id="imageResult" class="result"></div>
</div>

<!-- SEO -->

<div class="card">
<h2>🔍 YouTube SEO Studio</h2>
<textarea id="seoTopic" placeholder="Enter video topic"></textarea>
<button onclick="makeSEO()">Generate SEO</button>
<div id="seoResult" class="result"></div>
</div>

<!-- SHORTS -->

<div class="card">
<h2>📱 YouTube Shorts Planner</h2>
<textarea id="shortsTopic" placeholder="Shorts topic"></textarea>
<button onclick="makeShorts()">Create Shorts Plan</button>
<div id="shortsResult" class="result"></div>
</div>

<!-- MUSIC -->

<div class="card">
<h2>🎵 Background Music Planner</h2>
<select id="musicMood">
<option>Cinematic</option>
<option>Emotional</option>
<option>Peaceful</option>
<option>Energetic</option>
<option>Inspirational</option>
</select>
<button onclick="makeMusicPlan()">Create Music Plan</button>
<div id="musicResult" class="result"></div>
</div>

<!-- CALENDAR -->

<div class="card">
<h2>📅 Content Calendar</h2>
<textarea id="calendarTopic" placeholder="Channel content topic"></textarea>

<select id="calendarDays">
<option value="7">7 Days</option>
<option value="10">10 Days</option>
<option value="30">30 Days</option>
</select>

<button onclick="makeCalendar()">Generate Calendar</button>
<div id="calendarResult" class="result"></div>
</div>

<!-- VILLAGE STORY -->

<div class="card">
<h2>🌾 Village Story Mode</h2>
<textarea id="villageTopic" placeholder="My Beautiful Indian Village"></textarea>
<button onclick="makeVillageStory()">Create Village Story</button>
<div id="villageResult" class="result"></div>
</div>

<!-- CREATOR ASSISTANT -->

<div class="card">
<h2>🤖 Creator Assistant</h2>
<textarea id="assistantQuestion" placeholder="Ask your creator assistant"></textarea>
<button onclick="askAssistant()">Ask Assistant</button>
<div id="assistantResult" class="result"></div>
</div>

<!-- AGENTS -->

<div class="card">
<h2>👥 AI Agent Team</h2>

<label>Select Agent</label>
<select id="agentName">
<option value="master">Master Agent</option>
<option value="youtube">YouTube Agent</option>
<option value="instagram">Instagram Agent</option>
<option value="script">Script & Story Agent</option>
<option value="thumbnail">Thumbnail & Visual Agent</option>
<option value="audio">Audio Agent</option>
<option value="video">Video Editing Agent</option>
<option value="planning">Planning & Research Agent</option>
</select>

<textarea id="agentMessage" placeholder="Write your task for the selected agent"></textarea>

<button onclick="chatAgent()">Send Task</button>
<div id="agentResult" class="result"></div>
</div>

<!-- VIDEO UPLOAD -->

<div class="card">
<h2>🎞️ Video Upload & Scene Organizer</h2>

<p class="small">
Select your project and video clips. Files are uploaded only after you press the button.
</p>

<input id="uploadProject" placeholder="Project ID">

<input id="videoFiles" type="file" multiple accept="video/*">

<button class="orange" onclick="uploadVideos()">
Upload Selected Videos
</button>

<div id="uploadResult" class="result"></div>
</div>

<!-- VIDEO MERGE -->

<div class="card">
<h2>🎬 Final Video Export</h2>

<input id="mergeProject" placeholder="Project ID">

<button class="green" onclick="mergeVideo()">
Merge Uploaded Video Clips
</button>

<div id="mergeResult" class="result"></div>
</div>

<!-- BACKUP -->

<div class="card">
<h2>💾 Project Backup</h2>

<input id="backupProject" placeholder="Project ID">

<button onclick="downloadBackup()">
Download Project Backup
</button>

</div>

<!-- PRIVACY -->

<div class="card">
<h2>🔐 Privacy Secretary</h2>

<input id="privacyCategory" placeholder="Category">

<textarea id="privacyMessage" placeholder="Privacy note"></textarea>

<button onclick="savePrivacy()">Save Privacy Note</button>
<button class="secondary" onclick="loadPrivacy()">View Privacy Notes</button>

<div id="privacyResult" class="result"></div>
</div>

<!-- SYSTEM -->

<div class="card">
<h2>⚙️ System Health</h2>

<button onclick="checkHealth()">Check Health</button>
<button class="secondary" onclick="checkStatus()">API Status</button>

<div id="healthResult" class="result"></div>
</div>

</div>

<footer>
YouTube AI Studio PRO<br>
Manual approval required before external publishing.<br>
No automatic YouTube or Instagram uploads.
</footer>

<script>

let currentProjectId = "";

function setStatus(message) {
    document.getElementById("status").textContent = message;
}

function show(id, value) {
    const element = document.getElementById(id);
    element.textContent =
        typeof value === "string"
        ? value
        : JSON.stringify(value, null, 2);
}

async function api(url, options = {}) {

    const response = await fetch(url, options);

    const data = await response.json().catch(() => ({
        success: false,
        error: "Server returned an invalid response."
    }));

    if (!response.ok || data.success === false) {
        throw new Error(data.error || "Request failed.");
    }

    return data;
}

function jsonOptions(data) {

    return {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    };
}

async function generateProject() {

    const topic = document.getElementById("topic").value.trim();

    if (!topic) {
        alert("Please enter a video topic.");
        return;
    }

    setStatus("Creating your project...");

    try {

        const data = await api(
            "/generate",
            jsonOptions({
                channel: document.getElementById("channel").value,
                topic: topic,
                duration: document.getElementById("duration").value,
                language: document.getElementById("language").value,
                voice: document.getElementById("voice").value
            })
        );

        currentProjectId = data.project.id;

        document.getElementById("sceneProject").value = currentProjectId;
        document.getElementById("audioProject").value = currentProjectId;
        document.getElementById("uploadProject").value = currentProjectId;
        document.getElementById("mergeProject").value = currentProjectId;
        document.getElementById("backupProject").value = currentProjectId;

        show("generatorResult", data.project);

        setStatus("Project created successfully.");

        loadProjects();

    } catch (error) {

        show("generatorResult", error.message);
        setStatus("Project creation failed.");
    }
}

async function loadProjects() {

    try {

        const data = await api("/projects");

        const element = document.getElementById("projectsList");

        element.innerHTML = "";

        if (!data.projects.length) {
            element.textContent = "No projects found.";
            return;
        }

        data.projects.forEach(project => {

            const card = document.createElement("div");
            card.className = "scene";

            const title = document.createElement("strong");
            title.textContent = project.title || project.topic;

            const details = document.createElement("p");
            details.textContent =
                "Project ID: " + project.id +
                " | Duration: " + project.duration;

            const button = document.createElement("button");
            button.textContent = "Open Project";

            button.onclick = () => {

                currentProjectId = project.id;

                document.getElementById("sceneProject").value = project.id;
                document.getElementById("audioProject").value = project.id;
                document.getElementById("uploadProject").value = project.id;
                document.getElementById("mergeProject").value = project.id;
                document.getElementById("backupProject").value = project.id;

                loadProject();
            };

            card.append(title, details, button);
            element.appendChild(card);
        });

    } catch (error) {

        show("projectsList", error.message);
    }
}

async function loadProject() {

    const id = document.getElementById("sceneProject").value.trim();

    if (!id) {
        alert("Enter Project ID.");
        return;
    }

    try {

        const data = await api("/project/" + encodeURIComponent(id));

        currentProjectId = id;

        const element = document.getElementById("sceneResult");

        element.innerHTML = "";

        const scenes = data.project.scenes || [];

        scenes.forEach((scene, index) => {

            const card = document.createElement("div");
            card.className = "scene";

            const heading = document.createElement("h3");
            heading.textContent =
                "Scene " + (index + 1) + ": " + scene.title;

            const narration = document.createElement("p");
            narration.textContent = scene.text || "";

            const button = document.createElement("button");
            button.textContent = "Generate Scene Audio";

            button.onclick = () => generateSceneAudio(id, index + 1);

            card.append(heading, narration, button);

            if (scene.audio_file) {

                const audio = document.createElement("audio");
                audio.controls = true;
                audio.src = "/audio/" + encodeURIComponent(scene.audio_file);

                card.appendChild(audio);
            }

            element.appendChild(card);
        });

        if (!scenes.length) {
            element.textContent = "No scenes found.";
        }

        setStatus("Project loaded.");

    } catch (error) {

        show("sceneResult", error.message);
    }
}

async function generateSceneAudio(id, number) {

    try {

        setStatus("Generating scene audio...");

        await api(
            "/project/" + encodeURIComponent(id) + "/scene-audio",
            jsonOptions({
                scene_number: number,
                voice: document.getElementById("voice").value
            })
        );

        setStatus("Scene audio generated.");

        loadProject();

    } catch (error) {

        setStatus(error.message);
    }
}

async function generateAllAudio() {

    const id = document.getElementById("sceneProject").value.trim();

    if (!id) {
        alert("Enter Project ID.");
        return;
    }

    try {

        setStatus("Generating all audio. Please wait...");

        const data = await api(
            "/project/" + encodeURIComponent(id) + "/generate-all-audio",
            jsonOptions({
                voice: document.getElementById("voice").value
            })
        );

        show("sceneResult", data);

        setStatus("All available scene audio generated.");

        loadProject();

    } catch (error) {

        show("sceneResult", error.message);
        setStatus("Audio generation failed.");
    }
}

function downloadAudioZip() {

    const id = document.getElementById("audioProject").value.trim();

    if (!id) {
        alert("Enter Project ID.");
        return;
    }

    window.location.href =
        "/project/" + encodeURIComponent(id) + "/audio-zip";
}

async function makeThumbnail() {

    try {

        const data = await api(
            "/tools/thumbnail",
            jsonOptions({
                topic: document.getElementById("thumbnailTopic").value
            })
        );

        show("thumbnailResult", data);

    } catch (error) {
        show("thumbnailResult", error.message);
    }
}

async function makeImagePrompt() {

    try {

        const data = await api(
            "/tools/image-prompt",
            jsonOptions({
                topic: document.getElementById("imageTopic").value
            })
        );

        show("imageResult", data);

    } catch (error) {
        show("imageResult", error.message);
    }
}

async function makeSEO() {

    try {

        const data = await api(
            "/tools/seo",
            jsonOptions({
                topic: document.getElementById("seoTopic").value
            })
        );

        show("seoResult", data);

    } catch (error) {
        show("seoResult", error.message);
    }
}

async function makeShorts() {

    try {

        const data = await api(
            "/tools/shorts",
            jsonOptions({
                topic: document.getElementById("shortsTopic").value
            })
        );

        show("shortsResult", data);

    } catch (error) {
        show("shortsResult", error.message);
    }
}

async function makeMusicPlan() {

    try {

        const data = await api(
            "/tools/music",
            jsonOptions({
                mood: document.getElementById("musicMood").value
            })
        );

        show("musicResult", data);

    } catch (error) {
        show("musicResult", error.message);
    }
}

async function makeCalendar() {

    try {

        const data = await api(
            "/tools/calendar",
            jsonOptions({
                topic: document.getElementById("calendarTopic").value,
                days: document.getElementById("calendarDays").value
            })
        );

        show("calendarResult", data.calendar);

    } catch (error) {
        show("calendarResult", error.message);
    }
}

async function makeVillageStory() {

    try {

        const data = await api(
            "/tools/village",
            jsonOptions({
                topic: document.getElementById("villageTopic").value
            })
        );

        show("villageResult", data.story);

    } catch (error) {
        show("villageResult", error.message);
    }
}

async function askAssistant() {

    try {

        const data = await api(
            "/tools/assistant",
            jsonOptions({
                question: document.getElementById("assistantQuestion").value
            })
        );

        show("assistantResult", data);

    } catch (error) {
        show("assistantResult", error.message);
    }
}

async function chatAgent() {

    try {

        const data = await api(
            "/agents/chat",
            jsonOptions({
                agent: document.getElementById("agentName").value,
                message: document.getElementById("agentMessage").value
            })
        );

        show("agentResult", data);

    } catch (error) {
        show("agentResult", error.message);
    }
}

async function uploadVideos() {

    const id = document.getElementById("uploadProject").value.trim();

    const files = document.getElementById("videoFiles").files;

    if (!id || !files.length) {
        alert("Enter Project ID and select video files.");
        return;
    }

    if (!confirm("Upload the selected video files to this project?")) {
        return;
    }

    const form = new FormData();

    form.append("project_id", id);

    for (const file of files) {
        form.append("videos", file);
    }

    try {

        setStatus("Uploading selected videos...");

        const data = await api(
            "/upload-videos",
            {
                method: "POST",
                body: form
            }
        );

        show("uploadResult", data);

        setStatus("Video upload completed.");

    } catch (error) {

        show("uploadResult", error.message);
        setStatus("Video upload failed.");
    }
}

async function mergeVideo() {

    const id = document.getElementById("mergeProject").value.trim();

    if (!id) {
        alert("Enter Project ID.");
        return;
    }

    if (!confirm("Merge uploaded video clips into one video?")) {
        return;
    }

    try {

        setStatus("Merging video clips...");

        const data = await api(
            "/merge/" + encodeURIComponent(id),
            jsonOptions({})
        );

        const element = document.getElementById("mergeResult");

        element.innerHTML = "";

        const message = document.createElement("p");
        message.textContent = data.message;

        const link = document.createElement("a");
        link.href = data.download_url;
        link.textContent = "Download Final Video";
        link.style.color = "#93c5fd";
        link.download = "";

        element.append(message, link);

        setStatus("Video merge completed.");

    } catch (error) {

        show("mergeResult", error.message);
        setStatus("Video merge failed.");
    }
}

function downloadBackup() {

    const id = document.getElementById("backupProject").value.trim();

    if (!id) {
        alert("Enter Project ID.");
        return;
    }

    window.location.href =
        "/project/" + encodeURIComponent(id) + "/backup";
}

async function savePrivacy() {

    try {

        const data = await api(
            "/privacy/notes",
            jsonOptions({
                category: document.getElementById("privacyCategory").value,
                message: document.getElementById("privacyMessage").value
            })
        );

        show("privacyResult", data);

    } catch (error) {
        show("privacyResult", error.message);
    }
}

async function loadPrivacy() {

    try {

        const data = await api("/privacy/notes");

        show("privacyResult", data.notes);

    } catch (error) {
        show("privacyResult", error.message);
    }
}

async function checkHealth() {

    try {

        const data = await api("/health");

        show("healthResult", data);

    } catch (error) {
        show("healthResult", error.message);
    }
}

async function checkStatus() {

    try {

        const data = await api("/api/status");

        show("healthResult", data);

    } catch (error) {
        show("healthResult", error.message);
    }
}

</script>

</body>
</html>
"""


# ============================================================
# 2. HOME PAGE ROUTE
# ============================================================

@app.route("/", methods=["GET"])
def home():

    return render_template_string(
        DASHBOARD_HTML
    )


# ============================================================
# 3. ROOT HEALTH CHECK
# ============================================================

@app.route("/favicon.ico", methods=["GET"])
def favicon():

    return "", 204


# ============================================================
# 4. APPLICATION STARTUP
# ============================================================

if __name__ == "__main__":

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
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# ============================================================
