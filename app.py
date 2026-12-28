
# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# NEW ERROR-FIXED VERSION
# PART 1 OF 5
# APPLICATION SETUP + DATABASE + STORAGE + VOICE
# ============================================================

"""
YouTube AI Studio PRO

A Flask-based YouTube creator project manager.

Features are added in Parts 2-5.
This file must be assembled in the given order.
"""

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
import secrets
import subprocess

from pathlib import Path
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask,
    request,
    jsonify,
    send_file,
    send_from_directory,
    render_template_string
)

# ============================================================
# 1. APPLICATION CONFIGURATION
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

APP_NAME = "YouTube AI Studio PRO"
APP_VERSION = "6.0"

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
app.config["JSON_SORT_KEYS"] = False
app.config["JSON_AS_ASCII"] = False

app.secret_key = os.environ.get(
    "SECRET_KEY",
    secrets.token_hex(32)
)

# ============================================================
# 2. PROVIDER CONFIGURATION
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
# 3. LOGGING
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

logger = logging.getLogger(APP_NAME)

# ============================================================
# 4. DATABASE CONNECTION
# ============================================================

def get_db():
    """Create a SQLite database connection."""

    connection = sqlite3.connect(
        str(DB_PATH),
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")

    return connection


# ============================================================
# 5. DATABASE INITIALIZATION
# ============================================================

def init_database():
    """Create all required application tables."""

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

            CREATE INDEX IF NOT EXISTS idx_projects_created
            ON projects(created);

            CREATE INDEX IF NOT EXISTS idx_tasks_project
            ON agent_tasks(project_id);

        """)

        # Database migration for older project databases.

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

        logger.info("Database initialized successfully.")

    except Exception:
        connection.rollback()
        logger.exception("Database initialization failed.")
        raise

    finally:
        connection.close()


# Initialize database.

init_database()

# ============================================================
# 6. GENERAL HELPERS
# ============================================================

def clean_text(value, default=""):
    """Normalize incoming text and limit its length."""

    if value is None:
        return default

    value = str(value).strip()

    return value[:10000]


def safe_filename(value):
    """Create a safe filename without directory traversal."""

    value = clean_text(value, "file")

    value = value.replace("\\", "_")
    value = value.replace("/", "_")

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
    """Read a JSON object from the current request."""

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {}

    return data


def get_topic(data):
    """Find a topic using supported input field names."""

    return clean_text(
        data.get("topic")
        or data.get("video_topic")
        or data.get("title")
        or data.get("prompt")
        or "My New YouTube Video"
    )


def current_timestamp():
    """Return an ISO formatted server timestamp."""

    return datetime.now().isoformat()


# ============================================================
# 7. PROJECT STORAGE
# ============================================================

PROJECTS = {}



def save_project(project_id, project=None):
    """Save a project in SQLite and the local cache."""

    # Support both one-argument and two-argument calls.
    if project is None and isinstance(project_id, dict):
        project = project_id
        project_id = project.get("id")

    if not project_id or not isinstance(project, dict):
        raise ValueError("Invalid project data")
        

    project_id = clean_text(project_id)

    project["id"] = project_id

    created = project.get("created") or current_timestamp()

    project["created"] = created

    PROJECTS[project_id] = project

    connection = get_db()

    try:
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
            project_id,
            clean_text(project.get("title")),
            clean_text(project.get("topic")),
            clean_text(project.get("channel")),
            clean_text(project.get("language")),
            clean_text(project.get("duration")),
            created,
            json.dumps(project, ensure_ascii=False)
        ))

        connection.commit()

    except Exception:
        connection.rollback()
        logger.exception("Project save failed.")
        raise

    finally:
        connection.close()

    return project


def get_project(project_id):
    """Load a complete project from SQLite."""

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
        logger.exception("Project JSON loading failed.")
        return None

    PROJECTS[project_id] = project

    return project


def get_all_projects():
    """Return project summaries in newest-first order."""

    connection = get_db()

    try:
        rows = connection.execute("""

            SELECT
                id,
                title,
                topic,
                channel,
                language,
                duration,
                created

            FROM projects

            ORDER BY created DESC

        """).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


def delete_project(project_id):
    """Delete project data and related database records."""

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

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    PROJECTS.pop(project_id, None)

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
    """Resolve the selected voice to its Edge TTS identifier."""

    voice_name = clean_text(
        voice_name,
        "Hindi Male"
    )

    return VOICE_OPTIONS.get(
        voice_name,
        VOICE_OPTIONS["Hindi Male"]
    )


def get_audio_path(project_id, scene_number):
    """Build a safe MP3 path for a project scene."""

    project_id = safe_filename(project_id)

    scene_number = int(scene_number)

    if scene_number < 1:
        raise ValueError(
            "Scene number must be positive."
        )

    filename = (
        f"{project_id}_scene_{scene_number:02d}.mp3"
    )

    return AUDIO_DIR / filename


async def generate_edge_audio(
    text,
    output_path,
    voice="Hindi Male"
):
    """Generate speech audio using Edge TTS."""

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

        logger.exception("Audio generation failed.")

        return {
            "success": False,
            "error": str(error)
        }


def generate_audio(
    text,
    output_path,
    voice="Hindi Male"
):
    """Run the asynchronous audio engine from a Flask handler."""

    try:
        return asyncio.run(
            generate_edge_audio(
                text,
                output_path,
                voice
            )
        )

    except Exception as error:

        logger.exception("Audio execution failed.")

        return {
            "success": False,
            "error": str(error)
        }


# ============================================================
# END OF PART 1 OF 5
# NEXT: PART 2 - PROJECT GENERATOR + API ROUTES
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO - PART 2 OF 5
# PROJECT GENERATOR, SCENE PLANNER AND API ROUTES
# ============================================================

import uuid
import json
from datetime import datetime


# ------------------------------------------------------------
# PROJECT CONTENT HELPERS
# ------------------------------------------------------------

def make_project_id():
    return uuid.uuid4().hex


def split_into_sentences(text):
    text = clean_text(text)
    if not text:
        return []

    import re

    parts = re.split(r'(?<=[.!?।])\s+', text)
    return [item.strip() for item in parts if item.strip()]


def create_script(topic, channel_name="My YouTube Channel",
                  language="English", duration=3):

    topic = clean_text(topic)
    channel_name = clean_text(channel_name) or "My YouTube Channel"

    if language.lower() in ("hindi", "हिंदी"):
        intro = (
            f"नमस्कार दोस्तों! स्वागत है आपका {channel_name} पर। "
            f"आज हम बात करेंगे {topic} के बारे में।"
        )
        body = [
            f"सबसे पहले समझते हैं कि {topic} क्या है।",
            f"{topic} हमारे जीवन और भविष्य से किस तरह जुड़ा हुआ है?",
            f"इस विषय के कुछ महत्वपूर्ण पहलुओं को समझना जरूरी है।",
            f"आने वाले समय में {topic} से कई नए अवसर सामने आ सकते हैं।",
            f"हमें इस विषय की जानकारी समझदारी और जिम्मेदारी से लेनी चाहिए।",
            f"आइए अब इस विषय के मुख्य बिंदुओं को दोबारा समझते हैं।"
        ]
        ending = (
            "अगर आपको यह जानकारी उपयोगी लगी हो, तो वीडियो को लाइक करें "
            "और ऐसे ही वीडियो के लिए चैनल को सब्सक्राइब करें। धन्यवाद!"
        )
    else:
        intro = (
            f"Welcome back to {channel_name}! "
            f"Today we are exploring {topic}."
        )
        body = [
            f"First, let's understand what {topic} means.",
            f"Why is {topic} becoming an important topic today?",
            f"There are several key points worth understanding.",
            f"Let's explore how {topic} may affect our future.",
            f"It is important to approach this topic with curiosity and responsibility.",
            f"Now let's review the most important ideas from this video."
        ]
        ending = (
            "If you found this video useful, please like the video "
            "and subscribe for more helpful content. Thanks for watching!"
        )

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        duration = 3

    duration = max(1, min(duration, 60))

    # Longer duration creates a longer structured script.
    target_sections = max(3, duration * 3)

    paragraphs = [intro]
    for index in range(target_sections):
        paragraphs.append(body[index % len(body)])

    paragraphs.append(ending)

    return "\n\n".join(paragraphs)


def create_scene_plan(script, topic, language="English",
                      scene_count=10):

    sentences = split_into_sentences(script)

    try:
        scene_count = int(scene_count)
    except (TypeError, ValueError):
        scene_count = 10

    scene_count = max(1, min(scene_count, 30))

    if not sentences:
        sentences = [clean_text(topic) or "Video introduction"]

    scenes = []

    for index in range(scene_count):
        sentence = sentences[index % len(sentences)]

        if language.lower() in ("hindi", "हिंदी"):
            visual_prompt = (
                f"{topic}, cinematic documentary scene, realistic "
                "environment, natural lighting, detailed background, "
                "no text, no watermark"
            )
        else:
            visual_prompt = (
                f"{topic}, cinematic documentary visual, realistic "
                "environment, natural lighting, detailed background, "
                "no text, no watermark"
            )

        scenes.append({
            "scene_number": index + 1,
            "scene_name": f"Scene {index + 1:02d}",
            "voice_text": sentence,
            "image_prompt": visual_prompt,
            "duration_seconds": 6,
            "audio_file": "",
            "image_file": "",
            "status": "planned"
        })

    return scenes


def build_project(data):

    topic = get_topic(data)

    if not topic:
        raise ValueError("Please enter a video topic.")

    channel_name = clean_text(
        data.get("channel_name")
        or data.get("channel")
        or data.get("youtube_name")
        or "My YouTube Channel"
    )

    language = clean_text(data.get("language") or "English")

    duration = data.get("duration", 3)

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        duration = 3

    duration = max(1, min(duration, 60))

    scene_count = data.get("scene_count", 10)

    try:
        scene_count = int(scene_count)
    except (TypeError, ValueError):
        scene_count = 10

    scene_count = max(1, min(scene_count, 30))

    script = create_script(
        topic=topic,
        channel_name=channel_name,
        language=language,
        duration=duration
    )

    scenes = create_scene_plan(
        script=script,
        topic=topic,
        language=language,
        scene_count=scene_count
    )

    project_id = make_project_id()

    project = {
        "id": project_id,
        "channel_name": channel_name,
        "topic": topic,
        "language": language,
        "duration": duration,
        "scene_count": scene_count,
        "script": script,
        "scenes": scenes,
        "created_at": current_timestamp(),
        "updated_at": current_timestamp(),
        "status": "created",
        "seo": {},
        "thumbnail": {},
        "audio_files": [],
        "video_file": "",
        "export_file": ""
    }

    return project


# ------------------------------------------------------------
# BASIC WEB PAGES
# ------------------------------------------------------------

@app.route("/", methods=["GET"])
def home():

    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport"
              content="width=device-width, initial-scale=1.0">
        <title>YouTube AI Studio PRO</title>
        <style>
            body {
                margin: 0;
                padding: 20px;
                background: #101827;
                color: white;
                font-family: Arial, sans-serif;
            }
            .container {
                max-width: 850px;
                margin: auto;
            }
            .panel {
                background: #1d293b;
                padding: 18px;
                border-radius: 12px;
                margin: 15px 0;
            }
            input, select, textarea, button {
                box-sizing: border-box;
                width: 100%;
                padding: 12px;
                margin: 7px 0;
                border-radius: 7px;
                border: 1px solid #526078;
                font-size: 16px;
            }
            button {
                background: #2563eb;
                color: white;
                border: 0;
                font-weight: bold;
            }
            pre {
                white-space: pre-wrap;
                overflow-wrap: anywhere;
            }
        </style>
    </head>
    <body>
      <div class="container">
        <h1>YouTube AI Studio PRO</h1>
        <p>Script • Scenes • Voice • Project Generator</p>

        <div class="panel">
          <h2>Project Generator</h2>

          <label>Channel Name</label>
          <input id="channel" placeholder="My YouTube Channel">

          <label>Video Topic</label>
          <textarea id="topic"
                    rows="3"
                    placeholder="Enter your video topic"></textarea>

          <label>Language</label>
          <select id="language">
            <option>English</option>
            <option>Hindi</option>
          </select>

          <label>Duration</label>
          <select id="duration">
            <option value="1">1 minute</option>
            <option value="3" selected>3 minutes</option>
            <option value="5">5 minutes</option>
            <option value="10">10 minutes</option>
          </select>

          <label>Number of Scenes</label>
          <select id="scene_count">
            <option value="6">6 Scenes</option>
            <option value="10" selected>10 Scenes</option>
            <option value="20">20 Scenes</option>
            <option value="30">30 Scenes</option>
          </select>

          <button onclick="createProject()">
            Generate Project
          </button>

          <p id="message"></p>
        </div>

        <div class="panel">
          <h2>Generated Project</h2>
          <pre id="result">Your project will appear here.</pre>
        </div>

        <div class="panel">
          <h2>Project List</h2>
          <button onclick="loadProjects()">Refresh Projects</button>
          <pre id="projects">No projects loaded.</pre>
        </div>
      </div>

      <script>
        async function createProject() {
          const message = document.getElementById("message");
          const result = document.getElementById("result");

          const data = {
            channel_name: document.getElementById("channel").value,
            topic: document.getElementById("topic").value,
            language: document.getElementById("language").value,
            duration: document.getElementById("duration").value,
            scene_count: document.getElementById("scene_count").value
          };

          if (!data.topic.trim()) {
            message.textContent = "Please enter a video topic.";
            return;
          }

          message.textContent = "Generating project...";
          result.textContent = "";

          try {
            const response = await fetch("/api/generate", {
              method: "POST",
              headers: {
                "Content-Type": "application/json"
              },
              body: JSON.stringify(data)
            });

            const output = await response.json();

            if (!response.ok || !output.success) {
              throw new Error(output.error || "Project generation failed.");
            }

            message.textContent = "Project generated successfully.";
            result.textContent = JSON.stringify(
              output.project, null, 2
            );

            loadProjects();

          } catch (error) {
            message.textContent = error.message;
          }
        }

        async function loadProjects() {
          const box = document.getElementById("projects");
          box.textContent = "Loading projects...";

          try {
            const response = await fetch("/api/projects");
            const output = await response.json();

            if (!response.ok || !output.success) {
              throw new Error(output.error || "Could not load projects.");
            }

            box.textContent = JSON.stringify(
              output.projects, null, 2
            );

          } catch (error) {
            box.textContent = error.message;
          }
        }
      </script>
    </body>
    </html>
    """


# ------------------------------------------------------------
# HEALTH AND STATUS
# ------------------------------------------------------------

@app.route("/health", methods=["GET"])
@app.route("/api/health", methods=["GET"])
def health():

    return {
        "success": True,
        "status": "healthy",
        "application": "YouTube AI Studio PRO",
        "time": current_timestamp()
    }, 200


@app.route("/api/status", methods=["GET"])
def api_status():

    return {
        "success": True,
        "application": "YouTube AI Studio PRO",
        "text_provider": "template",
        "audio_provider": "edge-tts",
        "image_provider": "not_configured",
        "music_provider": "not_configured",
        "video_provider": "not_configured",
        "message": "Template script generation and Edge TTS are available."
    }, 200


# ------------------------------------------------------------
# PROJECT GENERATION API
# ------------------------------------------------------------

@app.route("/generate", methods=["POST"])
@app.route("/api/generate", methods=["POST"])
def generate_project_api():

    try:
        data = get_json()

        project = build_project(data)

        save_project(project)

        return {
            "success": True,
            "message": "Project created successfully.",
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
            "error": "Project generation failed: " + str(error)
        }, 500


# ------------------------------------------------------------
# PROJECT LIST API
# ------------------------------------------------------------

@app.route("/projects", methods=["GET"])
@app.route("/api/projects", methods=["GET"])
def projects_api():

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
            "error": str(error),
            "projects": []
        }, 500


