"""YouTube AI Studio PRO: single-file Flask creator dashboard.

Purpose
-------
Provides a browser dashboard for topic-based scene plans, per-scene speech
synthesis with Edge TTS, creator text/prompts, video uploads, and FFmpeg clip
concatenation.

This is a workflow scaffold, not a fully autonomous generative-video system.
Script, scene, SEO, thumbnail-prompt, image-prompt, calendar, and assistant
outputs are deterministic templates. No image/video/music generation API or
YouTube upload integration is connected in this file.

Runtime layout
--------------
The app creates ``workspace/`` relative to the process working directory:
``audio/`` (MP3 files), ``video/`` (uploaded clips), ``output/`` (merged MP4
and FFmpeg list files), ``images/`` (reserved), and ``data/`` (SQLite DB).

Configuration
-------------
* ``SECRET_KEY``: Flask secret; set a strong value in production.
* ``PORT``: built-in server port (default ``10000``).
* ``FFMPEG_PATH``: FFmpeg executable/path (default ``ffmpeg``).

Setup
-----
Use Python 3.10+, then install ``Flask``, ``edge-tts``, and ``gunicorn``.
Install FFmpeg separately and make it available on PATH. Run locally with
``python app.py`` or use ``gunicorn app:app`` when this file is named
``app.py``. The database schema and workspace directories are initialized
automatically.

Important behavior and limitations
-----------------------------------
* Duration presets map to 6/18/30/60 scenes; they do not calculate runtime.
* Audio is generated on demand and requires network access to Edge TTS.
* FFmpeg uses stream-copy concatenation, which requires compatible clips.
* SQLite stores project metadata and review notes; media is stored on disk.
* The process-local project cache is not shared across workers. When a project
  is reloaded from SQLite, scenes are rebuilt and its uploaded-video list
  starts empty.
* Ephemeral hosting storage can lose both database and media on redeploy.
* No authentication or per-user authorization is implemented. Add access
  controls before exposing private projects or uploads publicly.
"""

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
from datetime import datetime, timedelta
from flask import (
    Flask, request, jsonify, send_file,
    render_template_string, url_for
)
from werkzeug.utils import secure_filename
import edge_tts

# ============================================================
# YOUTUBE AI STUDIO PRO
# Creator Dashboard - Single File Edition
# ============================================================

app = Flask(__name__)
# Replace this development fallback with a strong secret in production.
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")
# Maximum request size, including multipart video uploads: 500 MiB.
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

BASE = Path("workspace")
AUDIO_DIR = BASE / "audio"
VIDEO_DIR = BASE / "video"
OUTPUT_DIR = BASE / "output"
IMAGE_DIR = BASE / "images"
DATA_DIR = BASE / "data"

for folder in [AUDIO_DIR, VIDEO_DIR, OUTPUT_DIR, IMAGE_DIR, DATA_DIR]:
    folder.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "studio.db"

VOICE = {
    "Hindi Male": "hi-IN-MadhurNeural",
    "Hindi Female": "hi-IN-SwaraNeural",
    "English Male": "en-US-GuyNeural",
    "English Female": "en-US-JennyNeural"
}

# These presets select scene counts; they do not enforce video runtimes.
DURATIONS = {
    "1": 6,
    "3": 18,
    "5": 30,
    "10": 60
}

# Process-local cache only; SQLite persists project metadata separately.
PROJECTS = {}

ALLOWED_VIDEO = {".mp4", ".mov", ".mkv", ".webm"}
ALLOWED_IMAGE = {".png", ".jpg", ".jpeg", ".webp"}


# ============================================================
# DATABASE
# ============================================================

def db():
    """Open a SQLite connection that returns rows by column name. Use as a context manager to manage transaction completion and connection cleanup."""
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    """Create the project and review-note tables if absent. This runs during module import before requests are handled."""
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


init_db()


# ============================================================
# HELPERS
# ============================================================

def safe_id(value):
    """Strip characters other than ASCII letters, digits, underscores, and hyphens from an identifier used in lookups and filenames."""
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(value))


def clean_text(value, limit=5000):
    """Trim user-provided text and cap its length. This is input normalization, not HTML escaping or content moderation."""
    return str(value or "").strip()[:limit]


def get_project(project_id):
    """Load a project from the process cache or SQLite. Database-loaded projects rebuild scenes from the saved topic and start with an empty video list."""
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
    PROJECTS[project_id] = project
    return project


