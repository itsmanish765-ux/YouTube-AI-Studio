# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 1 OF 10
# BASE SETUP + DATABASE + 10 AGENTS + PRIVACY + VOICE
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
import secrets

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

for folder in (
    DATA_DIR,
    AUDIO_DIR,
    VIDEO_DIR,
    IMAGE_DIR,
    OUTPUT_DIR,
    BACKUP_DIR,
    UPLOAD_DIR
):
    folder.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "youtube_studio.db"

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
app.config["JSON_SORT_KEYS"] = False
app.config["JSON_AS_ASCII"] = False

app.secret_key = (
    os.environ.get("SECRET_KEY")
    or secrets.token_hex(32)
)

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("youtube_ai_studio")

APP_NAME = "YouTube AI Studio PRO"
APP_VERSION = "10.0"

# ============================================================
# 2. AUDIENCE AND PROVIDER SETTINGS
# ============================================================

PRIMARY_AUDIENCE = "USA"
SECONDARY_AUDIENCE = "India"

DEFAULT_LANGUAGE = "English"
DEFAULT_REGION = "United States"
DEFAULT_TIMEZONE = "America/New_York"

TEXT_PROVIDER = os.environ.get(
    "TEXT_PROVIDER", "template"
)

IMAGE_PROVIDER = os.environ.get(
    "IMAGE_PROVIDER", "not_configured"
)

MUSIC_PROVIDER = os.environ.get(
    "MUSIC_PROVIDER", "not_configured"
)

VIDEO_PROVIDER = os.environ.get(
    "VIDEO_PROVIDER", "not_configured"
)

# External publishing is disabled until the user
# explicitly approves it and platform authorization exists.
PUBLISHING_ENABLED = False
REQUIRE_USER_APPROVAL = True

# ============================================================
# 3. DATABASE CONNECTION
# ============================================================