# ------------------------------------------------------------
# SINGLE PROJECT API
# ------------------------------------------------------------

@app.route("/project/<project_id>", methods=["GET"])
@app.route("/api/project/<project_id>", methods=["GET"])
def single_project_api(project_id):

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
        app.logger.exception("Project read failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# DELETE PROJECT API
# ------------------------------------------------------------

@app.route("/api/project/<project_id>", methods=["DELETE"])
def delete_project_api(project_id):

    try:
        deleted = delete_project(project_id)

        if not deleted:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        return {
            "success": True,
            "message": "Project deleted."
        }, 200

    except Exception as error:
        app.logger.exception("Project delete failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ============================================================
# END OF PART 2 OF 5
# NEXT: PART 3
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO - PART 3 OF 5
# SCENE AUDIO, VOICE GENERATION AND AUDIO ZIP EXPORT
# ============================================================

import asyncio
import os
import zipfile
import edge_tts

from flask import send_file, abort


# ------------------------------------------------------------
# AUDIO STORAGE
# ------------------------------------------------------------

AUDIO_OUTPUT_DIR = os.path.join(
    os.getcwd(),
    "static",
    "audio"
)

os.makedirs(AUDIO_OUTPUT_DIR, exist_ok=True)


# ------------------------------------------------------------
# VOICE OPTIONS
# ------------------------------------------------------------

VOICE_OPTIONS = {
    "hindi_male": "hi-IN-MadhurNeural",
    "hindi_female": "hi-IN-SwaraNeural",
    "english_male": "en-US-GuyNeural",
    "english_female": "en-US-JennyNeural"
}


def choose_voice(language="English", voice_type="female"):

    language = clean_text(language).lower()
    voice_type = clean_text(voice_type).lower()

    if language in ("hindi", "हिंदी"):
        if voice_type == "male":
            return VOICE_OPTIONS["hindi_male"]
        return VOICE_OPTIONS["hindi_female"]

    if voice_type == "male":
        return VOICE_OPTIONS["english_male"]

    return VOICE_OPTIONS["english_female"]


# ------------------------------------------------------------
# EDGE TTS AUDIO CREATION
# ------------------------------------------------------------

async def edge_tts_create_file(text, voice, output_path):

    communicator = edge_tts.Communicate(
        text=text,
        voice=voice
    )

    await communicator.save(output_path)


def create_scene_audio_file(text, voice, output_path):

    text = clean_text(text)

    if not text:
        raise ValueError("Audio text cannot be empty.")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    asyncio.run(
        edge_tts_create_file(
            text=text,
            voice=voice,
            output_path=output_path
        )
    )

    if not os.path.exists(output_path):
        raise RuntimeError("Audio file was not created.")

    if os.path.getsize(output_path) <= 0:
        raise RuntimeError("Generated audio file is empty.")

    return output_path


# ------------------------------------------------------------
# AUDIO FILE URL HELPER
# ------------------------------------------------------------

def audio_public_url(filename):

    return "/audio/" + safe_filename(filename)


# ------------------------------------------------------------
# AUDIO DOWNLOAD ROUTE
# ------------------------------------------------------------

@app.route("/audio/<filename>", methods=["GET"])
def serve_audio_file(filename):

    filename = safe_filename(filename)
    file_path = os.path.join(AUDIO_OUTPUT_DIR, filename)

    if not os.path.isfile(file_path):
        abort(404)

    return send_file(
        file_path,
        mimetype="audio/mpeg",
        as_attachment=False,
        download_name=filename
    )


# ------------------------------------------------------------
# GENERATE AUDIO FOR ONE SCENE
# ------------------------------------------------------------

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

        data = get_json()

        scene = scenes[scene_number - 1]

        voice_type = data.get("voice_type", "female")
        language = project.get("language", "English")

        voice = choose_voice(language, voice_type)

        text = clean_text(
            data.get("text")
            or scene.get("voice_text")
            or ""
        )

        if not text:
            return {
                "success": False,
                "error": "Scene voice text is empty."
            }, 400

        filename = safe_filename(
            f"{project_id}_scene_{scene_number:02d}.mp3"
        )

        output_path = os.path.join(
            AUDIO_OUTPUT_DIR,
            filename
        )

        create_scene_audio_file(
            text=text,
            voice=voice,
            output_path=output_path
        )

        scene["voice_text"] = text
        scene["audio_file"] = filename
        scene["audio_url"] = audio_public_url(filename)
        scene["voice_name"] = voice
        scene["status"] = "audio_generated"

        project["scenes"] = scenes
        project["updated_at"] = current_timestamp()

        audio_files = project.get("audio_files", [])

        if filename not in audio_files:
            audio_files.append(filename)

        project["audio_files"] = audio_files

        save_project(project)

        return {
            "success": True,
            "message": "Scene audio generated.",
            "scene_number": scene_number,
            "voice": voice,
            "audio_file": filename,
            "audio_url": audio_public_url(filename)
        }, 200

    except Exception as error:
        app.logger.exception("Single scene audio failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# GENERATE AUDIO FOR ALL SCENES
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/generate-audio",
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

        data = get_json()

        voice_type = data.get("voice_type", "female")
        language = project.get("language", "English")

        voice = choose_voice(language, voice_type)

        scenes = project.get("scenes", [])

        if not scenes:
            return {
                "success": False,
                "error": "No scenes found in this project."
            }, 400

        generated = []
        failed = []

        for index, scene in enumerate(scenes, start=1):

            text = clean_text(scene.get("voice_text", ""))

            if not text:
                failed.append({
                    "scene_number": index,
                    "error": "Empty voice text."
                })
                continue

            filename = safe_filename(
                f"{project_id}_scene_{index:02d}.mp3"
            )

            output_path = os.path.join(
                AUDIO_OUTPUT_DIR,
                filename
            )

            try:
                create_scene_audio_file(
                    text=text,
                    voice=voice,
                    output_path=output_path
                )

                scene["audio_file"] = filename
                scene["audio_url"] = audio_public_url(filename)
                scene["voice_name"] = voice
                scene["status"] = "audio_generated"

                generated.append({
                    "scene_number": index,
                    "audio_file": filename,
                    "audio_url": audio_public_url(filename)
                })

            except Exception as scene_error:
                app.logger.exception(
                    "Audio failed for scene %s",
                    index
                )

                failed.append({
                    "scene_number": index,
                    "error": str(scene_error)
                })

        project["scenes"] = scenes
        project["updated_at"] = current_timestamp()

        audio_files = project.get("audio_files", [])

        for item in generated:
            if item["audio_file"] not in audio_files:
                audio_files.append(item["audio_file"])

        project["audio_files"] = audio_files

        save_project(project)

        return {
            "success": len(generated) > 0,
            "message": "Scene audio generation finished.",
            "voice": voice,
            "generated_count": len(generated),
            "failed_count": len(failed),
            "generated": generated,
            "failed": failed
        }, 200

    except Exception as error:
        app.logger.exception("All scene audio failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# GENERATE FULL SCRIPT AUDIO
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/full-audio",
    methods=["POST"]
)
def generate_full_script_audio(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        data = get_json()

        script = clean_text(
            data.get("script")
            or project.get("script", "")
        )

        if not script:
            return {
                "success": False,
                "error": "Project script is empty."
            }, 400

        voice_type = data.get("voice_type", "female")

        voice = choose_voice(
            project.get("language", "English"),
            voice_type
        )

        filename = safe_filename(
            f"{project_id}_full_script.mp3"
        )

        output_path = os.path.join(
            AUDIO_OUTPUT_DIR,
            filename
        )

        create_scene_audio_file(
            text=script,
            voice=voice,
            output_path=output_path
        )

        project["full_audio_file"] = filename
        project["full_audio_url"] = audio_public_url(filename)
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "message": "Full script audio generated.",
            "voice": voice,
            "audio_file": filename,
            "audio_url": audio_public_url(filename)
        }, 200

    except Exception as error:
        app.logger.exception("Full script audio failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# AUDIO ZIP EXPORT
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/audio-zip",
    methods=["GET"]
)
def export_project_audio_zip(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        scenes = project.get("scenes", [])

        zip_filename = safe_filename(
            f"{project_id}_audio.zip"
        )

        zip_path = os.path.join(
            AUDIO_OUTPUT_DIR,
            zip_filename
        )

        added_files = 0

        with zipfile.ZipFile(
            zip_path,
            "w",
            compression=zipfile.ZIP_DEFLATED
        ) as archive:

            for index, scene in enumerate(scenes, start=1):

                filename = scene.get("audio_file", "")

                if not filename:
                    continue

                filename = safe_filename(filename)

                source_path = os.path.join(
                    AUDIO_OUTPUT_DIR,
                    filename
                )

                if not os.path.isfile(source_path):
                    continue

                archive.write(
                    source_path,
                    arcname=f"Scene_{index:02d}.mp3"
                )

                added_files += 1

            full_audio = project.get("full_audio_file", "")

            if full_audio:
                full_audio = safe_filename(full_audio)

                full_path = os.path.join(
                    AUDIO_OUTPUT_DIR,
                    full_audio
                )

                if os.path.isfile(full_path):
                    archive.write(
                        full_path,
                        arcname="Full_Script_Audio.mp3"
                    )
                    added_files += 1

        if added_files == 0:
            return {
                "success": False,
                "error": "No generated audio files are available."
            }, 404

        return send_file(
            zip_path,
            mimetype="application/zip",
            as_attachment=True,
            download_name=zip_filename
        )

    except Exception as error:
        app.logger.exception("Audio ZIP export failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# AUDIO STATUS API
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/audio-status",
    methods=["GET"]
)
def project_audio_status(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        result = []

        for index, scene in enumerate(
            project.get("scenes", []),
            start=1
        ):

            filename = scene.get("audio_file", "")
            exists = False

            if filename:
                filename = safe_filename(filename)

                exists = os.path.isfile(
                    os.path.join(AUDIO_OUTPUT_DIR, filename)
                )

            result.append({
                "scene_number": index,
                "audio_file": filename,
                "audio_exists": exists,
                "audio_url": (
                    audio_public_url(filename)
                    if exists else ""
                )
            })

        return {
            "success": True,
            "project_id": project_id,
            "scenes": result
        }, 200

    except Exception as error:
        app.logger.exception("Audio status failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ============================================================
# END OF PART 3 OF 5
# NEXT: PART 4
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO - PART 4 OF 5
# SEO, THUMBNAIL, IMAGE PROMPTS, SHORTS AND CONTENT CALENDAR
# ============================================================


# ------------------------------------------------------------
# SEO GENERATOR
# ------------------------------------------------------------

def generate_seo_content(topic, channel_name="My YouTube Channel",
                         language="English"):

    topic = clean_text(topic)
    channel_name = clean_text(channel_name)

    if not topic:
        raise ValueError("Topic is required for SEO.")

    import re

    words = re.findall(r"[A-Za-z0-9]+", topic.lower())

    keywords = []
    for word in words:
        if len(word) > 2 and word not in keywords:
            keywords.append(word)

    if not keywords:
        keywords = ["youtube", "video", "information"]

    tags = list(keywords)

    extra_tags = [
        "explained",
        "latest updates",
        "future technology",
        "educational video",
        "informative video",
        "youtube shorts",
        "knowledge",
        "trending topics"
    ]

    for tag in extra_tags:
        if tag not in tags:
            tags.append(tag)

    tags = tags[:20]

    if language.lower() in ("hindi", "हिंदी"):
        title = f"{topic} | पूरी जानकारी हिंदी में"
        description = (
            f"इस वीडियो में हम {topic} के बारे में विस्तार से जानेंगे। "
            f"वीडियो को अंत तक देखें और ऐसी ही जानकारी के लिए "
            f"{channel_name} को सब्सक्राइब करें।"
        )
    else:
        title = f"{topic} | Complete Guide and Explanation"
        description = (
            f"In this video, we explore {topic}. "
            f"Watch until the end for useful information and insights. "
            f"Subscribe to {channel_name} for more educational videos."
        )

    return {
        "title": title[:100],
        "description": description,
        "tags": tags,
        "hashtags": [
            "#" + word.replace(" ", "")
            for word in tags[:5]
        ]
    }


@app.route("/api/project/<project_id>/seo", methods=["POST"])
def project_seo_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        data = get_json()

        topic = clean_text(
            data.get("topic") or project.get("topic", "")
        )

        seo = generate_seo_content(
            topic,
            project.get("channel_name", ""),
            project.get("language", "English")
        )

        project["seo"] = seo
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "seo": seo
        }, 200

    except Exception as error:
        app.logger.exception("SEO generation failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# THUMBNAIL IDEA GENERATOR
# ------------------------------------------------------------

def generate_thumbnail_ideas(topic, language="English"):

    topic = clean_text(topic)

    if not topic:
        raise ValueError("Topic is required.")

    if language.lower() in ("hindi", "हिंदी"):
        headline = f"{topic} की पूरी सच्चाई"
    else:
        headline = f"The Truth About {topic}"

    return {
        "topic": topic,
        "headline_idea": headline[:80],
        "design_style": "Cinematic YouTube thumbnail",
        "visual_direction": (
            f"Create a clear, high-contrast visual about {topic}. "
            "Use one main subject, strong lighting, clean composition, "
            "and space for a short headline."
        ),
        "aspect_ratio": "16:9",
        "image_generation_status": "prompt_only",
        "note": "This creates a design idea, not an actual image."
    }


@app.route(
    "/api/project/<project_id>/thumbnail",
    methods=["POST"]
)
def project_thumbnail_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        data = get_json()

        topic = clean_text(
            data.get("topic") or project.get("topic", "")
        )

        thumbnail = generate_thumbnail_ideas(
            topic,
            project.get("language", "English")
        )

        project["thumbnail"] = thumbnail
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "thumbnail": thumbnail
        }, 200

    except Exception as error:
        app.logger.exception("Thumbnail idea generation failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# IMAGE PROMPT GENERATOR
# ------------------------------------------------------------

def generate_image_prompts(project):

    topic = clean_text(project.get("topic", ""))

    prompts = []

    for scene in project.get("scenes", []):

        prompt = clean_text(
            scene.get("image_prompt", "")
        )

        prompts.append({
            "scene_number": scene.get("scene_number"),
            "scene_name": scene.get("scene_name"),
            "prompt": prompt or (
                f"Cinematic realistic visual about {topic}, "
                "natural lighting, detailed environment, "
                "no text, no watermark."
            )
        })

    return {
        "success": True,
        "topic": topic,
        "count": len(prompts),
        "prompts": prompts,
        "image_generation_status": "prompt_only"
    }


@app.route(
    "/api/project/<project_id>/image-prompts",
    methods=["GET"]
)
def project_image_prompts_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        return generate_image_prompts(project), 200

    except Exception as error:
        app.logger.exception("Image prompt generation failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# SHORTS SCRIPT GENERATOR
# ------------------------------------------------------------

def generate_shorts_script(topic, language="English"):

    topic = clean_text(topic)

    if not topic:
        raise ValueError("Topic is required.")

    if language.lower() in ("hindi", "हिंदी"):
        script = (
            f"क्या आप जानते हैं {topic} के बारे में? "
            f"यह विषय आज बहुत महत्वपूर्ण है। "
            f"आइए इसे आसान शब्दों में समझते हैं। "
            f"{topic} से जुड़ी यह जानकारी आपके लिए उपयोगी हो सकती है। "
            f"ऐसी ही जानकारी के लिए चैनल को सब्सक्राइब करें।"
        )
    else:
        script = (
            f"Did you know about {topic}? "
            f"This is an interesting topic worth understanding. "
            f"Let's explore the key idea in simple words. "
            f"Follow for more useful information and updates."
        )

    return {
        "topic": topic,
        "script": script,
        "format": "YouTube Shorts",
        "suggested_aspect_ratio": "9:16",
        "duration_target_seconds": 30
    }


@app.route(
    "/api/project/<project_id>/shorts",
    methods=["POST"]
)
def project_shorts_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        shorts = generate_shorts_script(
            project.get("topic", ""),
            project.get("language", "English")
        )

        project["shorts"] = shorts
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "shorts": shorts
        }, 200

    except Exception as error:
        app.logger.exception("Shorts generation failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# SEVEN DAY CONTENT CALENDAR
# ------------------------------------------------------------

def generate_content_calendar(topic, language="English"):

    topic = clean_text(topic)

    if not topic:
        raise ValueError("Topic is required.")

    formats = [
        "Introduction",
        "Beginner Guide",
        "Important Facts",
        "Common Questions",
        "Detailed Explanation",
        "Short Video",
        "Weekly Summary"
    ]

    calendar = []

    for index, content_type in enumerate(formats, start=1):

        if language.lower() in ("hindi", "हिंदी"):
            title = f"{topic} - {content_type}"
        else:
            title = f"{topic}: {content_type}"

        calendar.append({
            "day": index,
            "content_type": content_type,
            "video_topic": title,
            "format": "Shorts" if index == 6 else "Long Video",
            "status": "planned"
        })

    return calendar


@app.route(
    "/api/project/<project_id>/calendar",
    methods=["GET", "POST"]
)
def project_calendar_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        calendar = generate_content_calendar(
            project.get("topic", ""),
            project.get("language", "English")
        )

        project["calendar"] = calendar
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "calendar": calendar
        }, 200

    except Exception as error:
        app.logger.exception("Calendar generation failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# PROJECT NOTES
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/notes",
    methods=["GET", "POST"]
)
def project_notes_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        if request.method == "GET":
            return {
                "success": True,
                "notes": project.get("notes", "")
            }, 200

        data = get_json()

        notes = clean_text(data.get("notes", ""))

        project["notes"] = notes
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "message": "Project notes saved.",
            "notes": notes
        }, 200

    except Exception as error:
        app.logger.exception("Project notes failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# PROJECT BACKUP DOWNLOAD
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/backup",
    methods=["GET"]
)
def project_backup_api(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        backup_dir = os.path.join(
            os.getcwd(),
            "backups"
        )

        os.makedirs(backup_dir, exist_ok=True)

        filename = safe_filename(
            f"{project_id}_backup.json"
        )

        backup_path = os.path.join(
            backup_dir,
            filename
        )

        with open(
            backup_path,
            "w",
            encoding="utf-8"
        ) as backup_file:

            json.dump(
                project,
                backup_file,
                ensure_ascii=False,
                indent=2
            )

        return send_file(
            backup_path,
            mimetype="application/json",
            as_attachment=True,
            download_name=filename
        )

    except Exception as error:
        app.logger.exception("Project backup failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ============================================================
# END OF PART 4 OF 5
# NEXT: PART 5
# ============================================================

# ============================================================
# YOUTUBE AI STUDIO PRO - PART 5 OF 5
# FINAL EXPORT, PROJECT UPDATE, ERROR HANDLING AND STARTUP
# ============================================================

import shutil
import subprocess
import tempfile

from flask import request


# ------------------------------------------------------------
# VIDEO STORAGE
# ------------------------------------------------------------

VIDEO_OUTPUT_DIR = os.path.join(
    os.getcwd(),
    "static",
    "video"
)

os.makedirs(VIDEO_OUTPUT_DIR, exist_ok=True)


# ------------------------------------------------------------
# CHECK FFMPEG
# ------------------------------------------------------------

def get_ffmpeg_path():

    return shutil.which("ffmpeg")


def ffmpeg_available():

    return get_ffmpeg_path() is not None


# ------------------------------------------------------------
# VIDEO EXPORT STATUS
# ------------------------------------------------------------

@app.route("/api/export/status", methods=["GET"])
def export_status_api():

    return {
        "success": True,
        "ffmpeg_available": ffmpeg_available(),
        "video_export": (
            "available"
            if ffmpeg_available()
            else "not_configured"
        ),
        "message": (
            "FFmpeg is available."
            if ffmpeg_available()
            else "FFmpeg was not found on this server."
        )
    }, 200


# ------------------------------------------------------------
# FINAL VIDEO EXPORT
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/export-video",
    methods=["POST"]
)
def export_project_video(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        ffmpeg_path = get_ffmpeg_path()

        if not ffmpeg_path:
            return {
                "success": False,
                "error": (
                    "FFmpeg is not installed on this server. "
                    "Video export is currently unavailable."
                ),
                "video_export": "not_configured"
            }, 503

        scenes = project.get("scenes", [])

        audio_paths = []

        for scene in scenes:

            filename = scene.get("audio_file", "")

            if not filename:
                continue

            filename = safe_filename(filename)

            audio_path = os.path.join(
                AUDIO_OUTPUT_DIR,
                filename
            )

            if os.path.isfile(audio_path):
                audio_paths.append(audio_path)

        if not audio_paths:
            return {
                "success": False,
                "error": (
                    "No generated scene audio found. "
                    "Generate scene audio before exporting."
                )
            }, 400

        output_filename = safe_filename(
            f"{project_id}_final.mp4"
        )

        output_path = os.path.join(
            VIDEO_OUTPUT_DIR,
            output_filename
        )

        command = [
            ffmpeg_path,
            "-y",
            "-f", "lavfi",
            "-i", "color=c=black:s=1280x720:r=25",
            "-i", audio_paths[0],
            "-c:v", "libx264",
            "-tune", "stillimage",
            "-c:a", "aac",
            "-b:a", "128k",
            "-shortest",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            output_path
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=600
        )

        if result.returncode != 0:
            app.logger.error(
                "FFmpeg export error: %s",
                result.stderr[-3000:]
            )

            return {
                "success": False,
                "error": "FFmpeg could not create the video."
            }, 500

        if not os.path.isfile(output_path):
            return {
                "success": False,
                "error": "Video output file was not created."
            }, 500

        if os.path.getsize(output_path) <= 0:
            return {
                "success": False,
                "error": "Video output file is empty."
            }, 500

        project["video_file"] = output_filename
        project["video_url"] = (
            "/video/" + output_filename
        )
        project["status"] = "video_exported"
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "message": "Basic video export completed.",
            "video_file": output_filename,
            "video_url": project["video_url"],
            "note": (
                "This basic export uses a black background and "
                "the first available scene audio. It does not "
                "combine scene images or all scene audio."
            )
        }, 200

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": "Video export timed out."
        }, 504

    except Exception as error:
        app.logger.exception("Final video export failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# VIDEO DOWNLOAD ROUTE
# ------------------------------------------------------------

@app.route("/video/<filename>", methods=["GET"])
def download_video_file(filename):

    filename = safe_filename(filename)

    file_path = os.path.join(
        VIDEO_OUTPUT_DIR,
        filename
    )

    if not os.path.isfile(file_path):
        abort(404)

    return send_file(
        file_path,
        mimetype="video/mp4",
        as_attachment=True,
        download_name=filename
    )


# ------------------------------------------------------------
# UPDATE PROJECT SCRIPT
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/update-script",
    methods=["POST"]
)
def update_project_script(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        data = get_json()

        script = clean_text(data.get("script", ""))

        if not script:
            return {
                "success": False,
                "error": "Script cannot be empty."
            }, 400

        project["script"] = script
        project["scenes"] = create_scene_plan(
            script,
            project.get("topic", ""),
            project.get("language", "English"),
            project.get("scene_count", 10)
        )

        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "message": "Project script updated.",
            "project": project
        }, 200

    except Exception as error:
        app.logger.exception("Script update failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# UPDATE ONE SCENE
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/scene/<int:scene_number>",
    methods=["POST"]
)
def update_project_scene(project_id, scene_number):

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

        data = get_json()

        scene = scenes[scene_number - 1]

        if "voice_text" in data:
            scene["voice_text"] = clean_text(
                data.get("voice_text", "")
            )

        if "image_prompt" in data:
            scene["image_prompt"] = clean_text(
                data.get("image_prompt", "")
            )

        project["scenes"] = scenes
        project["updated_at"] = current_timestamp()

        save_project(project)

        return {
            "success": True,
            "message": "Scene updated.",
            "scene": scene
        }, 200

    except Exception as error:
        app.logger.exception("Scene update failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# DOWNLOAD PROJECT JSON
# ------------------------------------------------------------

@app.route(
    "/api/project/<project_id>/download",
    methods=["GET"]
)
def download_project_json(project_id):

    try:
        project = get_project(project_id)

        if not project:
            return {
                "success": False,
                "error": "Project not found."
            }, 404

        export_dir = os.path.join(
            os.getcwd(),
            "backups"
        )

        os.makedirs(export_dir, exist_ok=True)

        filename = safe_filename(
            f"{project_id}_project.json"
        )

        export_path = os.path.join(
            export_dir,
            filename
        )

        with open(
            export_path,
            "w",
            encoding="utf-8"
        ) as output_file:

            json.dump(
                project,
                output_file,
                ensure_ascii=False,
                indent=2
            )

        return send_file(
            export_path,
            mimetype="application/json",
            as_attachment=True,
            download_name=filename
        )

    except Exception as error:
        app.logger.exception("Project download failed")

        return {
            "success": False,
            "error": str(error)
        }, 500


# ------------------------------------------------------------
# GLOBAL ERROR HANDLERS
# ------------------------------------------------------------

@app.errorhandler(404)
def page_not_found(error):

    if request.path.startswith("/api/"):
        return {
            "success": False,
            "error": "API endpoint or resource not found."
        }, 404

    return "Page not found.", 404


@app.errorhandler(500)
def internal_server_error(error):

    app.logger.exception("Internal server error")

    if request.path.startswith("/api/"):
        return {
            "success": False,
            "error": "Internal server error."
        }, 500

    return "Internal server error.", 500


# ------------------------------------------------------------
# APPLICATION STARTUP
# ------------------------------------------------------------

if __name__ == "__main__":

    port = int(os.environ.get("PORT", 5000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )


# ============================================================
# END OF PART 5 OF 5
# YOUTUBE AI STUDIO PRO
# ============================================================