def save_project(project_id, project):
    """Update the process cache and upsert project metadata into SQLite. Scene definitions and media bytes are not stored in the database."""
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
    """Build deterministic placeholder scene records. ``count`` is a scene count, not a calculated duration; prompts and narration are templates."""
    scenes = []

    for i in range(count):
        number = i + 1

        if language == "Hindi":
            voice_text = (
                f"{topic}। यह हमारी कहानी का दृश्य नंबर "
                f"{number} है। इस दृश्य में कहानी को आगे बढ़ाया जाता है।"
            )
        else:
            voice_text = (
                f"{topic}. This is scene number {number}. "
                "The story continues with this important moment."
            )

        scenes.append({
            "number": number,
            "title": f"Scene {number}",
            "description": (
                f"{topic}. Cinematic scene {number}, realistic details, "
                "natural lighting, smooth camera movement, "
                "high quality visuals, 16:9 composition."
            ),
            "voice": voice_text,
            "image_prompt": (
                f"Create a cinematic image about {topic}, "
                f"scene {number}, realistic, detailed background, "
                "professional lighting, 16:9."
            ),
            "video_prompt": (
                f"Create a cinematic video about {topic}, "
                f"scene {number}, smooth camera movement, "
                "realistic motion and natural lighting."
            )
        })

    return scenes


def project_file(folder, project_id, filename):
    """Create a project-scoped path while sanitizing both the project identifier and supplied filename."""
    return folder / f"{safe_id(project_id)}_{secure_filename(filename)}"


# ============================================================
# SCRIPT GENERATOR
# ============================================================

def create_script(topic, language="Hindi", style="Story"):
    """Build a fixed-format Hindi or English script template. Shorts mode uses one middle section; other styles repeat it."""
    topic = clean_text(topic)

    if language == "Hindi":
        opening = f"नमस्कार दोस्तों! आज हम बात करेंगे {topic} के बारे में।"
        middle = (
            f"{topic} की इस कहानी में कई महत्वपूर्ण बातें सामने आती हैं। "
            "हर दृश्य हमें एक नया अनुभव देता है।"
        )
        ending = (
            "अगर आपको यह वीडियो पसंद आया हो तो चैनल को सब्सक्राइब करें। "
            "धन्यवाद!"
        )
    else:
        opening = f"Welcome everyone! Today we explore {topic}."
        middle = (
            f"This story about {topic} has several interesting moments. "
            "Let's explore them together."
        )
        ending = "Subscribe for more videos. Thank you for watching!"

    if style == "Shorts":
        return f"{opening}\n{middle}\n{ending}"

    return "\n\n".join([opening, middle, middle, ending])


# ============================================================
# SEO GENERATOR
# ============================================================

def create_seo(topic, channel=""):
    """Return basic title, description, tags, and hashtags. These are template suggestions, not live keyword research."""
    topic = clean_text(topic, 200)
    channel = clean_text(channel, 100)

    title = f"{topic} | {channel or 'YouTube Video'}"

    description = (
        f"इस वीडियो में जानिए {topic} के बारे में। "
        "वीडियो पसंद आए तो Like, Share और Subscribe करें।"
    )

    tags = [
        "YouTube", "Hindi Video", "Creator",
        "Trending", "Shorts", topic
    ]

    return {
        "title": title,
        "description": description,
        "tags": tags,
        "hashtags": ["#YouTube", "#Hindi", "#Shorts"]
    }


# ============================================================
# CONTENT CALENDAR
# ============================================================

def create_calendar(topic, language="Hindi"):
    """Build a fixed seven-day idea list. The language argument currently does not change the generated ideas."""
    days = []

    ideas = [
        "Introduction",
        "Main Story",
        "Important Facts",
        "Behind The Scenes",
        "Short Video",
        "Audience Questions",
        "Weekly Summary"
    ]

    for index, idea in enumerate(ideas):
        days.append({
            "day": index + 1,
            "idea": f"{topic} - {idea}",
            "format": "Shorts" if index in [2, 4] else "Long Video"
        })

    return days


# ============================================================
# THUMBNAIL AND IMAGE PROMPTS
# ============================================================

def create_thumbnail_prompt(topic):
    """Return prompt text for a separate image-generation tool; no thumbnail image is rendered here."""
    return (
        f"Professional YouTube thumbnail about {topic}, "
        "16:9 aspect ratio, cinematic lighting, clear subject, "
        "high contrast, detailed background, attractive composition, "
        "no watermark."
    )


def create_image_prompts(topic, count=6):
    """Return scene-oriented image prompt text; this function does not create image files."""
    return [
        f"Cinematic realistic image of {topic}, scene {i}, "
        "professional composition, natural lighting, 16:9."
        for i in range(1, count + 1)
    ]


# ============================================================
# VILLAGE STORY MODE
# ============================================================

