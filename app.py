
# ============================================================
# YOUTUBE AI STUDIO PRO - MASTER EDITION
# PART 1 OF 3
# Base Setup + Database + 8 Agents + Privacy Secretary
# ============================================================

import os
import re
import io
import json
import uuid
import zipfile
import asyncio
import sqlite3
import subprocess
from pathlib import Path
from datetime import datetime
from flask import (
    Flask, request, jsonify, send_file,
    render_template_string, url_for
)
from werkzeug.utils import secure_filename
import edge_tts

# ---------------- APP CONFIGURATION ----------------

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY", "change-this-secret-before-production"
)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

BASE = Path("workspace")
AUDIO_DIR = BASE / "audio"
VIDEO_DIR = BASE / "video"
OUTPUT_DIR = BASE / "output"
IMAGE_DIR = BASE / "images"
DATA_DIR = BASE / "data"

for folder in [
    AUDIO_DIR, VIDEO_DIR, OUTPUT_DIR, IMAGE_DIR, DATA_DIR
]:
    folder.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "studio.db"

VOICE = {
    "Hindi Male": "hi-IN-MadhurNeural",
    "Hindi Female": "hi-IN-SwaraNeural",
    "English Male": "en-US-GuyNeural",
    "English Female": "en-US-JennyNeural"
}

DURATIONS = {
    "1": 6,
    "3": 18,
    "5": 30,
    "10": 60
}

ALLOWED_VIDEO = {".mp4", ".mov", ".mkv", ".webm"}
PROJECTS = {}

# ---------------- DATABASE ----------------

