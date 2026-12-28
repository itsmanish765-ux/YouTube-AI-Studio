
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


def project_file(folder, project_id, filename):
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