def village_story():
    """Return the built-in six-scene village-story outline."""
    return [
        {
            "scene": 1,
            "title": "सुबह का गाँव",
            "description": "गाँव में सूर्योदय, खेत और पक्षियों की आवाज।"
        },
        {
            "scene": 2,
            "title": "गाँव की गलियाँ",
            "description": "गाँव के घर, बच्चे और रोजमर्रा की जिंदगी।"
        },
        {
            "scene": 3,
            "title": "गाँव का जीवन",
            "description": "लोग अपने काम में व्यस्त हैं।"
        },
        {
            "scene": 4,
            "title": "किसानों की मेहनत",
            "description": "खेतों में किसान मेहनत कर रहे हैं और ट्रैक्टर चल रहा है।"
        },
        {
            "scene": 5,
            "title": "सुंदर गाँव की शाम",
            "description": "सूरज ढल रहा है और गाँव में सुनहरी रोशनी है।"
        },
        {
            "scene": 6,
            "title": "मेरा गाँव मेरी पहचान",
            "description": "गाँव का सुंदर अंतिम दृश्य और भावनात्मक समापन।"
        }
    ]


# ============================================================
# AUDIO GENERATION
# ============================================================

async def save_speech(text, voice, path):
    """Use Edge TTS asynchronously to synthesize speech into the requested MP3 path. Requires external network access."""
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(path))


def generate_audio_file(text, voice_name, path):
    """Synchronously invoke Edge TTS using the selected voice label; unknown labels fall back to Hindi Male."""
    voice = VOICE.get(voice_name, VOICE["Hindi Male"])
    asyncio.run(save_speech(text, voice, path))


# ============================================================
# HTML DASHBOARD
# ============================================================