def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT,
                topic TEXT,
                channel TEXT,
                language TEXT,
                duration TEXT,
                created TEXT
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                title TEXT,
                content TEXT,
                created TEXT
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS agent_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                agent TEXT,
                task TEXT,
                status TEXT,
                result TEXT,
                created TEXT
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS privacy_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                content TEXT,
                created TEXT
            )
        """)


init_db()

# ---------------- BASIC HELPERS ----------------

def safe_id(value):
    return re.sub(
        r"[^a-zA-Z0-9_-]", "", str(value or "")
    )


def clean_text(value, limit=5000):
    return str(value or "").strip()[:limit]


def project_file(project_id, filename, folder=None):
    folder = folder or BASE
    folder.mkdir(parents=True, exist_ok=True)

    return folder / (
        safe_id(project_id) + "_" + secure_filename(filename)
    )


def json_error(message, status=400):
    return jsonify({"error": str(message)}), status


def save_project(project_id, project):
    PROJECTS[project_id] = project

    with db() as con:
        con.execute("""
            INSERT OR REPLACE INTO projects
            (id,title,topic,channel,language,duration,created)
            VALUES (?,?,?,?,?,?,?)
        """, (
            project_id,
            project.get("title", ""),
            project.get("topic", ""),
            project.get("channel", ""),
            project.get("language", "Hindi"),
            project.get("duration", "1"),
            project.get("created", datetime.now().isoformat())
        ))


def make_scenes(topic, count, language):
    scenes = []

    for i in range(1, count + 1):
        if language == "Hindi":
            voice_text = (
                f"{topic}। यह कहानी का दृश्य नंबर {i} है। "
                "इस दृश्य में हम इस विषय को विस्तार से समझेंगे। "
                "आइए अगले महत्वपूर्ण हिस्से की ओर बढ़ते हैं।"
            )
        else:
            voice_text = (
                f"{topic}. This is scene number {i}. "
                "In this scene, we explore an important part "
                "of the topic and continue the story."
            )

        scenes.append({
            "number": i,
            "title": f"Scene {i}",
            "description": (
                f"{topic}. Cinematic scene {i}, realistic visuals, "
                "natural lighting, smooth camera movement, 16:9."
            ),
            "voice": voice_text,
            "image_prompt": (
                f"Cinematic image about {topic}, scene {i}, "
                "realistic details, professional lighting, 16:9."
            ),
            "video_prompt": (
                f"Cinematic video about {topic}, scene {i}, "
                "realistic motion and smooth camera movement."
            )
        })

    return scenes


def get_project(project_id):
    project_id = safe_id(project_id)

    if project_id in PROJECTS:
        return PROJECTS[project_id]

    with db() as con:
        row = con.execute(
            "SELECT * FROM projects WHERE id=?",
            (project_id,)
        ).fetchone()

    if not row:
        return None

    project = dict(row)
    project["scenes"] = make_scenes(
        project["topic"],
        DURATIONS.get(project["duration"], 6),
        project["language"]
    )
    project["videos"] = []
    project["voice"] = "Hindi Male"

    PROJECTS[project_id] = project
    return project


# ---------------- 8 CREATOR AGENTS ----------------

AGENTS = {
    "Master Agent": {
        "role": "मुख्य एजेंट और सभी एजेंटों का सुपरवाइजर",
        "tasks": [
            "सभी एजेंटों की स्थिति बताना",
            "प्रोजेक्ट की प्रगति बताना",
            "अगला काम सुझाना"
        ]
    },
    "YouTube Agent": {
        "role": "YouTube वीडियो और चैनल सहायक",
        "tasks": [
            "YouTube title और description",
            "Tags और hashtags",
            "Upload preparation और review"
        ]
    },
    "Instagram Agent": {
        "role": "Instagram Reels और पोस्ट सहायक",
        "tasks": [
            "Reels ideas",
            "Captions और hashtags",
            "Instagram upload preparation"
        ]
    },
    "Script & Story Agent": {
        "role": "स्क्रिप्ट और कहानी बनाने वाला एजेंट",
        "tasks": [
            "Video script",
            "Scene narration",
            "Story structure"
        ]
    },
    "Thumbnail & Visual Agent": {
        "role": "Thumbnail और visual prompt सहायक",
        "tasks": [
            "Thumbnail prompts",
            "Scene image prompts",
            "Visual planning"
        ]
    },
    "Audio Agent": {
        "role": "Voice और audio सहायक",
        "tasks": [
            "Hindi और English voice",
            "Scene audio generation",
            "Audio ZIP preparation"
        ]
    },
    "Video Editing Agent": {
        "role": "Video clips और editing सहायक",
        "tasks": [
            "Clip management",
            "FFmpeg video merge",
            "Export status"
        ]
    },
    "Planning & Research Agent": {
        "role": "Content planning सहायक",
        "tasks": [
            "7-day content calendar",
            "30-day idea planning",
            "USA audience topic planning"
        ]
    }
}


# ---------------- AGENT TASK STATUS ----------------

def record_agent_task(project_id, agent, task, status, result=""):
    with db() as con:
        con.execute("""
            INSERT INTO agent_tasks
            (project_id,agent,task,status,result,created)
            VALUES (?,?,?,?,?,?)
        """, (
            safe_id(project_id),
            clean_text(agent, 100),
            clean_text(task, 500),
            clean_text(status, 50),
            clean_text(result, 5000),
            datetime.now().isoformat()
        ))


def get_agent_status(project_id=""):
    with db() as con:
        if project_id:
            rows = con.execute("""
                SELECT agent,task,status,result,created
                FROM agent_tasks
                WHERE project_id=?
                ORDER BY id DESC LIMIT 100
            """, (safe_id(project_id),)).fetchall()
        else:
            rows = con.execute("""
                SELECT agent,task,status,result,created
                FROM agent_tasks
                ORDER BY id DESC LIMIT 100
            """).fetchall()

    return [dict(row) for row in rows]


def agent_reply(agent_name, question, project_id=""):
    question = clean_text(question, 2000)
    if not question:
        return "कृपया अपना सवाल लिखें।"

    if agent_name == "Master Agent":
        statuses = get_agent_status(project_id)
        if not statuses:
            return (
                "Master Agent तैयार है। अभी कोई एजेंट टास्क दर्ज नहीं है। "
                "पहले प्रोजेक्ट बनाइए या कोई काम शुरू कीजिए।"
            )

        lines = ["एजेंट रिपोर्ट:"]
        for item in statuses[:15]:
            lines.append(
                f"{item['agent']}: {item['task']} — {item['status']}"
            )
        return "\n".join(lines)

    if agent_name not in AGENTS:
        return "यह एजेंट उपलब्ध नहीं है।"

    info = AGENTS[agent_name]
    task_list = "\n".join(
        "- " + item for item in info["tasks"]
    )

    return (
        f"{agent_name}\n"
        f"काम: {info['role']}\n\n"
        f"मैं इन कामों में सहायता कर सकता हूँ:\n{task_list}\n\n"
        f"आपका सवाल: {question}\n\n"
        "ध्यान दें: यह बेसिक एजेंट सिस्टम है। बाहरी AI API "
        "कनेक्ट किए बिना यह अपने-आप इंटरनेट रिसर्च या वास्तविक "
        "सोशल मीडिया अपलोड नहीं करता।"
    )


# ---------------- PHONE PRIVACY SECRETARY ----------------

def privacy_secretary(question):
    question = clean_text(question, 2000).lower()

    if not question:
        return "फोन की प्राइवेसी से जुड़ा सवाल लिखें।"

    tips = []

    if any(word in question for word in [
        "permission", "परमिशन", "अनुमति", "ऐप"
    ]):
        tips.append(
            "फोन की Settings में Apps और App permissions खोलकर "
            "हर ऐप की Camera, Microphone, Location और Contacts "
            "अनुमति जाँचें। जरूरत न हो तो अनुमति बंद रखें।"
        )

    if any(word in question for word in [
        "password", "पासवर्ड", "account", "अकाउंट"
    ]):
        tips.append(
            "हर अकाउंट के लिए अलग मजबूत पासवर्ड रखें और "
            "जहाँ उपलब्ध हो Two-Step Verification चालू करें।"
        )

    if any(word in question for word in [
        "privacy", "प्राइवेसी", "private", "निजी", "data", "डेटा"
    ]):
        tips.append(
            "लॉक स्क्रीन पर निजी नोटिफिकेशन छिपाएँ, अनजान लिंक "
            "न खोलें और OTP या पासवर्ड किसी से साझा न करें।"
        )

    if any(word in question for word in [
        "lost", "खो", "गुम", "चोरी"
    ]):
        tips.append(
            "फोन खोने पर अपने Google Account के Find Hub/Find My "
            "Device विकल्प और मोबाइल सेवा प्रदाता से सहायता लें।"
        )

    if not tips:
        tips.append(
            "फोन का स्क्रीन लॉक चालू रखें, सिस्टम अपडेट लगाएँ, "
            "ऐप केवल भरोसेमंद स्रोत से इंस्टॉल करें और ऐप परमिशन "
            "समय-समय पर जाँचें।"
        )

    tips.append(
        "Privacy Secretary केवल सलाह देता है। यह आपके फोन के "
        "मैसेज, फोटो, पासवर्ड या निजी फाइलें नहीं पढ़ता और "
        "फोन की सेटिंग अपने-आप नहीं बदलता।"
    )

    return "\n\n".join(tips)


# ---------------- AUDIO ENGINE ----------------

async def save_speech(text, voice, path):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(path))


def generate_audio_file(text, voice_name, path):
    voice = VOICE.get(voice_name, VOICE["Hindi Male"])
    asyncio.run(save_speech(text, voice, path))


# ================= END OF PART 1 =================
# PART 2 WILL CONTINUE BELOW THIS LINE.
# ================= START OF PART 2 =================

import inspect
import shutil
from flask import (
    Flask, request, jsonify, send_file,
    render_template_string
)

# ---------- COMMON HELPERS ----------

def get_json():
    return request.get_json(silent=True) or {}


def get_topic(data):
    return clean_text(
        data.get("topic")
        or data.get("video_topic")
        or data.get("title")
        or "My YouTube Video"
    )


def make_project_scenes(topic, duration, language):
    scene_count = DURATIONS.get(
        str(duration), DURATIONS["1"]
    )
    return make_scenes(topic, scene_count, language)


def get_scene_text(scene):
    if isinstance(scene, dict):
        return str(
            scene.get("text")
            or scene.get("script")
            or scene.get("narration")
            or scene.get("title")
            or ""
        )
    return str(scene)


def project_or_error(project_id):
    project = get_project(project_id)
    if not project:
        return None, (jsonify({
            "success": False,
            "error": "Project not found."
        }), 404)
    return project, None


def safe_filename(name):
    name = os.path.basename(str(name or "file"))
    return secure_filename(name) or "file"


def make_seo_text(topic, channel):
    return {
        "title": f"{topic} | {channel}",
        "description": (
            f"Watch this video about {topic}. "
            "Subscribe for more informative videos."
        ),
        "tags": [
            topic, "AI", "Technology", "YouTube",
            "Future Technology", "India", "USA"
        ],
        "hashtags": ["#YouTube", "#Technology", "#AI"]
    }


def make_calendar_data(topic):
    days = []
    for day in range(1, 8):
        days.append({
            "day": day,
            "topic": f"{topic} - Part {day}",
            "format": "Shorts" if day % 2 == 0 else "Long Video",
            "status": "Planned"
        })
    return days


def make_short_ideas(topic):
    return [
        {
            "title": f"{topic}: Quick Fact {number}",
            "duration": "30-45 seconds",
            "format": "9:16"
        }
        for number in range(1, 6)
    ]


def make_music_plan(topic):
    return {
        "topic": topic,
        "suggestion": "Use copyright-safe background music.",
        "volume": "Keep background music lower than narration.",
        "note": "This is a music plan, not a generated music file."
    }


# ---------- MAIN DASHBOARD ----------

@app.route("/", methods=["GET"])
def home():
    return render_template_string(HTML)


@app.route("/health", methods=["GET"])
@app.route("/api/status", methods=["GET"])
def health():
    return jsonify({
        "success": True,
        "app": "YouTube AI Studio PRO",
        "status": "online",
        "text_provider": "built-in templates",
        "voice_provider": "Edge TTS",
        "image_provider": "prompt generator only",
        "music_provider": "planner only",
        "video_provider": "FFmpeg if installed",
        "agents": list(AGENTS.keys()),
        "note": "External AI and social upload services are not connected."
    })


# ---------- PROJECT GENERATOR ----------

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

    language = clean_text(data.get("language") or "English")
    voice = clean_text(data.get("voice") or "Hindi Male")

    scenes = make_project_scenes(topic, duration, language)

    save_project(project_id, project)
        "id": project_id,
        "channel": channel,
        "topic": topic,
        "duration": duration,
        "language": language,
        "voice": voice,
        "scenes": scenes,
        "created_at": datetime.now().isoformat(),
        "status": "Created",
        "review_status": "Not reviewed",
        "upload_status": "Not uploaded"
    }

    save_project(project)

    return jsonify({
        "success": True,
        "message": "Project created successfully.",
        "project": project
    })


# ---------- CREATOR TOOLS ----------

@app.route("/tools/shorts", methods=["POST"])
def tools_shorts():
    data = get_json()
    topic = get_topic(data)
    return jsonify({
        "success": True,
        "topic": topic,
        "shorts": make_short_ideas(topic)
    })


@app.route("/tools/thumbnail", methods=["POST"])
def tools_thumbnail():
    data = get_json()
    topic = get_topic(data)

    prompt = (
        f"Create a high-quality YouTube thumbnail about {topic}. "
        "Use a clear main subject, cinematic lighting, strong contrast, "
        "professional composition, 16:9 aspect ratio. "
        "Do not add watermark."
    )

    return jsonify({
        "success": True,
        "prompt": prompt,
        "note": "This creates an image prompt, not an actual image."
    })


@app.route("/tools/images", methods=["POST"])
def tools_images():
    data = get_json()
    topic = get_topic(data)

    prompts = [
        f"Cinematic 16:9 visual about {topic}, scene {number}, no watermark."
        for number in range(1, 11)
    ]

    return jsonify({
        "success": True,
        "topic": topic,
        "prompts": prompts
    })


@app.route("/tools/seo", methods=["POST"])
def tools_seo():
    data = get_json()
    topic = get_topic(data)
    channel = clean_text(data.get("channel") or "My YouTube Channel")

    return jsonify({
        "success": True,
        "seo": make_seo_text(topic, channel)
    })


@app.route("/tools/calendar", methods=["POST"])
def tools_calendar():
    data = get_json()
    topic = get_topic(data)

    return jsonify({
        "success": True,
        "calendar": make_calendar_data(topic)
    })


@app.route("/tools/village", methods=["POST"])
def tools_village():
    data = get_json()
    topic = get_topic(data)

    try:
        story = village_story(topic)
    except TypeError:
        story = village_story()

    return jsonify({
        "success": True,
        "topic": topic,
        "story": story
    })


@app.route("/tools/assistant", methods=["POST"])
def tools_assistant():
    data = get_json()
    question = clean_text(data.get("question") or data.get("message"))

    if not question:
        return jsonify({
            "success": False,
            "error": "Please enter a question."
        }), 400

    answer = agent_reply("master", question)

    return jsonify({
        "success": True,
        "answer": answer
    })


@app.route("/tools/music", methods=["POST"])
def tools_music():
    data = get_json()
    return jsonify({
        "success": True,
        "music_plan": make_music_plan(get_topic(data))
    })


@app.route("/tools/effects", methods=["POST"])
def tools_effects():
    data = get_json()
    return jsonify({
        "success": True,
        "effects_plan": [
            "Opening: gentle fade-in",
            "Scene changes: simple crossfade",
            "Important moments: subtle zoom",
            "Ending: gentle fade-out"
        ],
        "note": "This is an editing plan. Effects are not applied automatically here."
    })


# ---------- AGENT TEAM API ----------

@app.route("/agents", methods=["GET"])
def agents_list():
    return jsonify({
        "success": True,
        "agents": AGENTS
    })


@app.route("/agents/status", methods=["GET"])
def agents_status():
    try:
        status = get_agent_status()
    except Exception as error:
        status = {"error": str(error)}

    return jsonify({
        "success": True,
        "agents": AGENTS,
        "status": status
    })


@app.route("/agents/chat", methods=["POST"])
def agents_chat():
    data = get_json()
    message = clean_text(data.get("message"))
    agent_name = clean_text(data.get("agent") or "master").lower()

    if not message:
        return jsonify({
            "success": False,
            "error": "Please enter a message."
        }), 400

    if agent_name not in AGENTS:
        agent_name = "master"

    answer = agent_reply(agent_name, message)

    return jsonify({
        "success": True,
        "agent": agent_name,
        "answer": answer
    })


# ---------- PHONE PRIVACY SECRETARY ----------

@app.route("/privacy/secretary", methods=["POST"])
def privacy_secretary_api():
    data = get_json()
    question = clean_text(data.get("question") or data.get("message"))

    if not question:
        return jsonify({
            "success": False,
            "error": "Please enter your privacy question."
        }), 400

    answer = privacy_secretary(question)

    return jsonify({
        "success": True,
        "answer": answer,
        "notice": (
            "This assistant gives guidance only. "
            "It cannot read your phone data or change phone settings."
        )
    })


# ---------- SCENE AUDIO ----------

@app.route("/audio/<project_id>/<int:number>", methods=["POST"])
def create_audio(project_id, number):
    project, error_response = project_or_error(project_id)
    if error_response:
        return error_response

    scenes = project.get("scenes") or []

    if number < 1 or number > len(scenes):
        return jsonify({
            "success": False,
            "error": "Scene number is not valid."
        }), 400

    scene_text = get_scene_text(scenes[number - 1])
    if not scene_text.strip():
        return jsonify({
            "success": False,
            "error": "This scene has no narration text."
        }), 400

    voice_name = project.get("voice", "Hindi Male")
    audio_path = project_file(
        project_id,
        f"scene_{number:02d}.mp3"
    )

    try:
        Path(audio_path).parent.mkdir(parents=True, exist_ok=True)
        generate_audio_file(
            scene_text,
            voice_name,
            str(audio_path)
        )

        if not Path(audio_path).exists():
            raise RuntimeError("Audio file was not created.")

        return jsonify({
            "success": True,
            "message": f"Scene {number} audio created.",
            "audio_url": f"/audio-file/{project_id}/scene_{number:02d}.mp3"
        })

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 500


@app.route("/audio-file/<project_id>/<filename>", methods=["GET"])
def audio_file(project_id, filename):
    filename = safe_filename(filename)
    path = project_file(project_id, filename)

    if not Path(path).is_file():
        return jsonify({
            "success": False,
            "error": "Audio file not found."
        }), 404

    return send_file(path, as_attachment=True)


# ---------- ALL AUDIO ZIP EXPORT ----------

@app.route("/zip/<project_id>", methods=["GET"])
def project_zip(project_id):
    project, error_response = project_or_error(project_id)
    if error_response:
        return error_response

    zip_path = project_file(project_id, "project_audio.zip")
    Path(zip_path).parent.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for number in range(1, len(project.get("scenes", [])) + 1):
                audio_path = project_file(
                    project_id,
                    f"scene_{number:02d}.mp3"
                )
                if Path(audio_path).is_file():
                    archive.write(
                        audio_path,
                        arcname=f"scene_{number:02d}.mp3"
                    )

            project_json = json.dumps(
                project,
                ensure_ascii=False,
                indent=2
            )
            archive.writestr("project.json", project_json)

        return send_file(
            zip_path,
            as_attachment=True,
            download_name=f"{safe_filename(project.get('topic'))}_audio.zip"
        )

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 500


# ---------- VIDEO CLIP MANAGER ----------

@app.route("/upload-videos", methods=["POST"])
def upload_videos():
    project_id = clean_text(request.form.get("project_id"))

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
            "error": "Please select video clips."
        }), 400

    saved_files = []

    try:
        for index, uploaded in enumerate(files, start=1):
            if not uploaded or not uploaded.filename:
                continue

            filename = safe_filename(uploaded.filename)
            if not filename.lower().endswith(
                (".mp4", ".mov", ".mkv", ".webm")
            ):
                continue

            target_name = f"clip_{index:02d}_{filename}"
            target_path = project_file(project_id, target_name)

            Path(target_path).parent.mkdir(parents=True, exist_ok=True)
            uploaded.save(target_path)
            saved_files.append(target_name)

        project["video_clips"] = saved_files
save_project(project_id, project)

        return jsonify({
            "success": True,
            "saved_files": saved_files,
            "message": "Video clips saved to this project."
        })

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 500


# ---------- FINAL VIDEO MERGE ----------

@app.route("/merge/<project_id>", methods=["POST"])
def merge_videos(project_id):
    project, error_response = project_or_error(project_id)
    if error_response:
        return error_response

    ffmpeg = os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg")
    if not ffmpeg:
        return jsonify({
            "success": False,
            "error": "FFmpeg is not installed or configured on this server."
        }), 503

    clip_names = project.get("video_clips") or []
    clip_paths = []

    for name in clip_names:
        path = project_file(project_id, safe_filename(name))
        if Path(path).is_file():
            clip_paths.append(str(path))

    if not clip_paths:
        return jsonify({
            "success": False,
            "error": "No uploaded video clips were found."
        }), 400

    list_path = project_file(project_id, "clips_to_merge.txt")
    output_path = project_file(project_id, "final_video.mp4")

    try:
        Path(list_path).parent.mkdir(parents=True, exist_ok=True)

        with open(list_path, "w", encoding="utf-8") as file:
            for path in clip_paths:
                safe_path = path.replace("'", "'\\''")
                file.write(f"file '{safe_path}'\n")

        result = subprocess.run(
            [
                ffmpeg, "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(list_path),
                "-c", "copy",
                str(output_path)
            ],
            capture_output=True,
            text=True,
            timeout=600
        )

        if result.returncode != 0 or not Path(output_path).is_file():
            return jsonify({
                "success": False,
                "error": "FFmpeg could not merge these clips.",
                "details": result.stderr[-1500:]
            }), 500

        project["final_video"] = "final_video.mp4"
        project["status"] = "Video ready"
        save_project(project)

        return jsonify({
            "success": True,
            "message": "Video merge completed.",
            "download_url": f"/video-file/{project_id}/final_video.mp4"
        })

    except subprocess.TimeoutExpired:
        return jsonify({
            "success": False,
            "error": "Video merge timed out."
        }), 504

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 500


@app.route("/video-file/<project_id>/<filename>", methods=["GET"])
def video_file(project_id, filename):
    filename = safe_filename(filename)
    path = project_file(project_id, filename)

    if not Path(path).is_file():
        return jsonify({
            "success": False,
            "error": "Video file not found."
        }), 404

    return send_file(path, as_attachment=True)


# ---------- REVIEW AND UPLOAD PREPARATION ----------

@app.route("/review/<project_id>", methods=["POST"])
def review_project(project_id):
    project, error_response = project_or_error(project_id)
    if error_response:
        return error_response

    data = get_json()
    decision = clean_text(data.get("decision") or "Ready for review")

    project["review_status"] = decision
    project["status"] = "Review updated"
    save_project(project)

    return jsonify({
        "success": True,
        "review_status": decision,
        "message": "Review status saved. No video was uploaded."
    })


# ---------- PROJECT MANAGEMENT ----------

@app.route("/project/<project_id>", methods=["GET"])
def project_detail(project_id):
    project, error_response = project_or_error(project_id)
    if error_response:
        return error_response

    return jsonify({
        "success": True,
        "project": project
    })


@app.route("/projects", methods=["GET"])
def projects_list():
    try:
        connection = db()
        rows = connection.execute(
            "SELECT * FROM projects ORDER BY rowid DESC"
        ).fetchall()
        connection.close()

        items = []
        for row in rows:
            try:
                item = dict(row)
                if "data" in item and item["data"]:
                    saved = json.loads(item["data"])
                    if isinstance(saved, dict):
                        items.append(saved)
                    else:
                        items.append(item)
                else:
                    items.append(item)
            except Exception:
                items.append(dict(row))

        return jsonify({
            "success": True,
            "projects": items
        })

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error),
            "projects": []
        }), 500


# ---------- ERROR HANDLERS ----------

@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "success": False,
        "error": "Uploaded file is too large."
    }), 413


@app.errorhandler(404)
def not_found(error):
    return jsonify({
        "success": False,
        "error": "Requested page or file was not found."
    }), 404


@app.errorhandler(500)
def server_error(error):
    return jsonify({
        "success": False,
        "error": "Server error. Please check Render logs."
    }), 500


# ================= END OF PART 2 =================
# PART 3 WILL CONTINUE BELOW THIS LINE.# ================= START OF PART 3 =================

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>YouTube AI Studio PRO</title>

<style>
*{box-sizing:border-box}
body{
 margin:0;background:#101827;color:#f4f6fb;
 font-family:Arial,sans-serif
}
header{
 padding:22px 15px;
 background:linear-gradient(120deg,#172554,#4c1d95);
 text-align:center
}
header h1{margin:0;font-size:25px}
header p{color:#dbeafe}
main{max-width:1050px;margin:auto;padding:14px}
.card{
 background:#1c293b;border:1px solid #34445c;
 border-radius:13px;padding:16px;margin:12px 0
}
h2{font-size:19px;color:#93c5fd;margin-top:0}
h3{font-size:16px;color:#c4b5fd}
input,select,textarea{
 width:100%;padding:12px;margin:7px 0;
 background:#0f172a;color:white;
 border:1px solid #475569;border-radius:8px
}
textarea{min-height:85px}
button{
 padding:11px 14px;margin:5px 3px;
 border:0;border-radius:8px;
 background:#2563eb;color:white;font-weight:bold
}
button:active{opacity:.7}
.green{background:#15803d}
.purple{background:#7e22ce}
.orange{background:#c2410c}
.small{font-size:12px;color:#aab7ca}
.result{
 white-space:pre-wrap;background:#0b1220;
 padding:12px;border-radius:8px;margin-top:10px;
 overflow-wrap:anywhere
}
.feature{background:#243449;padding:13px;border-radius:10px;margin:8px 0}
a{color:#93c5fd;display:inline-block;margin:8px 0}
hr{border-color:#34445c}
</style>
</head>

<body>

<header>
<h1>🎬 YouTube AI Studio PRO</h1>
<p>Script • Scenes • Voice • Clips • Editing • Export • Agent Team</p>
<p class="small">Free-first Creator Automation Dashboard</p>
</header>

<main>

<!-- 1 -->
<section class="card">
<h2>🚀 1. Script & Project Generator</h2>
<input id="channel" placeholder="Channel Name">
<textarea id="topic" placeholder="Enter your video topic"></textarea>

<select id="duration">
<option value="1">1 Minute</option>
<option value="3">3 Minutes</option>
<option value="5">5 Minutes</option>
<option value="10">10 Minutes</option>
</select>

<select id="language">
<option>English</option>
<option>Hindi</option>
</select>

<select id="voice">
<option>Hindi Male</option>
<option>Hindi Female</option>
<option>English Male</option>
<option>English Female</option>
</select>

<button onclick="generate()">Generate Project</button>
<div id="projectResult" class="result">Your project will appear here.</div>
</section>

<!-- 2 -->
<section class="card">
<h2>🎙️ 2. Scene Planner & Voice Studio</h2>
<p class="small">Generate audio for each scene.</p>
<button onclick="renderScenes()">Load Scenes</button>
<div id="scenes"></div>
</section>

<!-- 3 -->
<section class="card">
<h2>📦 3. All Audio ZIP Export</h2>
<button class="green" onclick="downloadZip()">Download All Audio ZIP</button>
</section>

<!-- 4 -->
<section class="card">
<h2>📱 4. YouTube Shorts Generator</h2>
<button onclick="makeShorts()">Generate Shorts Ideas</button>
<div id="shortsResult" class="result"></div>
</section>

<!-- 5 -->
<section class="card">
<h2>🖼️ 5. Thumbnail Designer</h2>
<button onclick="makeThumbnail()">Create Thumbnail Prompt</button>
<div id="thumbnailResult" class="result"></div>
</section>

<!-- 6 -->
<section class="card">
<h2>🎨 6. Image Prompt Generator</h2>
<button onclick="makeImages()">Generate Image Prompts</button>
<div id="imagesResult" class="result"></div>
</section>

<!-- 7 -->
<section class="card">
<h2>🔎 7. Advanced YouTube SEO</h2>
<button onclick="makeSEO()">Generate SEO</button>
<div id="seoResult" class="result"></div>
</section>

<!-- 8 -->
<section class="card">
<h2>🎵 8. Background Music Planner</h2>
<button onclick="musicPlan()">Create Music Plan</button>
<div id="musicResult" class="result"></div>
</section>

<!-- 9 -->
<section class="card">
<h2>📅 9. 7-Day Content Calendar</h2>
<button onclick="makeCalendar()">Generate Calendar</button>
<div id="calendarResult" class="result"></div>
</section>

<!-- 10 -->
<section class="card">
<h2>🌾 10. Village Story Mode</h2>
<button onclick="villageMode()">Generate Village Story</button>
<div id="villageResult" class="result"></div>
</section>

<!-- 11 -->
<section class="card">
<h2>🤖 11. Creator Assistant</h2>
<textarea id="assistantQuestion" placeholder="Ask your creator assistant"></textarea>
<button onclick="assistant()">Ask Assistant</button>
<div id="assistantResult" class="result"></div>
</section>

<!-- 12 -->
<section class="card">
<h2>🎞️ 12. Video Clip Manager</h2>
<input id="videoFiles" type="file" accept="video/*" multiple>
<button onclick="uploadVideos()">Upload Clips to Project</button>
<div id="uploadResult" class="result"></div>
</section>

<!-- 13 -->
<section class="card">
<h2>✂️ 13. Video Editor</h2>
<p class="small">Join compatible video clips using FFmpeg.</p>
<button onclick="mergeVideos()">Merge Clips</button>
<div id="mergeResult" class="result"></div>
</section>

<!-- 14 -->
<section class="card">
<h2>✨ 14. Effects & Transitions Planner</h2>
<button onclick="effectPlan()">Create Effects Plan</button>
<div id="effectsResult" class="result"></div>
</section>

<!-- 15 -->
<section class="card">
<h2>🎬 15. Final MP4 & ZIP Export</h2>
<button class="green" onclick="mergeVideos()">Prepare Final MP4</button>
<button onclick="downloadZip()">Download Project Audio ZIP</button>
<div id="exportResult" class="result"></div>
</section>

<!-- 16 -->
<section class="card">
<h2>📤 16. YouTube Private Review & Upload Preparation</h2>
<p class="small">Review status is saved. This does not publish or upload your video.</p>
<select id="reviewDecision">
<option>Ready for review</option>
<option>Needs changes</option>
<option>Approved by me for manual upload</option>
</select>
<button onclick="saveReview()">Save Review Status</button>
<div id="reviewResult" class="result"></div>
</section>

<!-- 17 -->
<section class="card">
<h2>🧰 17. Extra Creator Tools</h2>
<button onclick="loadProjects()">My Projects</button>
<button onclick="healthCheck()">Server Status</button>
<div id="extraResult" class="result"></div>
</section>

<hr>

<!-- AGENTS -->
<section class="card">
<h2>🧠 8-Agent AI Team</h2>
<p class="small">
These are built-in template-based assistants.
External AI services are not connected yet.
</p>

<select id="agentSelect">
<option value="master">Master Agent</option>
<option value="youtube">YouTube Agent</option>
<option value="instagram">Instagram Agent</option>
<option value="script">Script & Story Agent</option>
<option value="thumbnail">Thumbnail & Visual Agent</option>
<option value="audio">Audio Agent</option>
<option value="video">Video Editing Agent</option>
<option value="planning">Planning & Research Agent</option>
</select>

<textarea id="agentMessage" placeholder="What should this agent help you with?"></textarea>
<button class="purple" onclick="askAgent()">Ask Agent</button>
<button onclick="agentStatus()">Team Status</button>
<div id="agentResult" class="result"></div>
</section>

<!-- PRIVACY -->
<section class="card">
<h2>🔐 Phone Privacy Secretary</h2>
<p class="small">
Get guidance about phone permissions, app privacy and account safety.
It cannot read your private phone data or change phone settings.
Never enter passwords or OTPs here.
</p>

<textarea id="privacyQuestion" placeholder="Ask a phone privacy question"></textarea>
<button class="orange" onclick="askPrivacy()">Ask Privacy Secretary</button>
<div id="privacyResult" class="result"></div>
</section>

<section class="card">
<h2>📊 Current Project</h2>
<div id="currentProject" class="result">No project selected.</div>
</section>

</main>

<script>

let currentProjectId = null;

function topic(){
 return document.getElementById("topic").value.trim();
}

function show(id,data){
 const el=document.getElementById(id);
 if(el){
  el.textContent=typeof data==="string"
   ?data:JSON.stringify(data,null,2);
 }
}

async function post(url,data){
 const response=await fetch(url,{
  method:"POST",
  headers:{"Content-Type":"application/json"},
  body:JSON.stringify(data||{})
 });

 const result=await response.json();

 if(!response.ok || result.success===false){
  throw new Error(result.error||"Request failed");
 }

 return result;
}

async function get(url){
 const response=await fetch(url);
 const result=await response.json();

 if(!response.ok || result.success===false){
  throw new Error(result.error||"Request failed");
 }

 return result;
}

function requireProject(){
 if(!currentProjectId){
  alert("पहले project generate करें.");
  return false;
 }
 return true;
}

// 1. PROJECT GENERATOR
async function generate(){
 try{
  const data=await post("/generate",{
   channel:document.getElementById("channel").value,
   topic:topic(),
   duration:document.getElementById("duration").value,
   language:document.getElementById("language").value,
   voice:document.getElementById("voice").value
  });

  currentProjectId=data.project.id;

  show("projectResult",data.project);

  show(
   "currentProject",
   "Project ID: "+currentProjectId+
   "\nTopic: "+data.project.topic
  );

  renderScenes();

 }catch(e){
  show("projectResult","Error: "+e.message);
 }
}

// 2. SCENE PLANNER
async function renderScenes(){
 const container=document.getElementById("scenes");
 container.innerHTML="";

 if(!requireProject())return;

 try{
  const data=await get("/project/"+currentProjectId);
  const scenes=data.project.scenes||[];

  scenes.forEach((scene,index)=>{
   const box=document.createElement("div");
   box.className="feature";

   const text=document.createElement("p");
   text.textContent="Scene "+(index+1)+": "+
    (typeof scene==="object"
     ?(scene.text||scene.script||scene.title||JSON.stringify(scene))
     :scene);

   const button=document.createElement("button");
   button.textContent="Generate Scene Audio";
   button.onclick=()=>generateAudio(index+1);

   box.appendChild(text);
   box.appendChild(button);
   container.appendChild(box);
  });

 }catch(e){
  container.textContent=e.message;
 }
}

async function generateAudio(number){
 try{
  const data=await post(
   "/audio/"+currentProjectId+"/"+number,
   {}
  );

  const link=document.createElement("a");
  link.href=data.audio_url;
  link.textContent="Download Scene "+number+" Audio";

  document.getElementById("scenes").appendChild(link);

 }catch(e){
  alert("Audio Error: "+e.message);
 }
}

// 3. ZIP EXPORT
function downloadZip(){
 if(!requireProject())return;
 window.location.href="/zip/"+currentProjectId;
}

// 4. SHORTS
async function makeShorts(){
 try{
  const d=await post("/tools/shorts",{topic:topic()});
  show("shortsResult",d.shorts);
 }catch(e){
  show("shortsResult",e.message);
 }
}

// 5. THUMBNAIL
async function makeThumbnail(){
 try{
  const d=await post("/tools/thumbnail",{topic:topic()});
  show("thumbnailResult",d.prompt);
 }catch(e){
  show("thumbnailResult",e.message);
 }
}

// 6. IMAGE PROMPTS
async function makeImages(){
 try{
  const d=await post("/tools/images",{topic:topic()});
  show("imagesResult",d.prompts);
 }catch(e){
  show("imagesResult",e.message);
 }
}

// 7. SEO
async function makeSEO(){
 try{
  const d=await post("/tools/seo",{
   topic:topic(),
   channel:document.getElementById("channel").value
  });
  show("seoResult",d.seo);
 }catch(e){
  show("seoResult",e.message);
 }
}

// 8. MUSIC PLANNER
async function musicPlan(){
 try{
  const d=await post("/tools/music",{topic:topic()});
  show("musicResult",d.music_plan);
 }catch(e){
  show("musicResult",e.message);
 }
}

// 9. CALENDAR
async function makeCalendar(){
 try{
  const d=await post("/tools/calendar",{topic:topic()});
  show("calendarResult",d.calendar);
 }catch(e){
  show("calendarResult",e.message);
 }
}

// 10. VILLAGE STORY
async function villageMode(){
 try{
  const d=await post("/tools/village",{topic:topic()});
  show("villageResult",d.story);
 }catch(e){
  show("villageResult",e.message);
 }
}

// 11. CREATOR ASSISTANT
async function assistant(){
 try{
  const d=await post("/tools/assistant",{
   question:document.getElementById("assistantQuestion").value
  });
  show("assistantResult",d.answer);
 }catch(e){
  show("assistantResult",e.message);
 }
}

// 12. VIDEO UPLOAD
async function uploadVideos(){
 if(!requireProject())return;

 const files=document.getElementById("videoFiles").files;

 if(!files.length){
  show("uploadResult","Select video clips first.");
  return;
 }

 const form=new FormData();
 form.append("project_id",currentProjectId);

 for(const file of files){
  form.append("videos",file);
 }

 try{
  const response=await fetch("/upload-videos",{
   method:"POST",
   body:form
  });

  const data=await response.json();

  if(!response.ok||!data.success){
   throw new Error(data.error||"Upload failed");
  }

  show("uploadResult",data);

 }catch(e){
  show("uploadResult",e.message);
 }
}

// 13 AND 15. VIDEO MERGE
async function mergeVideos(){
 if(!requireProject())return;

 try{
  const d=await post("/merge/"+currentProjectId,{});

  show("mergeResult",d);
  show("exportResult",d);

  if(d.download_url){
   const link=document.createElement("a");
   link.href=d.download_url;
   link.textContent="Download Final MP4";

   document.getElementById("exportResult").appendChild(link);
  }

 }catch(e){
  show("mergeResult",e.message);
  show("exportResult",e.message);
 }
}

// 14. EFFECTS
async function effectPlan(){
 try{
  const d=await post("/tools/effects",{topic:topic()});
  show("effectsResult",d);
 }catch(e){
  show("effectsResult",e.message);
 }
}

// 16. REVIEW
async function saveReview(){
 if(!requireProject())return;

 try{
  const d=await post("/review/"+currentProjectId,{
   decision:document.getElementById("reviewDecision").value
  });

  show("reviewResult",d);

 }catch(e){
  show("reviewResult",e.message);
 }
}

// 17. PROJECTS
async function loadProjects(){
 try{
  const d=await get("/projects");
  show("extraResult",d.projects);
 }catch(e){
  show("extraResult",e.message);
 }
}

// SERVER STATUS
async function healthCheck(){
 try{
  const d=await get("/health");
  show("extraResult",d);
 }catch(e){
  show("extraResult",e.message);
 }
}

// AGENT TEAM
async function askAgent(){
 try{
  const d=await post("/agents/chat",{
   agent:document.getElementById("agentSelect").value,
   message:document.getElementById("agentMessage").value
  });

  show("agentResult",d.answer);

 }catch(e){
  show("agentResult",e.message);
 }
}

async function agentStatus(){
 try{
  const d=await get("/agents/status");
  show("agentResult",d);
 }catch(e){
  show("agentResult",e.message);
 }
}

// PHONE PRIVACY SECRETARY
async function askPrivacy(){
 try{
  const d=await post("/privacy/secretary",{
   question:document.getElementById("privacyQuestion").value
  });

  show(
   "privacyResult",
   d.answer+"\n\n"+d.notice
  );

 }catch(e){
  show("privacyResult",e.message);
 }
}

</script>
</body>
</html>
"""

# ---------- INITIALIZE DATABASE ----------
# This runs when Gunicorn imports the app on Render.
init_db()

# ---------- START APPLICATION ----------
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )

# ================= END OF PART 3 =================