def get_db():

    connection = sqlite3.connect(
        str(DB_PATH),
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=30000")

    return connection


def init_database():

    connection = get_db()

    try:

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

            CREATE TABLE IF NOT EXISTS approval_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                platform TEXT,
                approved INTEGER DEFAULT 0,
                created TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_projects_created
            ON projects(created);

            CREATE INDEX IF NOT EXISTS idx_tasks_project
            ON agent_tasks(project_id);
        """)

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

    finally:
        connection.close()


init_database()

# ============================================================
# 4. COMMON HELPERS
# ============================================================

PROJECTS = {}


def clean_text(value, default=""):

    if value is None:
        return default

    return str(value).strip()[:10000]


def safe_filename(value):

    value = clean_text(value, "file")

    value = re.sub(
        r"[^a-zA-Z0-9_.-]",
        "_",
        value
    )

    value = value[:150].strip(".")

    if value in ("", ".", ".."):
        return "file"

    return value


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
# 5. PROJECT STORAGE
# ============================================================

def save_project(project_id, project):

    if not project_id or not isinstance(project, dict):
        raise ValueError("Invalid project data")

    project["id"] = str(project_id)

    PROJECTS[str(project_id)] = project

    connection = get_db()

    try:

        connection.execute("""
            INSERT INTO projects (
                id, title, topic, channel,
                language, duration, created, project_json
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

    finally:
        connection.close()

    return project


def get_project(project_id):

    project_id = clean_text(project_id)

    if not project_id:
        return None

    connection = get_db()

    try:

        row = connection.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

    finally:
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

    try:

        rows = connection.execute("""
            SELECT id, title, topic, channel,
                   language, duration, created
            FROM projects
            ORDER BY created DESC
        """).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


def delete_project(project_id):

    project_id = clean_text(project_id)

    if not project_id:
        return False

    connection = get_db()

    try:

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

    finally:
        connection.close()

    PROJECTS.pop(project_id, None)

    return True


# ============================================================
# 6. TEN AGENT TEAM
# ============================================================

AGENTS = {

    "Master Agent 1": {
        "role": "Chief Project Coordinator",
        "description": "Coordinates the complete creator workflow."
    },

    "Master Agent 2": {
        "role": "Quality and Approval Manager",
        "description": "Checks project quality and approval status."
    },

    "YouTube Agent": {
        "role": "YouTube Specialist",
        "description": "Plans USA-focused YouTube videos and Shorts."
    },

    "Instagram Agent": {
        "role": "Instagram Specialist",
        "description": "Prepares Instagram Reels and post drafts."
    },

    "Facebook Agent": {
        "role": "Facebook Specialist",
        "description": "Prepares Facebook video and post drafts."
    },

    "Script Agent": {
        "role": "Script Writer",
        "description": "Plans narration and video scripts."
    },

    "Scene Agent": {
        "role": "Scene Planner",
        "description": "Organizes scenes and visual prompts."
    },

    "Voice Agent": {
        "role": "Voice Production Specialist",
        "description": "Plans scene narration and voice generation."
    },

    "Visual Agent": {
        "role": "Visual Production Specialist",
        "description": "Prepares image and thumbnail prompts."
    },

    "Editor Agent": {
        "role": "Video Editor",
        "description": "Organizes clips, audio and final export."
    }
}


AGENT_ALIASES = {
    "master": "Master Agent 1",
    "master1": "Master Agent 1",
    "master2": "Master Agent 2",
    "youtube": "YouTube Agent",
    "instagram": "Instagram Agent",
    "facebook": "Facebook Agent",
    "script": "Script Agent",
    "scene": "Scene Agent",
    "voice": "Voice Agent",
    "visual": "Visual Agent",
    "editor": "Editor Agent"
}


def normalize_agent_name(agent_name):

    agent_name = clean_text(agent_name)

    if agent_name in AGENTS:
        return agent_name

    return AGENT_ALIASES.get(
        agent_name.lower(),
        "Master Agent 1"
    )


def agent_reply(agent_name, message):

    agent_name = normalize_agent_name(agent_name)

    message = clean_text(message)

    if not message:
        message = "Please help with my creator project."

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

    try:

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

    finally:
        connection.close()


# ============================================================
# 7. PRIVACY AND USER APPROVAL
# ============================================================

def privacy_secretary(category, message):

    category = clean_text(category, "general")
    message = clean_text(message)

    connection = get_db()

    try:

        connection.execute("""
            INSERT INTO privacy_notes (
                category, message, created
            )
            VALUES (?, ?, ?)
        """, (
            category,
            message,
            datetime.now().isoformat()
        ))

        connection.commit()

    finally:
        connection.close()

    return {
        "success": True,
        "message": "Privacy note saved."
    }


def get_privacy_notes():

    connection = get_db()

    try:

        rows = connection.execute("""
            SELECT * FROM privacy_notes
            ORDER BY id DESC
            LIMIT 100
        """).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


def publishing_allowed(project_id, platform):

    # External publishing stays blocked until a later
    # approval workflow and platform authorization exist.
    if not PUBLISHING_ENABLED:
        return False

    if REQUIRE_USER_APPROVAL:
        connection = get_db()

        try:
            row = connection.execute("""
                SELECT approved
                FROM approval_log
                WHERE project_id = ? AND platform = ?
                ORDER BY id DESC
                LIMIT 1
            """, (project_id, platform)).fetchone()

            return bool(row and row["approved"] == 1)

        finally:
            connection.close()

    return True


# ============================================================
# 8. VOICE ENGINE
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
        "English Male"
    )

    return VOICE_OPTIONS.get(
        voice_name,
        VOICE_OPTIONS["English Male"]
    )


def get_audio_path(project_id, scene_number):

    project_id = safe_filename(project_id)
    scene_number = int(scene_number)

    if scene_number < 1:
        raise ValueError("Scene number must be positive")

    filename = (
        f"{project_id}_scene_{scene_number:02d}.mp3"
    )

    return AUDIO_DIR / filename


async def generate_edge_audio(
    text,
    output_path,
    voice="English Male"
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
    voice="English Male"
):

    return asyncio.run(
        generate_edge_audio(
            text,
            output_path,
            voice
        )
    )


# ============================================================
# END OF PART 1 OF 10
# PART 2 WILL CONTINUE BELOW THIS CODE
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# PART 2 OF 10
# API ROUTES + PROJECT GENERATOR + SCENE PLANNER
# ============================================================

def make_video_script(topic, channel_name, language="English",
                      duration=1, audience="USA"):
    """Create a structured starter script for a video project."""

    topic = str(topic or "").strip()
    channel_name = str(channel_name or "My YouTube Channel").strip()

    if not topic:
        topic = "AI and Future Technology"

    try:
        minutes = int(duration)
    except (TypeError, ValueError):
        minutes = 1

    if minutes not in (1, 3, 5, 10):
        minutes = 1

    scene_count = minutes * 6

    if language.lower().startswith("h"):
        intro = (
            f"आज हम जानेंगे: {topic}। "
            "इस वीडियो में आपको आसान भाषा में महत्वपूर्ण जानकारी मिलेगी।"
        )
        outro = (
            "वीडियो देखने के लिए धन्यवाद। "
            "ऐसी ही जानकारी के लिए चैनल को फॉलो करें।"
        )
    else:
        intro = (
            f"Welcome to {channel_name}. "
            f"Today, we are exploring {topic}. "
            "Let's understand what it means and why it matters."
        )
        outro = (
            "Thanks for watching. "
            "Subscribe for more clear and useful technology videos."
        )

    sections = [
        "Introduction",
        "Background",
        "How It Works",
        "Key Features",
        "Real World Uses",
        "Benefits",
        "Challenges",
        "Future Possibilities",
        "Important Takeaways",
        "Conclusion"
    ]

    scenes = []

    for index in range(scene_count):
        section = sections[index % len(sections)]

        if language.lower().startswith("h"):
            narration = (
                f"{intro} "
                f"अब हम {topic} के बारे में "
                f"जानकारी के भाग {index + 1} को समझेंगे। "
                f"इस भाग का विषय है: {section}। "
                "इस जानकारी को समझने के लिए उदाहरणों और "
                "आसान शब्दों पर ध्यान दें।"
            )
            visual_prompt = (
                f"Cinematic educational visuals about {topic}, "
                f"showing {section}, realistic technology environment, "
                "professional documentary style, no text, no watermark."
            )
        else:
            narration = (
                f"{intro} "
                f"In this section, we explore {section} "
                f"as it relates to {topic}. "
                "Consider the practical examples, possible uses, "
                "and the questions this technology raises. "
                "The goal is to understand the subject clearly."
            )
            visual_prompt = (
                f"Cinematic documentary scene about {topic}, "
                f"visual focus on {section}, modern technology, "
                "realistic lighting, professional composition, "
                "no text, no watermark."
            )

        scenes.append({
            "scene_number": index + 1,
            "title": section,
            "narration": narration,
            "visual_prompt": visual_prompt,
            "audio_file": "",
            "video_file": "",
            "status": "planned"
        })

    scenes[-1]["narration"] += " " + outro

    return {
        "topic": topic,
        "channel_name": channel_name,
        "language": language,
        "duration_minutes": minutes,
        "scene_count": scene_count,
        "audience": audience,
        "script_intro": intro,
        "script_outro": outro,
        "scenes": scenes
    }


def build_project_data(payload):
    """Validate user input and prepare a complete project structure."""

    topic = str(
        payload.get("topic")
        or payload.get("video_topic")
        or ""
    ).strip()

    if not topic:
        raise ValueError("Please enter a video topic.")

    channel_name = str(
        payload.get("channel_name")
        or payload.get("channel")
        or "My YouTube Channel"
    ).strip()

    language = str(payload.get("language") or "English").strip()
    if language.lower() not in ("english", "hindi"):
        language = "English"

    duration = payload.get("duration", 1)

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        duration = 1

    if duration not in (1, 3, 5, 10):
        duration = 1

    audience = str(payload.get("audience") or "USA").strip()

    script_data = make_video_script(
        topic=topic,
        channel_name=channel_name,
        language=language,
        duration=duration,
        audience=audience
    )

    project_id = uuid.uuid4().hex

    project = {
        "id": project_id,
        "title": topic,
        "topic": topic,
        "channel_name": channel_name,
        "language": language,
        "duration": duration,
        "audience": audience,
        "primary_market": "USA",
        "secondary_market": "India",
        "timezone": "America/New_York",
        "created_at": datetime.utcnow().isoformat(),
        "status": "created",
        "script": script_data["script_intro"] + "\n\n" +
                  "\n\n".join(
                      scene["narration"]
                      for scene in script_data["scenes"]
                  ) + "\n\n" + script_data["script_outro"],
        "scenes": script_data["scenes"],
        "voice": {
            "language": language,
            "gender": "Female",
            "voice_id": (
                VOICE_OPTIONS["English Female"]
                if language == "English"
                else VOICE_OPTIONS["Hindi Female"]
            )
        },
        "platforms": {
            "youtube": True,
            "instagram": True,
            "facebook": True
        },
        "publishing": {
            "enabled": False,
            "requires_user_approval": True
        },
        "exports": {
            "audio_zip": "",
            "final_video": ""
        }
    }

    return project


@app.route("/health", methods=["GET"])
def health_check():
    return {
        "application": "YouTube AI Studio PRO",
        "status": "healthy",
        "success": True,
        "time": datetime.utcnow().isoformat()
    }, 200


@app.route("/api/status", methods=["GET"])
def api_status():
    return {
        "success": True,
        "application": "YouTube AI Studio PRO",
        "audience": {
            "primary": "USA",
            "secondary": "India",
            "timezone": "America/New_York"
        },
        "agents": [
            "Master Agent 1",
            "Master Agent 2",
            "YouTube Agent",
            "Instagram Agent",
            "Facebook Agent",
            "Script Agent",
            "Scene Agent",
            "Voice Agent",
            "Visual Agent",
            "Editor Agent"
        ],
        "voice_options": [
            "Hindi Male",
            "Hindi Female",
            "English Male",
            "English Female"
        ],
        "publishing_enabled": publishing_allowed(),
        "manual_approval_required": True
    }, 200


@app.route("/generate", methods=["POST"])
@app.route("/api/generate", methods=["POST"])
def generate_project():
    try:
        payload = request.get_json(silent=True)

        if not isinstance(payload, dict):
            payload = request.form.to_dict()

        project = build_project_data(payload)

        save_project(project["id"], project)

        save_agent_task(
            "Master Agent 1",
            "project_generation",
            {
                "project_id": project["id"],
                "topic": project["topic"],
                "audience": project["audience"]
            }
        )

        return {
            "success": True,
            "message": "Project created successfully.",
            "project_id": project["id"],
            "project": project
        }, 201

    except ValueError as error:
        return {
            "success": False,
            "error": str(error)
        }, 400

    except Exception as error:
        app.logger.exception("Project generation failed")
        return {
            "success": False,
            "error": "Project generation failed.",
            "details": str(error)
        }, 500


@app.route("/projects", methods=["GET"])
@app.route("/api/projects", methods=["GET"])
def list_projects():
    try:
        projects = get_all_projects()

        return {
            "success": True,
            "count": len(projects),
            "projects": projects
        }, 200

    except Exception as error:
        app.logger.exception("Project list failed")
        return {
            "success": False,
            "error": "Could not load projects.",
            "details": str(error)
        }, 500


@app.route("/project/<project_id>", methods=["GET"])
@app.route("/api/project/<project_id>", methods=["GET"])
def project_details(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        return {
            "success": True,
            "project": project
        }, 200

    except Exception as error:
        app.logger.exception("Project details failed")
        return {
            "success": False,
            "error": "Could not load project.",
            "details": str(error)
        }, 500


@app.route("/project/<project_id>", methods=["DELETE"])
@app.route("/api/project/<project_id>", methods=["DELETE"])
def remove_project(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        delete_project(project_id)

        return {
            "success": True,
            "message": "Project deleted.",
            "project_id": project_id
        }, 200

    except Exception as error:
        app.logger.exception("Project deletion failed")
        return {
            "success": False,
            "error": "Could not delete project.",
            "details": str(error)
        }, 500


# END OF PART 2 OF 10
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# PART 3 OF 10
# SCENE VOICE STUDIO + MP3 + AUDIO ZIP
# ============================================================

def get_voice_id(language, gender):
    language = str(language or "English").strip().lower()
    gender = str(gender or "Female").strip().lower()

    if language == "hindi":
        if gender == "male":
            return VOICE_OPTIONS["Hindi Male"]
        return VOICE_OPTIONS["Hindi Female"]

    if gender == "male":
        return VOICE_OPTIONS["English Male"]

    return VOICE_OPTIONS["English Female"]


def safe_filename(value):
    value = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(value))
    return value.strip("_")[:70] or "audio"


def get_audio_path(project_id, scene_number):
    folder = AUDIO_DIR / safe_filename(project_id)
    folder.mkdir(parents=True, exist_ok=True)

    filename = f"Scene_{int(scene_number):02d}.mp3"
    return folder / filename


def generate_scene_audio_file(
    project_id,
    scene_number,
    language,
    gender,
    narration
):
    if not narration or not str(narration).strip():
        raise ValueError("Scene narration is empty.")

    voice_id = get_voice_id(language, gender)
    output_path = get_audio_path(project_id, scene_number)

    generate_audio(
        text=str(narration),
        voice=voice_id,
        output_file=str(output_path)
    )

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Audio generation did not create an MP3 file.")

    return output_path


@app.route(
    "/api/project/<project_id>/voice",
    methods=["POST"]
)
def update_project_voice(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        payload = request.get_json(silent=True) or {}

        language = str(
            payload.get("language")
            or project.get("language")
            or "English"
        ).strip()

        gender = str(
            payload.get("gender")
            or "Female"
        ).strip()

        if language.lower() not in ("hindi", "english"):
            return {
                "success": False,
                "error": "Language must be Hindi or English."
            }, 400

        if gender.lower() not in ("male", "female"):
            return {
                "success": False,
                "error": "Gender must be Male or Female."
            }, 400

        project["voice"] = {
            "language": language,
            "gender": gender,
            "voice_id": get_voice_id(language, gender)
        }

        save_project(project_id, project)

        return {
            "success": True,
            "message": "Voice settings updated.",
            "voice": project["voice"]
        }, 200

    except Exception as error:
        app.logger.exception("Voice settings update failed")
        return {
            "success": False,
            "error": "Could not update voice settings.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/scene/<int:scene_number>/audio",
    methods=["POST"]
)
def generate_one_scene_audio(project_id, scene_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        scenes = project.get("scenes", [])

        if scene_number < 1 or scene_number > len(scenes):
            return {
                "success": False,
                "error": "Scene number is invalid."
            }, 400

        payload = request.get_json(silent=True) or {}
        voice_settings = project.get("voice", {})

        language = payload.get(
            "language",
            voice_settings.get("language", project.get("language", "English"))
        )

        gender = payload.get(
            "gender",
            voice_settings.get("gender", "Female")
        )

        scene = scenes[scene_number - 1]

        narration = payload.get("narration") or scene.get("narration", "")

        output_path = generate_scene_audio_file(
            project_id=project_id,
            scene_number=scene_number,
            language=language,
            gender=gender,
            narration=narration
        )

        scene["audio_file"] = str(output_path.relative_to(BASE_DIR))
        scene["audio_status"] = "ready"

        project["scenes"] = scenes
        save_project(project_id, project)

        return {
            "success": True,
            "message": "Scene audio generated.",
            "scene_number": scene_number,
            "audio_url": (
                f"/api/project/{project_id}/audio/{scene_number}"
            ),
            "filename": output_path.name
        }, 200

    except Exception as error:
        app.logger.exception("Single scene audio failed")
        return {
            "success": False,
            "error": "Could not generate scene audio.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/audio/generate-all",
    methods=["POST"]
)
def generate_all_scene_audio(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        scenes = project.get("scenes", [])

        if not scenes:
            return {
                "success": False,
                "error": "No scenes are available."
            }, 400

        payload = request.get_json(silent=True) or {}
        voice_settings = project.get("voice", {})

        language = payload.get(
            "language",
            voice_settings.get("language", project.get("language", "English"))
        )

        gender = payload.get(
            "gender",
            voice_settings.get("gender", "Female")
        )

        if language.lower() not in ("hindi", "english"):
            return {
                "success": False,
                "error": "Invalid language."
            }, 400

        if gender.lower() not in ("male", "female"):
            return {
                "success": False,
                "error": "Invalid voice gender."
            }, 400

        results = []
        failures = []

        for index, scene in enumerate(scenes, start=1):
            try:
                output_path = generate_scene_audio_file(
                    project_id=project_id,
                    scene_number=index,
                    language=language,
                    gender=gender,
                    narration=scene.get("narration", "")
                )

                scene["audio_file"] = str(
                    output_path.relative_to(BASE_DIR)
                )
                scene["audio_status"] = "ready"

                results.append({
                    "scene_number": index,
                    "filename": output_path.name,
                    "audio_url": (
                        f"/api/project/{project_id}/audio/{index}"
                    ),
                    "success": True
                })

            except Exception as scene_error:
                scene["audio_status"] = "failed"

                failures.append({
                    "scene_number": index,
                    "error": str(scene_error)
                })

        project["scenes"] = scenes
        project["voice"] = {
            "language": language,
            "gender": gender,
            "voice_id": get_voice_id(language, gender)
        }

        save_project(project_id, project)

        return {
            "success": len(results) > 0,
            "message": "Scene audio generation completed.",
            "generated_count": len(results),
            "failed_count": len(failures),
            "audios": results,
            "failures": failures
        }, 200

    except Exception as error:
        app.logger.exception("All scene audio generation failed")
        return {
            "success": False,
            "error": "Could not generate scene audios.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/audio/<int:scene_number>",
    methods=["GET"]
)
def download_scene_audio(project_id, scene_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        audio_path = get_audio_path(project_id, scene_number)

        if not audio_path.exists():
            return {
                "success": False,
                "error": "Audio file not found. Generate it first."
            }, 404

        return send_file(
            audio_path,
            mimetype="audio/mpeg",
            as_attachment=False,
            download_name=audio_path.name
        )

    except Exception as error:
        app.logger.exception("Audio playback failed")
        return {
            "success": False,
            "error": "Could not open audio file.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/audio/<int:scene_number>/download",
    methods=["GET"]
)
def download_scene_audio_file(project_id, scene_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        audio_path = get_audio_path(project_id, scene_number)

        if not audio_path.exists():
            return {
                "success": False,
                "error": "Audio file not found."
            }, 404

        return send_file(
            audio_path,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name=audio_path.name
        )

    except Exception as error:
        app.logger.exception("Audio download failed")
        return {
            "success": False,
            "error": "Could not download audio.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/audio-zip",
    methods=["GET"]
)
def download_all_audio_zip(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        scenes = project.get("scenes", [])

        zip_folder = OUTPUT_DIR / safe_filename(project_id)
        zip_folder.mkdir(parents=True, exist_ok=True)

        zip_path = zip_folder / "All_Scene_Audio.zip"

        audio_files = []

        for index, scene in enumerate(scenes, start=1):
            audio_path = get_audio_path(project_id, index)

            if audio_path.exists():
                audio_files.append((audio_path, audio_path.name))

        if not audio_files:
            return {
                "success": False,
                "error": "No scene audio found. Generate audio first."
            }, 404

        with zipfile.ZipFile(
            zip_path,
            "w",
            compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for audio_path, filename in audio_files:
                archive.write(audio_path, arcname=filename)

        return send_file(
            zip_path,
            mimetype="application/zip",
            as_attachment=True,
            download_name="All_Scene_Audio.zip"
        )

    except Exception as error:
        app.logger.exception("Audio ZIP export failed")
        return {
            "success": False,
            "error": "Could not create audio ZIP.",
            "details": str(error)
        }, 500


# END OF PART 3 OF 10
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# PART 4 OF 10
# SEO + THUMBNAIL PROMPTS + SOCIAL MEDIA CONTENT
# ============================================================

def create_seo_package(project):
    topic = str(project.get("topic", "AI Future Technology")).strip()
    channel = str(
        project.get("channel_name", "My YouTube Channel")
    ).strip()

    language = project.get("language", "English")

    if language.lower() == "hindi":
        title = f"{topic} | पूरी जानकारी आसान हिंदी में"
        description = (
            f"{topic} के बारे में इस वीडियो में आसान भाषा में जानिए।\n\n"
            f"Channel: {channel}\n\n"
            "वीडियो पसंद आए तो चैनल को सब्सक्राइब करें।"
        )
    else:
        title = f"{topic}: What You Need to Know"
        description = (
            f"Explore {topic} in this informative video.\n\n"
            "We explain the key ideas, practical uses, "
            "important developments, and future possibilities.\n\n"
            f"Channel: {channel}\n\n"
            "Subscribe for more technology and future-focused videos."
        )

    words = re.findall(r"[a-zA-Z0-9]+", topic.lower())

    tags = list(dict.fromkeys(
        words
        + [
            "AI",
            "Artificial Intelligence",
            "Future Technology",
            "Technology",
            "Innovation",
            "USA Technology",
            "Future 2027",
            "Tech Explained"
        ]
    ))

    hashtags = [
        "#ArtificialIntelligence",
        "#FutureTechnology",
        "#Innovation",
        "#TechNews",
        "#AI"
    ]

    return {
        "title": title[:100],
        "description": description,
        "tags": tags[:30],
        "hashtags": hashtags,
        "target_audience": "USA",
        "language": language
    }


def create_thumbnail_prompt(project):
    topic = str(project.get("topic", "Future Technology"))

    return (
        f"Create a professional YouTube thumbnail about {topic}. "
        "Wide 16:9 composition, cinematic lighting, "
        "strong visual contrast, one clear main subject, "
        "modern technology documentary style, "
        "high visual clarity, suitable for a United States audience. "
        "No watermark. No logos. No unnecessary text."
    )


def create_image_prompts(project):
    prompts = []

    for scene in project.get("scenes", []):
        prompts.append({
            "scene_number": scene.get("scene_number"),
            "title": scene.get("title"),
            "prompt": scene.get(
                "visual_prompt",
                f"Cinematic educational image about {project.get('topic')}."
            ),
            "aspect_ratio": "16:9",
            "watermark": False
        })

    return prompts


def create_youtube_content(project):
    seo = create_seo_package(project)

    return {
        "platform": "YouTube",
        "title": seo["title"],
        "description": seo["description"],
        "tags": seo["tags"],
        "hashtags": seo["hashtags"],
        "shorts_idea": (
            f"Create a short educational video explaining "
            f"one surprising fact about {project.get('topic')}."
        ),
        "long_video_idea": (
            f"Create a detailed documentary-style video about "
            f"{project.get('topic')} for a USA audience."
        ),
        "publishing_enabled": False
    }


def create_instagram_content(project):
    topic = project.get("topic", "Future Technology")

    return {
        "platform": "Instagram",
        "caption": (
            f"Discover the future of {topic}! 🚀\n\n"
            "Technology is changing how we live, work, and learn. "
            "What development interests you most?\n\n"
            "#Technology #AI #Innovation #FutureTech"
        ),
        "reel_idea": (
            f"A short vertical educational video about {topic}."
        ),
        "format": "9:16",
        "publishing_enabled": False
    }


def create_facebook_content(project):
    topic = project.get("topic", "Future Technology")

    return {
        "platform": "Facebook",
        "post": (
            f"Let's explore {topic}.\n\n"
            "This video explains important ideas, practical uses, "
            "and possible future developments. "
            "Share your thoughts in the comments."
        ),
        "video_idea": (
            f"A clear educational Facebook video about {topic}."
        ),
        "publishing_enabled": False
    }


def create_social_package(project):
    return {
        "youtube": create_youtube_content(project),
        "instagram": create_instagram_content(project),
        "facebook": create_facebook_content(project),
        "manual_review_required": True
    }


@app.route(
    "/api/project/<project_id>/seo",
    methods=["GET", "POST"]
)
def project_seo(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        seo = create_seo_package(project)

        project["seo"] = seo
        save_project(project_id, project)

        return {
            "success": True,
            "seo": seo
        }, 200

    except Exception as error:
        app.logger.exception("SEO generation failed")
        return {
            "success": False,
            "error": "Could not generate SEO package.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/thumbnail-prompt",
    methods=["GET"]
)
def project_thumbnail_prompt(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        prompt = create_thumbnail_prompt(project)

        project["thumbnail_prompt"] = prompt
        save_project(project_id, project)

        return {
            "success": True,
            "thumbnail_prompt": prompt,
            "aspect_ratio": "16:9",
            "image_provider": "not_configured"
        }, 200

    except Exception as error:
        app.logger.exception("Thumbnail prompt failed")
        return {
            "success": False,
            "error": "Could not create thumbnail prompt.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/image-prompts",
    methods=["GET"]
)
def project_image_prompts(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        prompts = create_image_prompts(project)

        project["image_prompts"] = prompts
        save_project(project_id, project)

        return {
            "success": True,
            "count": len(prompts),
            "image_prompts": prompts,
            "image_provider": "not_configured"
        }, 200

    except Exception as error:
        app.logger.exception("Image prompt generation failed")
        return {
            "success": False,
            "error": "Could not create image prompts.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/social",
    methods=["GET", "POST"]
)
def project_social_content(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        social = create_social_package(project)

        project["social_content"] = social
        save_project(project_id, project)

        return {
            "success": True,
            "social_content": social
        }, 200

    except Exception as error:
        app.logger.exception("Social content generation failed")
        return {
            "success": False,
            "error": "Could not generate social content.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/agent/<agent_name>",
    methods=["POST"]
)
def run_project_agent(project_id, agent_name):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        allowed_agents = {
            "master-agent-1": "Master Agent 1",
            "master-agent-2": "Master Agent 2",
            "youtube": "YouTube Agent",
            "instagram": "Instagram Agent",
            "facebook": "Facebook Agent",
            "script": "Script Agent",
            "scene": "Scene Agent",
            "voice": "Voice Agent",
            "visual": "Visual Agent",
            "editor": "Editor Agent"
        }

        agent_key = agent_name.lower().strip()

        if agent_key not in allowed_agents:
            return {
                "success": False,
                "error": "Unknown agent."
            }, 404

        agent_title = allowed_agents[agent_key]

        payload = request.get_json(silent=True) or {}

        task = str(
            payload.get("task")
            or f"Review project: {project.get('topic')}"
        )

        result = agent_reply(
            agent_title,
            task,
            {
                "project_id": project_id,
                "topic": project.get("topic"),
                "audience": "USA"
            }
        )

        save_agent_task(
            agent_title,
            task,
            {
                "project_id": project_id,
                "result": result
            }
        )

        return {
            "success": True,
            "agent": agent_title,
            "result": result
        }, 200

    except Exception as error:
        app.logger.exception("Agent task failed")
        return {
            "success": False,
            "error": "Agent could not complete the task.",
            "details": str(error)
        }, 500


# END OF PART 4 OF 10
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# PART 5 OF 10
# MEDIA UPLOAD + SCENE ORGANIZER
# ============================================================

from werkzeug.utils import secure_filename

# Media storage folders
VIDEO_DIR = BASE_DIR / "video"
IMAGE_DIR = BASE_DIR / "images"
UPLOAD_DIR = BASE_DIR / "uploads"

for folder in (VIDEO_DIR, IMAGE_DIR, UPLOAD_DIR):
    folder.mkdir(parents=True, exist_ok=True)

# Upload restrictions
MAX_UPLOAD_SIZE = 100 * 1024 * 1024

ALLOWED_VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".m4v", ".webm"
}

ALLOWED_IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp"
}

app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE


def get_project_media_folder(project_id):
    folder = UPLOAD_DIR / safe_filename(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def is_allowed_media(filename, media_type):
    extension = Path(filename).suffix.lower()

    if media_type == "video":
        return extension in ALLOWED_VIDEO_EXTENSIONS

    if media_type == "image":
        return extension in ALLOWED_IMAGE_EXTENSIONS

    return False


def get_project_scene(project, scene_number):
    scenes = project.get("scenes", [])

    if scene_number < 1 or scene_number > len(scenes):
        return None

    return scenes[scene_number - 1]


def list_project_media(project_id):
    folder = get_project_media_folder(project_id)
    files = []

    for path in folder.iterdir():
        if path.is_file():
            files.append({
                "filename": path.name,
                "size_bytes": path.stat().st_size,
                "extension": path.suffix.lower()
            })

    return sorted(files, key=lambda item: item["filename"])


@app.route(
    "/api/project/<project_id>/scene/<int:scene_number>/upload-video",
    methods=["POST"]
)
def upload_scene_video(project_id, scene_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        scene = get_project_scene(project, scene_number)

        if scene is None:
            return {
                "success": False,
                "error": "Invalid scene number."
            }, 400

        uploaded_file = request.files.get("file")

        if not uploaded_file or not uploaded_file.filename:
            return {
                "success": False,
                "error": "Please select a video file."
            }, 400

        original_name = secure_filename(uploaded_file.filename)

        if not is_allowed_media(original_name, "video"):
            return {
                "success": False,
                "error": "Unsupported video format."
            }, 400

        media_folder = get_project_media_folder(project_id)

        filename = f"Scene_{scene_number:02d}_video{Path(original_name).suffix.lower()}"
        output_path = media_folder / filename

        uploaded_file.save(str(output_path))

        if not output_path.exists() or output_path.stat().st_size == 0:
            return {
                "success": False,
                "error": "Uploaded video could not be saved."
            }, 500

        scene["video_file"] = str(
            output_path.relative_to(BASE_DIR)
        )
        scene["video_status"] = "uploaded"

        project["scenes"][scene_number - 1] = scene
        save_project(project_id, project)

        return {
            "success": True,
            "message": "Scene video uploaded.",
            "scene_number": scene_number,
            "filename": filename,
            "size_bytes": output_path.stat().st_size
        }, 200

    except Exception as error:
        app.logger.exception("Scene video upload failed")
        return {
            "success": False,
            "error": "Video upload failed.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/scene/<int:scene_number>/upload-image",
    methods=["POST"]
)
def upload_scene_image(project_id, scene_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        scene = get_project_scene(project, scene_number)

        if scene is None:
            return {
                "success": False,
                "error": "Invalid scene number."
            }, 400

        uploaded_file = request.files.get("file")

        if not uploaded_file or not uploaded_file.filename:
            return {
                "success": False,
                "error": "Please select an image file."
            }, 400

        original_name = secure_filename(uploaded_file.filename)

        if not is_allowed_media(original_name, "image"):
            return {
                "success": False,
                "error": "Unsupported image format."
            }, 400

        media_folder = get_project_media_folder(project_id)

        filename = f"Scene_{scene_number:02d}_image{Path(original_name).suffix.lower()}"
        output_path = media_folder / filename

        uploaded_file.save(str(output_path))

        if not output_path.exists() or output_path.stat().st_size == 0:
            return {
                "success": False,
                "error": "Uploaded image could not be saved."
            }, 500

        scene["image_file"] = str(
            output_path.relative_to(BASE_DIR)
        )
        scene["image_status"] = "uploaded"

        project["scenes"][scene_number - 1] = scene
        save_project(project_id, project)

        return {
            "success": True,
            "message": "Scene image uploaded.",
            "scene_number": scene_number,
            "filename": filename,
            "size_bytes": output_path.stat().st_size
        }, 200

    except Exception as error:
        app.logger.exception("Scene image upload failed")
        return {
            "success": False,
            "error": "Image upload failed.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/media",
    methods=["GET"]
)
def project_media_list(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        files = list_project_media(project_id)

        return {
            "success": True,
            "project_id": project_id,
            "count": len(files),
            "files": files
        }, 200

    except Exception as error:
        app.logger.exception("Media listing failed")
        return {
            "success": False,
            "error": "Could not list project media.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/media/<path:filename>",
    methods=["GET"]
)
def download_project_media(project_id, filename):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        safe_name = secure_filename(filename)

        if not safe_name or safe_name != filename:
            return {
                "success": False,
                "error": "Invalid filename."
            }, 400

        media_folder = get_project_media_folder(project_id)
        media_path = media_folder / safe_name

        if not media_path.is_file():
            return {
                "success": False,
                "error": "Media file not found."
            }, 404

        return send_file(
            media_path,
            as_attachment=True,
            download_name=safe_name
        )

    except Exception as error:
        app.logger.exception("Media download failed")
        return {
            "success": False,
            "error": "Could not download media.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/scene/<int:scene_number>/media",
    methods=["GET"]
)
def scene_media_details(project_id, scene_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        scene = get_project_scene(project, scene_number)

        if scene is None:
            return {
                "success": False,
                "error": "Invalid scene number."
            }, 400

        return {
            "success": True,
            "scene_number": scene_number,
            "title": scene.get("title", ""),
            "video_file": scene.get("video_file", ""),
            "image_file": scene.get("image_file", ""),
            "audio_file": scene.get("audio_file", ""),
            "video_status": scene.get("video_status", "missing"),
            "image_status": scene.get("image_status", "missing"),
            "audio_status": scene.get("audio_status", "missing")
        }, 200

    except Exception as error:
        app.logger.exception("Scene media details failed")
        return {
            "success": False,
            "error": "Could not load scene media.",
            "details": str(error)
        }, 500


@app.errorhandler(413)
def upload_too_large(error):
    return {
        "success": False,
        "error": "File is too large. Maximum upload size is 100 MB."
    }, 413


# END OF PART 5 OF 10
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# PART 6 OF 10
# FFMPEG VIDEO EDITOR + FINAL MP4 EXPORT
# ============================================================

import math
import tempfile


def find_ffmpeg():
    configured = os.environ.get("FFMPEG_PATH", "").strip()

    if configured and Path(configured).is_file():
        return configured

    return shutil.which("ffmpeg")


def run_ffmpeg(command, timeout=1800):
    executable = find_ffmpeg()

    if not executable:
        raise RuntimeError(
            "FFmpeg is not installed or configured on this server."
        )

    full_command = [executable] + list(command)

    result = subprocess.run(
        full_command,
        capture_output=True,
        text=True,
        timeout=timeout
    )

    if result.returncode != 0:
        raise RuntimeError(
            "FFmpeg failed: " + (result.stderr or "Unknown error")[-3000:]
        )

    return result


def get_safe_media_path(relative_path):
    if not relative_path:
        return None

    base = BASE_DIR.resolve()
    path = (BASE_DIR / str(relative_path)).resolve()

    if path != base and base not in path.parents:
        raise ValueError("Invalid media path.")

    return path if path.is_file() else None


def get_scene_video_path(project_id, scene):
    video_path = get_safe_media_path(scene.get("video_file"))

    if video_path:
        return video_path

    return None


def get_scene_image_path(project_id, scene):
    image_path = get_safe_media_path(scene.get("image_file"))

    if image_path:
        return image_path

    return None


def get_scene_audio_path(project_id, scene, scene_number):
    audio_path = get_audio_path(project_id, scene_number)

    if audio_path.is_file():
        return audio_path

    return get_safe_media_path(scene.get("audio_file"))


def probe_media_duration(media_path):
    executable = shutil.which("ffprobe")

    if not executable:
        return 5.0

    result = subprocess.run(
        [
            executable,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(media_path)
        ],
        capture_output=True,
        text=True,
        timeout=30
    )

    if result.returncode != 0:
        return 5.0

    try:
        return max(1.0, float(result.stdout.strip()))
    except (ValueError, TypeError):
        return 5.0


def make_scene_video(
    project_id,
    scene,
    scene_number,
    output_path,
    aspect_ratio="16:9"
):
    video_path = get_scene_video_path(project_id, scene)
    image_path = get_scene_image_path(project_id, scene)
    audio_path = get_scene_audio_path(
        project_id,
        scene,
        scene_number
    )

    if not video_path and not image_path:
        raise ValueError(
            f"Scene {scene_number} has no uploaded video or image."
        )

    if aspect_ratio == "9:16":
        width, height = 1080, 1920
    else:
        width, height = 1920, 1080

    if video_path:
        input_args = ["-i", str(video_path)]
        duration = probe_media_duration(video_path)
    else:
        duration = (
            probe_media_duration(audio_path)
            if audio_path
            else 5.0
        )
        input_args = [
            "-loop", "1",
            "-framerate", "25",
            "-i", str(image_path)
        ]

    if audio_path:
        input_args += ["-i", str(audio_path)]

    video_filter = (
        f"scale={width}:{height}:"
        "force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        "setsar=1,fps=25,format=yuv420p"
    )

    command = input_args + [
        "-vf", video_filter,
        "-t", str(duration),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23"
    ]

    if audio_path:
        audio_input_index = 1 if video_path else 1

        command += [
            "-map", "0:v:0",
            "-map", f"{audio_input_index}:a:0",
            "-c:a", "aac",
            "-b:a", "160k",
            "-shortest"
        ]
    else:
        command += ["-an"]

    command += [
        "-movflags", "+faststart",
        "-y",
        str(output_path)
    ]

    run_ffmpeg(command)

    return output_path


def create_background_music_mix(
    video_path,
    music_path,
    output_path,
    music_volume=0.12
):
    volume = max(0.0, min(float(music_volume), 0.30))

    run_ffmpeg([
        "-i", str(video_path),
        "-stream_loop", "-1",
        "-i", str(music_path),
        "-filter_complex",
        (
            f"[1:a]volume={volume}[music];"
            "[0:a][music]amix=inputs=2:"
            "duration=first:dropout_transition=2[aout]"
        ),
        "-map", "0:v:0",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        "-y",
        str(output_path)
    ])

    return output_path


def export_project_video(
    project_id,
    aspect_ratio="16:9",
    music_enabled=False,
    music_volume=0.12
):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    scenes = project.get("scenes", [])

    if not scenes:
        raise ValueError("Project has no scenes.")

    export_folder = OUTPUT_DIR / safe_filename(project_id)
    export_folder.mkdir(parents=True, exist_ok=True)

    scene_folder = export_folder / "rendered_scenes"
    scene_folder.mkdir(parents=True, exist_ok=True)

    rendered_scenes = []

    for index, scene in enumerate(scenes, start=1):
        scene_output = scene_folder / f"Scene_{index:02d}.mp4"

        make_scene_video(
            project_id=project_id,
            scene=scene,
            scene_number=index,
            output_path=scene_output,
            aspect_ratio=aspect_ratio
        )

        rendered_scenes.append(scene_output)

    concat_file = export_folder / "concat_list.txt"

    with open(concat_file, "w", encoding="utf-8") as file:
        for scene_file in rendered_scenes:
            escaped = str(scene_file.resolve()).replace("'", "'\\''")
            file.write(f"file '{escaped}'\n")

    joined_video = export_folder / "joined_video.mp4"

    run_ffmpeg([
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c", "copy",
        "-movflags", "+faststart",
        "-y",
        str(joined_video)
    ])

    final_video = export_folder / "Final_Video.mp4"

    music_path = None

    if music_enabled:
        music_relative = project.get("background_music_file")
        music_path = get_safe_media_path(music_relative)

        if not music_path:
            raise ValueError(
                "Background music is not uploaded for this project."
            )

        create_background_music_mix(
            joined_video,
            music_path,
            final_video,
            music_volume
        )
    else:
        shutil.copy2(joined_video, final_video)

    project["exports"] = project.get("exports", {})
    project["exports"]["final_video"] = str(
        final_video.relative_to(BASE_DIR)
    )
    project["exports"]["aspect_ratio"] = aspect_ratio
    project["exports"]["video_status"] = "ready"

    save_project(project_id, project)

    return final_video


@app.route(
    "/api/project/<project_id>/export-video",
    methods=["POST"]
)
def export_video_route(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        payload = request.get_json(silent=True) or {}

        aspect_ratio = str(
            payload.get("aspect_ratio", "16:9")
        )

        if aspect_ratio not in ("16:9", "9:16"):
            return {
                "success": False,
                "error": "Aspect ratio must be 16:9 or 9:16."
            }, 400

        music_enabled = bool(payload.get("music_enabled", False))

        try:
            music_volume = float(payload.get("music_volume", 0.12))
        except (TypeError, ValueError):
            music_volume = 0.12

        final_video = export_project_video(
            project_id=project_id,
            aspect_ratio=aspect_ratio,
            music_enabled=music_enabled,
            music_volume=music_volume
        )

        return {
            "success": True,
            "message": "Final video export completed.",
            "filename": final_video.name,
            "download_url": (
                f"/api/project/{project_id}/final-video"
            ),
            "size_bytes": final_video.stat().st_size
        }, 200

    except Exception as error:
        app.logger.exception("Final video export failed")
        return {
            "success": False,
            "error": "Final video export failed.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/final-video",
    methods=["GET"]
)
def download_final_video(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        relative_path = (
            project.get("exports", {}).get("final_video", "")
        )

        video_path = get_safe_media_path(relative_path)

        if not video_path:
            return {
                "success": False,
                "error": "Final video is not ready."
            }, 404

        return send_file(
            video_path,
            mimetype="video/mp4",
            as_attachment=True,
            download_name="YouTube_AI_Studio_Final.mp4"
        )

    except Exception as error:
        app.logger.exception("Final video download failed")
        return {
            "success": False,
            "error": "Could not download final video.",
            "details": str(error)
        }, 500


# END OF PART 6 OF 10
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# PART 7 OF 10
# USA AUDIENCE PLANNER + 30 DAY CONTENT CALENDAR
# ============================================================

from datetime import timedelta


USA_CONTENT_PILLARS = [
    "Artificial Intelligence",
    "Future Technology",
    "AI Tools and Productivity",
    "Robotics and Automation",
    "Future of Jobs",
    "Smart Devices",
    "Technology Explained",
    "Science and Innovation",
    "AI in Everyday Life",
    "Future Predictions"
]


def make_daily_content_topic(topic, day_number):
    pillar = USA_CONTENT_PILLARS[
        (day_number - 1) % len(USA_CONTENT_PILLARS)
    ]

    topic = str(topic or "Future Technology").strip()

    ideas = [
        f"Introduction to {topic}",
        f"How {topic} Works",
        f"Important Facts About {topic}",
        f"Benefits of {topic}",
        f"Challenges of {topic}",
        f"Real World Uses of {topic}",
        f"The Future of {topic}",
        f"Common Questions About {topic}",
        f"New Developments in {topic}",
        f"What People Should Know About {topic}"
    ]

    idea = ideas[(day_number - 1) % len(ideas)]

    return {
        "pillar": pillar,
        "topic": idea,
        "shorts_hook": (
            f"Here is one important thing to know about {topic}."
        ),
        "long_video_title": (
            f"{idea}: A Clear Guide for Everyone"
        )
    }


def create_30_day_calendar(
    main_topic="AI and Future Technology",
    start_date=None
):
    if start_date:
        try:
            start = datetime.fromisoformat(str(start_date)).date()
        except ValueError:
            start = datetime.utcnow().date()
    else:
        start = datetime.utcnow().date()

    calendar = []

    for day in range(1, 31):
        date_value = start + timedelta(days=day - 1)

        content = make_daily_content_topic(
            main_topic,
            day
        )

        calendar.append({
            "day": day,
            "date": date_value.isoformat(),
            "main_topic": content["topic"],
            "content_pillar": content["pillar"],
            "youtube_long": {
                "title": content["long_video_title"],
                "format": "16:9",
                "language": "English",
                "target": "USA"
            },
            "youtube_shorts": {
                "idea": content["shorts_hook"],
                "format": "9:16",
                "language": "English"
            },
            "instagram_reel": {
                "idea": content["shorts_hook"],
                "format": "9:16"
            },
            "facebook_post": {
                "idea": content["topic"],
                "format": "Text + Video"
            },
            "suggested_timezone": "America/New_York",
            "suggested_posting_window": "6:00 PM - 9:00 PM ET",
            "status": "planned",
            "published": False
        })

    return calendar


def create_usa_audience_strategy(project):
    topic = project.get(
        "topic",
        "AI and Future Technology"
    )

    return {
        "primary_audience": "United States",
        "secondary_audience": "India",
        "primary_language": "English",
        "timezone": "America/New_York",
        "content_style": [
            "Clear explanations",
            "Educational storytelling",
            "Technology demonstrations",
            "Short-form video hooks",
            "Documentary-style long videos"
        ],
        "content_categories": USA_CONTENT_PILLARS,
        "main_topic": topic,
        "platforms": [
            "YouTube",
            "Instagram",
            "Facebook"
        ],
        "publishing_policy": (
            "Prepare content only. User approval is required "
            "before any publishing action."
        )
    }


def build_calendar_for_project(project, start_date=None):
    calendar = create_30_day_calendar(
        main_topic=project.get(
            "topic",
            "AI and Future Technology"
        ),
        start_date=start_date
    )

    project["content_calendar"] = calendar
    project["audience_strategy"] = (
        create_usa_audience_strategy(project)
    )

    save_project(project["id"], project)

    return calendar


@app.route(
    "/api/project/<project_id>/usa-strategy",
    methods=["GET"]
)
def project_usa_strategy(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        strategy = create_usa_audience_strategy(project)

        project["audience_strategy"] = strategy
        save_project(project_id, project)

        return {
            "success": True,
            "strategy": strategy
        }, 200

    except Exception as error:
        app.logger.exception("USA strategy failed")
        return {
            "success": False,
            "error": "Could not create USA audience strategy.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/calendar",
    methods=["GET", "POST"]
)
def project_content_calendar(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        payload = request.get_json(silent=True) or {}

        start_date = payload.get("start_date")

        calendar = build_calendar_for_project(
            project,
            start_date=start_date
        )

        return {
            "success": True,
            "count": len(calendar),
            "calendar": calendar,
            "timezone": "America/New_York"
        }, 200

    except Exception as error:
        app.logger.exception("Content calendar failed")
        return {
            "success": False,
            "error": "Could not create content calendar.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/calendar/day/<int:day_number>",
    methods=["GET"]
)
def project_calendar_day(project_id, day_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        calendar = project.get("content_calendar", [])

        if not calendar:
            calendar = build_calendar_for_project(project)

        if day_number < 1 or day_number > len(calendar):
            return {
                "success": False,
                "error": "Invalid calendar day."
            }, 400

        return {
            "success": True,
            "day": calendar[day_number - 1]
        }, 200

    except Exception as error:
        app.logger.exception("Calendar day failed")
        return {
            "success": False,
            "error": "Could not load calendar day.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/calendar/day/<int:day_number>/status",
    methods=["POST"]
)
def update_calendar_day_status(project_id, day_number):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        calendar = project.get("content_calendar", [])

        if not calendar:
            calendar = build_calendar_for_project(project)

        if day_number < 1 or day_number > len(calendar):
            return {
                "success": False,
                "error": "Invalid calendar day."
            }, 400

        payload = request.get_json(silent=True) or {}

        status = str(
            payload.get("status", "planned")
        ).lower()

        allowed_statuses = {
            "planned",
            "in_progress",
            "ready",
            "published"
        }

        if status not in allowed_statuses:
            return {
                "success": False,
                "error": "Invalid calendar status."
            }, 400

        # This only updates the planning record.
        # It does not publish anything to social media.
        calendar[day_number - 1]["status"] = status

        project["content_calendar"] = calendar
        save_project(project_id, project)

        return {
            "success": True,
            "day": day_number,
            "status": status,
            "published": False,
            "message": "Calendar status updated."
        }, 200

    except Exception as error:
        app.logger.exception("Calendar status update failed")
        return {
            "success": False,
            "error": "Could not update calendar status.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/calendar/export",
    methods=["GET"]
)
def export_calendar_json(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        calendar = project.get("content_calendar", [])

        if not calendar:
            calendar = build_calendar_for_project(project)

        export_folder = OUTPUT_DIR / safe_filename(project_id)
        export_folder.mkdir(parents=True, exist_ok=True)

        calendar_file = export_folder / "30_Day_Content_Calendar.json"

        with open(calendar_file, "w", encoding="utf-8") as file:
            json.dump(
                calendar,
                file,
                ensure_ascii=False,
                indent=2
            )

        return send_file(
            calendar_file,
            mimetype="application/json",
            as_attachment=True,
            download_name="30_Day_Content_Calendar.json"
        )

    except Exception as error:
        app.logger.exception("Calendar export failed")
        return {
            "success": False,
            "error": "Could not export calendar.",
            "details": str(error)
        }, 500


# END OF PART 7 OF 10
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO
# PART 8 OF 10
# PROJECT BACKUP + RESTORE + TASK HISTORY + SECURITY
# ============================================================

import hmac
import hashlib


BACKUP_DIR = BASE_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)


def create_project_backup(project_id):
    project = get_project(project_id)

    if not project:
        raise ValueError("Project not found.")

    backup_folder = BACKUP_DIR / safe_filename(project_id)
    backup_folder.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

    json_path = backup_folder / (
        f"Project_{safe_filename(project_id)}_{timestamp}.json"
    )

    with open(json_path, "w", encoding="utf-8") as file:
        json.dump(
            project,
            file,
            ensure_ascii=False,
            indent=2
        )

    zip_path = backup_folder / (
        f"Project_{safe_filename(project_id)}_{timestamp}.zip"
    )

    with zipfile.ZipFile(
        zip_path,
        "w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        archive.write(
            json_path,
            arcname="project.json"
        )

        media_folder = UPLOAD_DIR / safe_filename(project_id)

        if media_folder.exists():
            for media_file in media_folder.rglob("*"):
                if media_file.is_file():
                    archive.write(
                        media_file,
                        arcname=str(
                            Path("media") /
                            media_file.relative_to(media_folder)
                        )
                    )

        audio_folder = AUDIO_DIR / safe_filename(project_id)

        if audio_folder.exists():
            for audio_file in audio_folder.rglob("*"):
                if audio_file.is_file():
                    archive.write(
                        audio_file,
                        arcname=str(
                            Path("audio") /
                            audio_file.relative_to(audio_folder)
                        )
                    )

    return {
        "json_path": json_path,
        "zip_path": zip_path
    }


def validate_backup_project(project):
    if not isinstance(project, dict):
        raise ValueError("Backup must contain a project object.")

    required_fields = [
        "id",
        "topic",
        "scenes"
    ]

    for field in required_fields:
        if field not in project:
            raise ValueError(
                f"Backup is missing required field: {field}"
            )

    if not isinstance(project["scenes"], list):
        raise ValueError("Project scenes must be a list.")

    if len(project["scenes"]) > 100:
        raise ValueError("Project contains too many scenes.")

    return True


def restore_project_from_json(data):
    validate_backup_project(data)

    project_id = str(data["id"]).strip()

    if not re.fullmatch(r"[a-fA-F0-9_-]{6,80}", project_id):
        raise ValueError("Invalid project ID in backup.")

    existing = get_project(project_id)

    if existing:
        raise ValueError(
            "A project with this ID already exists. "
            "Existing project was not overwritten."
        )

    save_project(project_id, data)

    return project_id


def get_recent_backup_files(project_id):
    folder = BACKUP_DIR / safe_filename(project_id)

    if not folder.exists():
        return []

    files = []

    for path in folder.iterdir():
        if path.is_file() and path.suffix.lower() in (".json", ".zip"):
            files.append({
                "filename": path.name,
                "size_bytes": path.stat().st_size,
                "created": datetime.fromtimestamp(
                    path.stat().st_mtime
                ).isoformat()
            })

    return sorted(
        files,
        key=lambda item: item["created"],
        reverse=True
    )


@app.route(
    "/api/project/<project_id>/backup",
    methods=["POST"]
)
def backup_project_route(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        backup = create_project_backup(project_id)

        return {
            "success": True,
            "message": "Project backup created.",
            "json_filename": backup["json_path"].name,
            "zip_filename": backup["zip_path"].name,
            "json_download_url": (
                f"/api/project/{project_id}/backup/download/"
                f"{backup['json_path'].name}"
            ),
            "zip_download_url": (
                f"/api/project/{project_id}/backup/download/"
                f"{backup['zip_path'].name}"
            )
        }, 200

    except Exception as error:
        app.logger.exception("Project backup failed")
        return {
            "success": False,
            "error": "Could not create project backup.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/backup/list",
    methods=["GET"]
)
def list_project_backups(project_id):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        files = get_recent_backup_files(project_id)

        return {
            "success": True,
            "count": len(files),
            "backups": files
        }, 200

    except Exception as error:
        app.logger.exception("Backup listing failed")
        return {
            "success": False,
            "error": "Could not list backups.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/<project_id>/backup/download/<path:filename>",
    methods=["GET"]
)
def download_project_backup(project_id, filename):
    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        safe_name = secure_filename(filename)

        if not safe_name or safe_name != filename:
            return {
                "success": False,
                "error": "Invalid backup filename."
            }, 400

        folder = BACKUP_DIR / safe_filename(project_id)
        backup_path = folder / safe_name

        if not backup_path.is_file():
            return {
                "success": False,
                "error": "Backup file not found."
            }, 404

        if backup_path.suffix.lower() not in (".json", ".zip"):
            return {
                "success": False,
                "error": "Unsupported backup file."
            }, 400

        return send_file(
            backup_path,
            as_attachment=True,
            download_name=safe_name
        )

    except Exception as error:
        app.logger.exception("Backup download failed")
        return {
            "success": False,
            "error": "Could not download backup.",
            "details": str(error)
        }, 500


@app.route(
    "/api/project/restore",
    methods=["POST"]
)
def restore_project_route():
    try:
        payload = request.get_json(silent=True)

        if not isinstance(payload, dict):
            return {
                "success": False,
                "error": "Send a JSON project backup."
            }, 400

        project_id = restore_project_from_json(payload)

        return {
            "success": True,
            "message": "Project restored.",
            "project_id": project_id
        }, 201

    except ValueError as error:
        return {
            "success": False,
            "error": str(error)
        }, 400

    except Exception as error:
        app.logger.exception("Project restore failed")
        return {
            "success": False,
            "error": "Could not restore project.",
            "details": str(error)
        }, 500


@app.route(
    "/api/agent-tasks",
    methods=["GET"]
)
def agent_task_history():
    try:
        with sqlite3.connect(DB_PATH) as connection:
            connection.row_factory = sqlite3.Row

            rows = connection.execute(
                """
                SELECT *
                FROM agent_tasks
                ORDER BY rowid DESC
                LIMIT 100
                """
            ).fetchall()

        tasks = []

        for row in rows:
            tasks.append(dict(row))

        return {
            "success": True,
            "count": len(tasks),
            "tasks": tasks
        }, 200

    except Exception as error:
        app.logger.exception("Agent history failed")
        return {
            "success": False,
            "error": "Could not load agent history.",
            "details": str(error)
        }, 500


@app.route(
    "/api/privacy/status",
    methods=["GET"]
)
def privacy_status():
    return {
        "success": True,
        "publishing_enabled": publishing_allowed(),
        "automatic_uploads": False,
        "user_approval_required": True,
        "external_ai_provider": (
            os.environ.get("TEXT_PROVIDER", "template")
        ),
        "secret_key_configured": bool(
            os.environ.get("SECRET_KEY")
        )
    }, 200


@app.route(
    "/api/publishing/approval",
    methods=["POST"]
)
def record_publishing_approval():
    try:
        payload = request.get_json(silent=True) or {}

        # This endpoint records a review decision only.
        # It does not upload or publish content.
        project_id = str(payload.get("project_id", "")).strip()
        platform = str(payload.get("platform", "")).lower().strip()
        decision = str(payload.get("decision", "")).lower().strip()

        if not project_id or not get_project(project_id):
            return {
                "success": False,
                "error": "Valid project ID is required."
            }, 400

        if platform not in ("youtube", "instagram", "facebook"):
            return {
                "success": False,
                "error": "Unsupported platform."
            }, 400

        if decision not in ("approved", "rejected"):
            return {
                "success": False,
                "error": "Decision must be approved or rejected."
            }, 400

        with sqlite3.connect(DB_PATH) as connection:
            connection.execute(
                """
                INSERT INTO approval_log
                (project_id, platform, decision, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    project_id,
                    platform,
                    decision,
                    datetime.utcnow().isoformat()
                )
            )

        return {
            "success": True,
            "message": "Approval decision recorded.",
            "project_id": project_id,
            "platform": platform,
            "decision": decision,
            "published": False
        }, 200

    except sqlite3.OperationalError:
        app.logger.exception("Approval log table issue")
        return {
            "success": False,
            "error": "Approval log storage is unavailable."
        }, 500

    except Exception as error:
        app.logger.exception("Approval recording failed")
        return {
            "success": False,
            "error": "Could not record approval.",
            "details": str(error)
        }, 500


# END OF PART 8 OF 10
# ============================================================

# ============================================================
# PART 9 OF 10
# YOUTUBE AI STUDIO PRO - MOBILE DASHBOARD
# ============================================================

DASHBOARD_HTML = r'''
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#101827">
<title>YouTube AI Studio PRO</title>
<style>
:root {
  color-scheme: dark;
  --bg:#101827; --panel:#192438; --panel2:#202e45;
  --text:#f4f7fb; --muted:#aab7ca; --accent:#65a8ff;
  --green:#36c98b; --red:#ff7373; --border:#34445e;
}
* {box-sizing:border-box}
body {
  margin:0; background:var(--bg); color:var(--text);
  font-family:Arial,Helvetica,sans-serif;
}
header {
  padding:22px 15px; background:#152238;
  border-bottom:1px solid var(--border);
}
header h1 {margin:0 0 7px;font-size:23px}
header p {margin:0;color:var(--muted);font-size:13px}
main {max-width:1050px;margin:auto;padding:14px}
.card {
  background:var(--panel); border:1px solid var(--border);
  border-radius:13px; padding:15px; margin-bottom:14px;
}
h2 {font-size:18px;margin:0 0 13px}
h3 {font-size:15px;margin:12px 0 7px}
label {display:block;font-size:13px;color:var(--muted);margin:11px 0 5px}
input,select,textarea {
  width:100%;padding:12px;border-radius:8px;
  border:1px solid var(--border);background:#101a2a;
  color:var(--text);font-size:15px;
}
textarea {min-height:90px;resize:vertical}
button,.action {
  display:inline-block; border:0; border-radius:8px;
  padding:11px 14px; margin:7px 5px 0 0;
  background:var(--accent); color:#081426;
  font-weight:bold; font-size:13px; cursor:pointer;
  text-decoration:none;
}
button.secondary {background:var(--panel2);color:var(--text);border:1px solid var(--border)}
button.green {background:var(--green);color:#06291d}
button:disabled {opacity:.5;cursor:wait}
.grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
.small {font-size:12px;color:var(--muted);line-height:1.5}
.status {padding:10px;border-radius:8px;background:#101a2a;margin:9px 0;white-space:pre-wrap;overflow-wrap:anywhere}
.good {color:var(--green)}
.bad {color:var(--red)}
.project-item {
  padding:12px;margin:8px 0;background:var(--panel2);
  border:1px solid var(--border);border-radius:8px;
}
.project-item button {margin-top:8px}
pre {
  white-space:pre-wrap;overflow-wrap:anywhere;
  background:#101a2a;padding:12px;border-radius:8px;
  font-size:12px;max-height:350px;overflow:auto;
}
hr {border:0;border-top:1px solid var(--border);margin:14px 0}
footer {text-align:center;padding:20px;color:var(--muted);font-size:12px}
.hidden {display:none}
</style>
</head>
<body>
<header>
  <h1>YouTube AI Studio PRO</h1>
  <p>Script • Scenes • Voice • Social Content • Calendar • Video Export</p>
</header>

<main>
  <div class="card">
    <h2>1. Create New Project</h2>
    <label>Channel Name</label>
    <input id="channel" placeholder="Your YouTube channel name">
    <label>Video Topic</label>
    <textarea id="topic" placeholder="Example: AI Future 2027 - What to Expect?"></textarea>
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
        <label>Script Language</label>
        <select id="language">
          <option value="English">English</option>
          <option value="Hindi">Hindi</option>
        </select>
      </div>
      <div>
        <label>Target Audience</label>
        <select id="audience">
          <option value="USA">USA (Primary)</option>
          <option value="India">India</option>
          <option value="USA and India">USA + India</option>
        </select>
      </div>
    </div>
    <button class="green" id="createBtn" onclick="createProject()">Generate Project</button>
    <div id="createStatus" class="status">Ready to create your project.</div>
  </div>

  <div class="card">
    <h2>2. Your Projects</h2>
    <button class="secondary" onclick="loadProjects()">Refresh Projects</button>
    <div id="projectList" class="small">Loading project list...</div>
    <div id="activeProject" class="status">No project selected.</div>
  </div>

  <div class="card">
    <h2>3. Voice Studio</h2>
    <p class="small">Choose a language and voice. Four voice options are available.</p>
    <div class="grid">
      <div>
        <label>Voice</label>
        <select id="voice">
          <option value="hi-IN-MadhurNeural">Hindi Male</option>
          <option value="hi-IN-SwaraNeural">Hindi Female</option>
          <option value="en-US-GuyNeural">English Male</option>
          <option value="en-US-JennyNeural">English Female</option>
        </select>
      </div>
    </div>
    <button onclick="saveVoice()">Save Voice</button>
    <button class="green" onclick="generateAllAudio()">Generate All Scene Audio</button>
    <button class="secondary" onclick="downloadAudioZip()">Download Audio ZIP</button>
    <div id="voiceStatus" class="status">Select a project first.</div>
  </div>

  <div class="card">
    <h2>4. SEO Package</h2>
    <button onclick="runProjectTool('seo','seoStatus')">Generate SEO</button>
    <div id="seoStatus" class="status">SEO results will appear here.</div>
  </div>

  <div class="card">
    <h2>5. Thumbnail Prompt</h2>
    <button onclick="runProjectTool('thumbnail-prompt','thumbnailStatus')">Generate Thumbnail Prompt</button>
    <div id="thumbnailStatus" class="status">Thumbnail prompt will appear here.</div>
  </div>

  <div class="card">
    <h2>6. Image Prompts</h2>
    <button onclick="runProjectTool('image-prompts','imageStatus')">Generate Image Prompts</button>
    <div id="imageStatus" class="status">Image prompts will appear here.</div>
  </div>

  <div class="card">
    <h2>7. Social Media Content</h2>
    <p class="small">Create content packages for YouTube, Instagram and Facebook.</p>
    <button onclick="runProjectTool('social','socialStatus')">Generate Social Package</button>
    <div id="socialStatus" class="status">Social media content will appear here.</div>
  </div>

  <div class="card">
    <h2>8. USA Audience Calendar</h2>
    <button onclick="runProjectTool('calendar','calendarStatus')">Generate 30-Day Calendar</button>
    <div id="calendarStatus" class="status">Calendar will appear here.</div>
  </div>

  <div class="card">
    <h2>9. Upload Scene Media</h2>
    <p class="small">Upload your own scene image or video file. Select the scene number and media type.</p>
    <label>Scene Number</label>
    <input id="sceneNumber" type="number" min="1" value="1">
    <label>Media Type</label>
    <select id="mediaType">
      <option value="video">Video</option>
      <option value="image">Image</option>
    </select>
    <label>Select File</label>
    <input id="mediaFile" type="file" accept="image/*,video/*">
    <button onclick="uploadMedia()">Upload Scene Media</button>
    <div id="mediaStatus" class="status">Select a project and file first.</div>
  </div>

  <div class="card">
    <h2>10. Final Video Export</h2>
    <p class="small">This export joins available scene media and audio using FFmpeg. AI video generation is not included. FFmpeg must be available on the hosting server.</p>
    <button class="green" onclick="exportVideo()">Create Final MP4</button>
    <div id="exportStatus" class="status">Select a project first.</div>
  </div>

  <div class="card">
    <h2>11. Project Backup</h2>
    <button onclick="createBackup()">Create Project Backup</button>
    <div id="backupStatus" class="status">Backup status will appear here.</div>
    <p class="small">Download and keep your backup on your phone. Render Free storage may not be permanent.</p>
  </div>

  <div class="card">
    <h2>12. Publishing Approval</h2>
    <p class="small">Automatic publishing is disabled. This dashboard prepares content; you decide whether and when to publish it manually.</p>
    <div class="status">Publishing: MANUAL ONLY — your approval is required.</div>
  </div>

  <div class="card">
    <h2>13. System Status</h2>
    <button class="secondary" onclick="checkHealth()">Check Application Health</button>
    <div id="healthStatus" class="status">Press the button to check status.</div>
  </div>
</main>

<footer>YouTube AI Studio PRO • Manual publishing control enabled</footer>

<script>
"use strict";

let selectedProjectId = "";

function show(id, message, isError=false) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = message;
  el.className = "status " + (isError ? "bad" : "good");
}

async function api(url, options={}) {
  const response = await fetch(url, options);
  const raw = await response.text();
  let data;
  try {
    data = JSON.parse(raw);
  } catch (_) {
    throw new Error("Server returned an unexpected response. Check the API route and Render logs.");
  }
  if (!response.ok || data.success === false) {
    throw new Error(data.error || data.message || ("Request failed: " + response.status));
  }
  return data;
}

function projectId() {
  if (!selectedProjectId) {
    throw new Error("Please create or select a project first.");
  }
  return encodeURIComponent(selectedProjectId);
}

function displayData(id, data) {
  const el = document.getElementById(id);
  if (!el) return;
  const pre = document.createElement("pre");
  pre.textContent = JSON.stringify(data, null, 2);
  el.replaceChildren(pre);
}

async function createProject() {
  const topic = document.getElementById("topic").value.trim();
  const channel = document.getElementById("channel").value.trim();
  if (!topic) {
    show("createStatus", "Please enter a video topic.", true);
    return;
  }

  const button = document.getElementById("createBtn");
  button.disabled = true;
  show("createStatus", "Generating project... Please wait.");

  try {
    const data = await api("/generate", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        topic:topic,
        channel_name:channel,
        duration:document.getElementById("duration").value,
        language:document.getElementById("language").value,
        audience:document.getElementById("audience").value
      })
    });

    const project = data.project || data.data || data;
    selectedProjectId = String(
      project.id || project.project_id || data.project_id || ""
    );

    if (!selectedProjectId) {
      throw new Error("Project response did not include a project ID.");
    }

    show("createStatus", "Project created successfully. ID: " + selectedProjectId);
    show("activeProject", "Selected project: " + selectedProjectId);
    await loadProjects();
  } catch (error) {
    show("createStatus", error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function loadProjects() {
  const list = document.getElementById("projectList");
  list.textContent = "Loading...";
  try {
    const data = await api("/projects");
    const projects = Array.isArray(data) ? data : (data.projects || []);
    list.replaceChildren();

    if (!projects.length) {
      list.textContent = "No projects found. Create your first project above.";
      return;
    }

    projects.forEach(project => {
      const item = document.createElement("div");
      item.className = "project-item";
      const title = document.createElement("div");
      title.textContent = project.topic || project.title || "Untitled Project";
      const id = document.createElement("div");
      id.className = "small";
      id.textContent = "ID: " + (project.id || project.project_id || "");
      const selectButton = document.createElement("button");
      selectButton.textContent = "Select Project";
      selectButton.onclick = () => {
        selectedProjectId = String(project.id || project.project_id || "");
        show("activeProject", "Selected project: " + selectedProjectId);
      };
      item.append(title, id, selectButton);
      list.appendChild(item);
    });
  } catch (error) {
    list.textContent = "Could not load projects: " + error.message;
  }
}

async function saveVoice() {
  try {
    const id = projectId();
    const voice = document.getElementById("voice").value;
    const data = await api("/api/project/" + id + "/voice", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({voice:voice, voice_id:voice})
    });
    displayData("voiceStatus", data);
  } catch (error) {
    show("voiceStatus", error.message, true);
  }
}

async function generateAllAudio() {
  try {
    show("voiceStatus", "Generating scene audio. Please wait...");
    const data = await api("/api/project/" + projectId() + "/audio/generate-all", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({})
    });
    displayData("voiceStatus", data);
  } catch (error) {
    show("voiceStatus", error.message, true);
  }
}

function downloadAudioZip() {
  try {
    window.location.href = "/api/project/" + projectId() + "/audio-zip";
  } catch (error) {
    show("voiceStatus", error.message, true);
  }
}

async function runProjectTool(route, target) {
  try {
    show(target, "Working...");
    const data = await api("/api/project/" + projectId() + "/" + route, {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({})
    });
    displayData(target, data);
  } catch (error) {
    show(target, error.message, true);
  }
}

async function uploadMedia() {
  try {
    const id = projectId();
    const file = document.getElementById("mediaFile").files[0];
    if (!file) throw new Error("Please choose a file.");

    const number = document.getElementById("sceneNumber").value;
    const type = document.getElementById("mediaType").value;
    if (!number || Number(number) < 1) throw new Error("Enter a valid scene number.");

    const form = new FormData();
    form.append("file", file);

    const route = type === "image" ? "image" : "video";
    show("mediaStatus", "Uploading file...");
    const data = await api("/api/project/" + id + "/scene/" + number + "/" + route, {
      method:"POST",
      body:form
    });
    displayData("mediaStatus", data);
  } catch (error) {
    show("mediaStatus", error.message, true);
  }
}

async function exportVideo() {
  try {
    show("exportStatus", "Preparing MP4 export. This may take some time...");
    const data = await api("/api/project/" + projectId() + "/export-video", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({})
    });
    displayData("exportStatus", data);
  } catch (error) {
    show("exportStatus", error.message, true);
  }
}

async function createBackup() {
  try {
    show("backupStatus", "Creating backup...");
    const data = await api("/api/project/" + projectId() + "/backup", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({})
    });
    displayData("backupStatus", data);
  } catch (error) {
    show("backupStatus", error.message, true);
  }
}

async function checkHealth() {
  try {
    const data = await api("/health");
    displayData("healthStatus", data);
  } catch (error) {
    show("healthStatus", error.message, true);
  }
}

loadProjects();
</script>
</body>
</html>
'''

@app.route("/", methods=["GET"])
def youtube_ai_studio_dashboard():
    return DASHBOARD_HTML

# ============================================================
# END OF PART 9 OF 10
# ============================================================

# ============================================================
# PART 10 OF 10
# YOUTUBE AI STUDIO PRO - FINAL CONFIGURATION
# ============================================================

import os

# Keep Flask request size within the configured upload limit.
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024

# Keep JSON responses readable.
app.config["JSON_SORT_KEYS"] = False

@app.after_request
def add_dashboard_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(404)
def handle_not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({
            "success": False,
            "error": "API endpoint not found",
            "path": request.path
        }), 404

    return (
        "<h2>YouTube AI Studio PRO</h2>"
        "<p>Page not found. Open the dashboard at the home page.</p>"
    ), 404


@app.errorhandler(500)
def handle_internal_error(error):
    app.logger.exception("Internal server error")

    if request.path.startswith("/api/"):
        return jsonify({
            "success": False,
            "error": "Internal server error. Check application logs."
        }), 500

    return (
        "<h2>YouTube AI Studio PRO</h2>"
        "<p>Something went wrong. Please check the application logs.</p>"
    ), 500


def print_startup_information():
    app.logger.info("YouTube AI Studio PRO starting")
    app.logger.info("Database: %s", DB_PATH)
    app.logger.info("Audio directory: %s", AUDIO_DIR)
    app.logger.info("Video directory: %s", VIDEO_DIR)
    app.logger.info("Output directory: %s", OUTPUT_DIR)
    app.logger.info("Publishing automation: DISABLED")
    app.logger.info("Primary audience: USA")
    app.logger.info("Secondary audience: India")


# Run directly only when starting with Python.
# Render Gunicorn uses: gunicorn app:app --bind 0.0.0.0:$PORT
if __name__ == "__main__":
    print_startup_information()
    port = int(os.environ.get("PORT", "10000"))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )

# ============================================================
# END OF PART 10 OF 10
# YOUTUBE AI STUDIO PRO
# ============================================================