HTML = r"""
<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>YouTube AI Studio PRO</title>
<style>
*{box-sizing:border-box}
body{
 margin:0;background:#0c1221;color:#fff;
 font-family:Arial,sans-serif
}
header{
 background:#192746;padding:20px;text-align:center;
 border-bottom:2px solid #5865f2
}
main{max-width:1050px;margin:auto;padding:12px}
.card{
 background:#1b2943;padding:16px;border-radius:13px;
 margin:14px 0;border:1px solid #344567
}
h2{color:#a9bdff;font-size:20px}
h3{color:#b6c9ff}
input,select,textarea,button{
 width:100%;padding:12px;margin:7px 0;
 border-radius:8px;border:0;font-size:15px
}
input,select,textarea{background:#f5f5f5;color:#111}
button{
 background:#5865f2;color:white;font-weight:bold;
 cursor:pointer
}
button:disabled{opacity:.5}
button.secondary{background:#344567}
.scene{
 background:#263653;padding:13px;border-radius:10px;
 margin:12px 0
}
small{color:#c4cce0}
a{color:#9fc4ff}
audio{width:100%;margin:8px 0}
pre{
 white-space:pre-wrap;overflow-wrap:anywhere;
 background:#111a2d;padding:12px;border-radius:8px
}
.row{display:grid;grid-template-columns:1fr 1fr;gap:10px}
@media(max-width:600px){.row{grid-template-columns:1fr}}
.badge{
 display:inline-block;background:#344567;padding:5px 9px;
 border-radius:8px;margin:3px;font-size:12px
}
</style>
</head>
<body>
<header>
<h1>🎬 YouTube AI Studio PRO</h1>
<p>All-in-One Creator Automation Dashboard</p>
<small>Script • Scenes • Voice • Clips • Editing • Export</small>
</header>

<main>

<div class="card">
<h2>1. AI Script & Project Generator</h2>
<label>Channel Name</label>
<input id="channel" placeholder="Enter channel name">
<label>Video Topic</label>
<textarea id="topic" rows="3" placeholder="Enter video topic"></textarea>
<div class="row">
<div>
<label>Duration</label>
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
<option>Hindi</option>
<option>English</option>
</select>
</div>
</div>
<label>Voice</label>
<select id="voice">
<option>Hindi Male</option>
<option>Hindi Female</option>
<option>English Male</option>
<option>English Female</option>
</select>
<button onclick="generate()">Generate Project & Scenes</button>
<p id="status"></p>
</div>

<div class="card">
<h2>2. Scene Planner & Voice Studio</h2>
<div id="scenes">Generate a project first.</div>
</div>

<div class="card">
<h2>3. All Audio ZIP Export</h2>
<button onclick="downloadZip()">Download All Scene Audio ZIP</button>
<p id="zipStatus"></p>
</div>

<div class="card">
<h2>4. YouTube Shorts Generator</h2>
<button onclick="makeShorts()">Create Shorts Script</button>
<pre id="shorts"></pre>
</div>

<div class="card">
<h2>5. Thumbnail Designer</h2>
<button onclick="makeThumbnail()">Generate Thumbnail Prompt</button>
<pre id="thumbnail"></pre>
</div>

<div class="card">
<h2>6. Image Prompt Generator</h2>
<button onclick="makeImages()">Generate Scene Image Prompts</button>
<pre id="images"></pre>
</div>

<div class="card">
<h2>7. Advanced YouTube SEO</h2>
<button onclick="makeSEO()">Generate SEO</button>
<pre id="seo"></pre>
</div>

<div class="card">
<h2>8. Background Music Planner</h2>
<select id="music">
<option>Emotional Piano</option>
<option>Inspirational Music</option>
<option>Village Ambient</option>
<option>Documentary Background</option>
<option>Peaceful Nature</option>
<option>Action Cinematic</option>
</select>
<button onclick="musicPlan()">Create Music Plan</button>
<pre id="musicResult"></pre>
</div>

<div class="card">
<h2>9. 7-Day Content Calendar</h2>
<button onclick="makeCalendar()">Generate Weekly Calendar</button>
<pre id="calendar"></pre>
</div>

<div class="card">
<h2>10. Village Story Mode</h2>
<button onclick="villageMode()">Load Six-Part Village Story</button>
<pre id="village"></pre>
</div>

<div class="card">
<h2>11. Creator Assistant</h2>
<textarea id="question" rows="2" placeholder="Ask your creator planning question"></textarea>
<button onclick="assistant()">Get Creator Suggestions</button>
<pre id="assistantResult"></pre>
</div>

<div class="card">
<h2>12. Video Clip Manager</h2>
<p>Upload your video clips. Select them in scene order.</p>
<input type="file" id="videos" accept="video/*" multiple>
<button onclick="uploadVideos()">Upload Video Clips</button>
<p id="uploadStatus"></p>
<div id="clipList"></div>
</div>

<div class="card">
<h2>13. Video Editor</h2>
<label>Transition Plan</label>
<select id="transition">
<option value="cut">Simple Cut</option>
<option value="fade">Fade Plan</option>
<option value="dissolve">Dissolve Plan</option>
</select>
<label>Video Format</label>
<select id="format">
<option value="mp4">MP4</option>
</select>
<button onclick="mergeVideos()">Create Final MP4</button>
<p id="mergeStatus"></p>
<div id="finalVideo"></div>
</div>

<div class="card">
<h2>14. Effects & Transitions Planner</h2>
<select id="effect">
<option>Slow Zoom</option>
<option>Pan Movement</option>
<option>Fade In / Fade Out</option>
<option>Cross Dissolve</option>
<option>Cinematic Color</option>
<option>Documentary Style</option>
</select>
<button onclick="effectPlan()">Create Effects Plan</button>
<pre id="effectResult"></pre>
</div>

<div class="card">
<h2>15. Final MP4 & ZIP Export</h2>
<button onclick="downloadZip()">Download Audio ZIP</button>
<button onclick="mergeVideos()">Build Final MP4</button>
<p>Final video बनने के बाद नीचे उसका डाउनलोड लिंक दिखाई देगा।</p>
</div>

<div class="card">
<h2>16. YouTube Private Review & Upload Preparation</h2>
<label>Review Notes</label>
<textarea id="review" rows="3" placeholder="Write your video review notes"></textarea>
<button onclick="saveReview()">Save Review Notes</button>
<p id="reviewStatus"></p>
<p><small>YouTube upload के लिए Google OAuth और YouTube Data API की जरूरत है। इस dashboard में अभी automatic upload connected नहीं है।</small></p>
</div>

<div class="card">
<h2>17. Extra Creator Tools</h2>
<button onclick="copyAll()">Copy Topic & Project Details</button>
<button class="secondary" onclick="window.location.reload()">Refresh Dashboard</button>
<pre id="extra"></pre>
</div>

<footer class="card">
<h3>System Information</h3>
<small>
YouTube AI Studio PRO<br>
Audio: Edge TTS<br>
Video merging: FFmpeg<br>
Project information: SQLite<br>
External AI and video APIs require configuration.<br>
Keep a local copy of important exported files.
</small>
</footer>

</main>

<script>
let projectId="";
let projectScenes=[];
let uploadedClips=[];

function topic(){
 return document.getElementById("topic").value.trim();
}

function channel(){
 return document.getElementById("channel").value.trim();
}

function show(id,value){
 document.getElementById(id).textContent=value;
}

async function post(url,data){
 const response=await fetch(url,{
  method:"POST",
  headers:{"Content-Type":"application/json"},
  body:JSON.stringify(data)
 });
 const result=await response.json();
 if(!response.ok)throw new Error(result.error||"Request failed");
 return result;
}

async function generate(){
 if(!topic()){alert("Enter a topic first");return;}
 show("status","Creating project...");
 try{
  const result=await post("/generate",{
   topic:topic(),
   channel:channel(),
   duration:document.getElementById("duration").value,
   language:document.getElementById("language").value,
   voice:document.getElementById("voice").value
  });
  projectId=result.project_id;
  projectScenes=result.scenes;
  uploadedClips=[];
  show("status","Project created: "+projectId);
  renderScenes();
 }catch(e){show("status",e.message);}
}

function renderScenes(){
 const root=document.getElementById("scenes");
 root.innerHTML="";
 projectScenes.forEach(scene=>{
  const div=document.createElement("div");
  div.className="scene";
  const title=document.createElement("h3");
  title.textContent=scene.title;
  const description=document.createElement("p");
  description.textContent=scene.description;
  const voiceText=document.createElement("p");
  voiceText.textContent=scene.voice;
  const button=document.createElement("button");
  button.textContent="Generate Scene Audio";
  const audio=document.createElement("audio");
  audio.controls=true;
  audio.style.display="none";
  const link=document.createElement("a");
  link.textContent="Download Scene Audio";
  link.style.display="none";
  button.onclick=async()=>{
   button.disabled=true;
   button.textContent="Generating...";
   try{
    const result=await post(
     "/audio/"+projectId+"/"+scene.number,
     {
      voice:document.getElementById("voice").value,
      text:scene.voice
     }
    );
    audio.src=result.url;
    audio.style.display="block";
    link.href=result.url;
    link.download="scene_"+scene.number+".mp3";
    link.style.display="block";
    button.textContent="Audio Ready";
   }catch(e){
    alert(e.message);
    button.textContent="Retry Audio";
   }
   button.disabled=false;
  };
  div.append(title,description,voiceText,button,audio,link);
  root.appendChild(div);
 });
}

function downloadZip(){
 if(!projectId){alert("Generate a project first");return;}
 window.location="/zip/"+projectId;
}

async function makeShorts(){
 if(!topic())return alert("Enter topic first");
 try{
  const result=await post("/tools/shorts",{topic:topic()});
  show("shorts",result.script);
 }catch(e){show("shorts",e.message);}
}

async function makeThumbnail(){
 if(!topic())return alert("Enter topic first");
 const result=await post("/tools/thumbnail",{topic:topic()});
 show("thumbnail",result.prompt);
}

async function makeImages(){
 if(!topic())return alert("Enter topic first");
 const result=await post("/tools/images",{topic:topic()});
 show("images",result.prompts.join("\n\n"));
}

async function makeSEO(){
 if(!topic())return alert("Enter topic first");
 const result=await post("/tools/seo",{topic:topic(),channel:channel()});
 show("seo",JSON.stringify(result,null,2));
}

function musicPlan(){
 const style=document.getElementById("music").value;
 show("musicResult",
  "Music style: "+style+
  "\nSuggested placement: Opening, middle scenes and ending."+
  "\nUse music that you have permission to use."
 );
}

async function makeCalendar(){
 if(!topic())return alert("Enter topic first");
 const result=await post("/tools/calendar",{topic:topic()});
 show("calendar",JSON.stringify(result.days,null,2));
}

async function villageMode(){
 const result=await post("/tools/village",{});
 show("village",JSON.stringify(result.scenes,null,2));
}

async function assistant(){
 const question=document.getElementById("question").value.trim();
 if(!question)return alert("Enter a question");
 const result=await post("/tools/assistant",{question});
 show("assistantResult",result.answer);
}

async function uploadVideos(){
 if(!projectId)return alert("Generate a project first");
 const files=document.getElementById("videos").files;
 if(!files.length)return alert("Select clips first");

 const fd=new FormData();
 fd.append("project_id",projectId);
 for(const file of files)fd.append("videos",file);

 show("uploadStatus","Uploading clips...");
 try{
  const response=await fetch("/upload-videos",{method:"POST",body:fd});
  const result=await response.json();
  if(!response.ok)throw new Error(result.error);
  uploadedClips=result.files;
  show("uploadStatus","Uploaded "+result.count+" clips.");
  show("clipList",result.files.join("\n"));
 }catch(e){show("uploadStatus",e.message);}
}

async function mergeVideos(){
 if(!projectId)return alert("Generate a project first");
 show("mergeStatus","Creating final MP4...");
 try{
  const result=await post("/merge/"+projectId,{
   transition:document.getElementById("transition").value,
   effect:document.getElementById("effect").value
  });
  show("mergeStatus","Final MP4 ready");
  const link=document.createElement("a");
  link.href=result.url;
  link.download="YouTube_AI_Studio_Final.mp4";
  link.textContent="Download Final MP4";
  const root=document.getElementById("finalVideo");
  root.innerHTML="";
  root.appendChild(link);
 }catch(e){show("mergeStatus",e.message);}
}

function effectPlan(){
 const effect=document.getElementById("effect").value;
 show("effectResult",
  "Selected effect: "+effect+
  "\nApply this effect in your video editor or configure an FFmpeg filter."
 );
}

async function saveReview(){
 if(!projectId)return alert("Generate a project first");
 const notes=document.getElementById("review").value;
 try{
  await post("/review/"+projectId,{notes});
  show("reviewStatus","Review notes saved.");
 }catch(e){show("reviewStatus",e.message);}
}

function copyAll(){
 const text=
  "Channel: "+channel()+
  "\nTopic: "+topic()+
  "\nProject ID: "+projectId;
 if(navigator.clipboard){
  navigator.clipboard.writeText(text)
   .then(()=>show("extra","Copied project details."));
 }else{
  show("extra",text);
 }
}
</script>
</body>
</html>
"""


# ============================================================
# MAIN DASHBOARD
# ============================================================

@app.route("/")
def home():
    """Render the single-page dashboard HTML."""
    return render_template_string(HTML)


@app.route("/health")
def health():
    """Return a lightweight JSON health response and server timestamp."""
    return jsonify({
        "status": "ok",
        "app": "YouTube AI Studio PRO",
        "time": datetime.now().isoformat()
    })


# ============================================================
# PROJECT CREATION
# ============================================================

@app.route("/generate", methods=["POST"])
def generate():
    """Create and persist a project. POST JSON: required ``topic`` plus optional ``channel``, ``duration`` (1/3/5/10), ``language`` (Hindi/English), and ``voice``. Returns project ID, scenes, and count."""
    data = request.get_json(silent=True) or {}

    topic = clean_text(data.get("topic"), 1000)
    if not topic:
        return jsonify({"error": "Topic is required"}), 400

    duration = str(data.get("duration", "1"))
    if duration not in DURATIONS:
        duration = "1"

    language = data.get("language", "Hindi")
    if language not in ["Hindi", "English"]:
        language = "Hindi"

    project_id = uuid.uuid4().hex[:12]

    scenes = make_scenes(
        topic,
        DURATIONS[duration],
        language
    )

    project = {
        "id": project_id,
        "title": topic,
        "topic": topic,
        "channel": clean_text(data.get("channel"), 100),
        "duration": duration,
        "language": language,
        "voice": data.get("voice", "Hindi Male"),
        "scenes": scenes,
        "videos": [],
        "created": datetime.now().isoformat()
    }

    save_project(project_id, project)

    return jsonify({
        "project_id": project_id,
        "scenes": scenes,
        "count": len(scenes)
    })


# ============================================================
# SCRIPT TOOLS
# ============================================================

@app.route("/tools/shorts", methods=["POST"])
def shorts_tool():
    """POST JSON ``topic`` and return a templated Shorts script; blank topics receive HTTP 400."""
    data = request.get_json(silent=True) or {}
    topic = clean_text(data.get("topic"))

    if not topic:
        return jsonify({"error": "Topic required"}), 400

    return jsonify({
        "script": create_script(topic, "Hindi", "Shorts")
    })


@app.route("/tools/thumbnail", methods=["POST"])
def thumbnail_tool():
    """POST JSON ``topic`` and return thumbnail prompt text, not an image."""
    data = request.get_json(silent=True) or {}
    topic = clean_text(data.get("topic"))

    if not topic:
        return jsonify({"error": "Topic required"}), 400

    return jsonify({
        "prompt": create_thumbnail_prompt(topic)
    })


@app.route("/tools/images", methods=["POST"])
def images_tool():
    """POST JSON ``topic`` and return six image prompt strings."""
    data = request.get_json(silent=True) or {}
    topic = clean_text(data.get("topic"))

    if not topic:
        return jsonify({"error": "Topic required"}), 400

    return jsonify({
        "prompts": create_image_prompts(topic)
    })


@app.route("/tools/seo", methods=["POST"])
def seo_tool():
    """POST JSON ``topic`` and optional ``channel``; return title, description, tags, and hashtags."""
    data = request.get_json(silent=True) or {}
    topic = clean_text(data.get("topic"))

    if not topic:
        return jsonify({"error": "Topic required"}), 400

    return jsonify(
        create_seo(topic, data.get("channel", ""))
    )


@app.route("/tools/calendar", methods=["POST"])
def calendar_tool():
    """POST JSON ``topic`` and return a seven-day calendar."""
    data = request.get_json(silent=True) or {}
    topic = clean_text(data.get("topic"))

    if not topic:
        return jsonify({"error": "Topic required"}), 400

    return jsonify({
        "days": create_calendar(topic)
    })


@app.route("/tools/village", methods=["POST"])
def village_tool():
    """Return the built-in six-scene village story; no body is required."""
    return jsonify({
        "scenes": village_story()
    })


@app.route("/tools/assistant", methods=["POST"])
def creator_assistant():
    """POST JSON ``question`` and return fixed creator tips with the question echoed. This is not an LLM-backed assistant."""
    data = request.get_json(silent=True) or {}
    question = clean_text(data.get("question"))

    if not question:
        return jsonify({"error": "Question required"}), 400

    answer = (
        "Creator suggestion:\n"
        "1. Start with a clear video hook.\n"
        "2. Keep each scene focused on one idea.\n"
        "3. Use readable titles and descriptions.\n"
        "4. Review audio and video before export.\n"
        "5. Use original or properly licensed media.\n"
        "Your question: " + question
    )

    return jsonify({"answer": answer})


# ============================================================
# AUDIO GENERATION
# ============================================================

@app.route("/audio/<project_id>/<int:number>", methods=["POST"])
def create_audio(project_id, number):
    """Generate one scene MP3. POST JSON may include ``voice`` and ``text``. Returns a media URL and filename or a JSON error."""
    project = get_project(project_id)

    if not project:
        return jsonify({"error": "Project not found"}), 404

    scene = next(
        (s for s in project["scenes"] if s["number"] == number),
        None
    )

    if not scene:
        return jsonify({"error": "Scene not found"}), 404

    data = request.get_json(silent=True) or {}

    voice_name = data.get("voice", project["voice"])
    if voice_name not in VOICE:
        voice_name = "Hindi Male"

    text = clean_text(data.get("text", scene["voice"]), 5000)

    if not text:
        return jsonify({"error": "Audio text is empty"}), 400

    filename = f"{safe_id(project_id)}_scene_{number}.mp3"
    path = AUDIO_DIR / filename

    try:
        generate_audio_file(text, voice_name, path)
    except Exception as exc:
        return jsonify({
            "error": "Audio generation failed: " + str(exc)
        }), 500

    return jsonify({
        "url": url_for("get_audio", filename=filename),
        "filename": filename
    })


@app.route("/audio-file/<filename>")
def get_audio(filename):
    """Serve an existing generated MP3 by sanitized filename."""
    filename = secure_filename(filename)
    path = AUDIO_DIR / filename

    if not path.is_file():
        return "Audio not found", 404

    return send_file(path, mimetype="audio/mpeg")


# ============================================================
# AUDIO ZIP
# ============================================================

@app.route("/zip/<project_id>")
def audio_zip(project_id):
    """Package existing scene MP3s for a project into a ZIP. Missing scene files are skipped; HTTP 400 is returned if none exist."""
    project = get_project(project_id)

    if not project:
        return "Project not found", 404

    memory = io.BytesIO()
    count = 0

    with zipfile.ZipFile(
        memory, "w", zipfile.ZIP_DEFLATED
    ) as archive:
        for scene in project["scenes"]:
            filename = (
                f"{safe_id(project_id)}_scene_{scene['number']}.mp3"
            )
            path = AUDIO_DIR / filename

            if path.is_file():
                archive.write(
                    path,
                    arcname=f"scene_{scene['number']}.mp3"
                )
                count += 1

    if not count:
        return "Generate audio first.", 400

    memory.seek(0)

    return send_file(
        memory,
        mimetype="application/zip",
        as_attachment=True,
        download_name="YouTube_AI_Studio_Audio.zip"
    )


# ============================================================
# VIDEO UPLOAD
# ============================================================

@app.route("/upload-videos", methods=["POST"])
def upload_videos():
    """Accept multipart ``project_id`` and repeated ``videos`` files. Unsupported extensions are skipped; accepted filenames replace the project's video list."""
    project_id = safe_id(request.form.get("project_id", ""))
    project = get_project(project_id)

    if not project:
        return jsonify({"error": "Project not found"}), 404

    files = request.files.getlist("videos")

    if not files:
        return jsonify({"error": "No video files selected"}), 400

    saved = []

    for index, file in enumerate(files, start=1):
        if not file.filename:
            continue

        ext = Path(file.filename).suffix.lower()

        if ext not in ALLOWED_VIDEO:
            continue

        filename = (
            f"{project_id}_clip_{index:03d}{ext}"
        )

        file.save(VIDEO_DIR / filename)
        saved.append(filename)

    project["videos"] = saved
    save_project(project_id, project)

    return jsonify({
        "count": len(saved),
        "files": saved
    })


# ============================================================
# VIDEO MERGE
# ============================================================

@app.route("/merge/<project_id>", methods=["POST"])
def merge_videos(project_id):
    """Concatenate project clips using FFmpeg. ``transition`` and ``effect`` are accepted but currently ignored; stream-copy requires compatible media streams."""
    project_id = safe_id(project_id)
    project = get_project(project_id)

    if not project:
        return jsonify({"error": "Project not found"}), 404

    clips = project.get("videos", [])

    if not clips:
        return jsonify({"error": "Upload video clips first"}), 400

    inputs = []

    for clip in clips:
        path = VIDEO_DIR / secure_filename(clip)
        if path.is_file():
            inputs.append(path)

    if not inputs:
        return jsonify({"error": "No valid clips found"}), 400

    # Stream-copy concatenation avoids re-encoding but requires compatible clips.
    # Set FFMPEG_PATH if FFmpeg is not available as "ffmpeg" on PATH.
    ffmpeg = os.environ.get("FFMPEG_PATH", "ffmpeg")
    output = OUTPUT_DIR / f"{project_id}_final.mp4"
    list_file = OUTPUT_DIR / f"{project_id}_list.txt"

    with open(list_file, "w", encoding="utf-8") as file:
        for path in inputs:
            file.write(
                "file '" + str(path.resolve()) + "'\n"
            )

    # The selected transition/effect values are currently planning-only; no filters are applied.
    try:
        result = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(list_file),
                "-c", "copy",
                str(output)
            ],
            capture_output=True,
            text=True,
            timeout=900
        )

        if result.returncode != 0:
            return jsonify({
                "error": (
                    "FFmpeg could not merge the clips. "
                    "The clips may have different formats, "
                    "codecs, resolutions or frame rates."
                )
            }), 500

    except FileNotFoundError:
        return jsonify({
            "error": "FFmpeg is not installed on the server."
        }), 500

    except subprocess.TimeoutExpired:
        return jsonify({
            "error": "Video merge timed out."
        }), 504

    return jsonify({
        "url": url_for(
            "get_video",
            filename=output.name
        ),
        "filename": output.name
    })


@app.route("/video-file/<filename>")
def get_video(filename):
    """Serve a completed MP4 as a download using a sanitized filename."""
    filename = secure_filename(filename)
    path = OUTPUT_DIR / filename

    if not path.is_file():
        return "Video not found", 404

    return send_file(
        path,
        mimetype="video/mp4",
        as_attachment=True,
        download_name=filename
    )


# ============================================================
# REVIEW NOTES
# ============================================================

@app.route("/review/<project_id>", methods=["POST"])
def save_review(project_id):
    """Append ``notes`` from a JSON POST to SQLite. Each save creates a new note row rather than replacing previous notes."""
    project = get_project(project_id)

    if not project:
        return jsonify({"error": "Project not found"}), 404

    data = request.get_json(silent=True) or {}
    notes = clean_text(data.get("notes"), 5000)

    with db() as con:
        con.execute(
            "INSERT INTO notes (project_id,title,content,created) "
            "VALUES (?,?,?,?)",
            (
                safe_id(project_id),
                "Video Review",
                notes,
                datetime.now().isoformat()
            )
        )

    return jsonify({"status": "saved"})


# ============================================================
# PROJECT INFORMATION
# ============================================================

@app.route("/project/<project_id>")
def project_info(project_id):
    """Return a compact project summary including scene and uploaded-video counts."""
    project = get_project(project_id)

    if not project:
        return jsonify({"error": "Project not found"}), 404

    return jsonify({
        "id": project_id,
        "title": project.get("title"),
        "topic": project.get("topic"),
        "channel": project.get("channel"),
        "duration": project.get("duration"),
        "scene_count": len(project.get("scenes", [])),
        "video_count": len(project.get("videos", []))
    })


@app.route("/projects")
def list_projects():
    """Return project metadata newest first; scene text, media, and review notes are not included."""
    with db() as con:
        rows = con.execute(
            "SELECT id,title,topic,channel,created "
            "FROM projects ORDER BY created DESC"
        ).fetchall()

    return jsonify({
        "projects": [dict(row) for row in rows]
    })


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(413)
def too_large(error):
    """Convert Flask's request-too-large error into a JSON response."""
    return jsonify({
        "error": "Upload is too large. Reduce file size."
    }), 413


@app.errorhandler(404)
def not_found(error):
    """Return a JSON 404 response for missing routes or files."""
    return jsonify({
        "error": "Requested page or file was not found."
    }), 404


@app.errorhandler(500)
def server_error(error):
    """Return a generic JSON 500 response; detailed diagnostics belong in server logs."""
    return jsonify({
        "error": "Server error. Check Render logs."
    }), 500


# ============================================================
# START SERVER
# ============================================================

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )
