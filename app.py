
import os
import re
import io
import uuid
import zipfile
import asyncio
import subprocess
from pathlib import Path
from flask import (
    Flask, request, jsonify, send_file,
    render_template_string, url_for
)
from werkzeug.utils import secure_filename
import edge_tts

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

BASE = Path("workspace")
AUDIO_DIR = BASE / "audio"
VIDEO_DIR = BASE / "video"
OUTPUT_DIR = BASE / "output"

for folder in [AUDIO_DIR, VIDEO_DIR, OUTPUT_DIR]:
    folder.mkdir(parents=True, exist_ok=True)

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

PROJECTS = {}


def safe_id(value):
    return re.sub(r"[^a-zA-Z0-9_-]", "", value)


def make_scenes(topic, count, language):
    scenes = []
    for i in range(count):
        scenes.append({
            "number": i + 1,
            "title": f"Scene {i + 1}",
            "description": (
                f"{topic}. Scene {i + 1}: "
                f"Create a cinematic visual showing "
                f"{topic}, with realistic details, "
                f"smooth camera movement and natural lighting."
            ),
            "voice": (
                f"{topic}. यह हमारी कहानी का दृश्य "
                f"नंबर {i + 1} है।"
                if language == "Hindi" else
                f"{topic}. This is scene number {i + 1}."
            )
        })
    return scenes


HTML = r"""
<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>YouTube AI Studio PRO</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#101525;color:#fff;
font-family:Arial,sans-serif}
header{padding:20px;background:#19233c;text-align:center}
main{max-width:950px;margin:auto;padding:15px}
.card{background:#1c2943;padding:16px;border-radius:13px;
margin:14px 0}
input,select,textarea,button{width:100%;padding:12px;
margin:7px 0;border-radius:8px;border:0;font-size:15px}
input,select,textarea{background:#f4f4f4;color:#111}
button{background:#5865f2;color:white;font-weight:bold}
button:disabled{opacity:.5}
.scene{background:#263653;padding:14px;border-radius:10px;
margin:12px 0}
.scene h3{margin-top:0;color:#9eb5ff}
a{color:#9fc4ff}
small{color:#c4cce0}
audio{width:100%;margin:8px 0}
</style>
</head>
<body>
<header>
<h1>🎬 YouTube AI Studio PRO</h1>
<p>Complete Creator Automation Dashboard</p>
</header>
<main>
<div class="card">
<h2>✨ AI Video & Script Studio</h2>
<label>Channel Name</label>
<input id="channel" placeholder="Enter channel name">
<label>Video Topic</label>
<textarea id="topic" rows="3"
placeholder="Enter your video topic"></textarea>
<label>Video Duration</label>
<select id="duration">
<option value="1">1 Minute</option>
<option value="3">3 Minutes</option>
<option value="5">5 Minutes</option>
<option value="10">10 Minutes</option>
</select>
<label>Language</label>
<select id="language">
<option>Hindi</option><option>English</option>
</select>
<label>Voice</label>
<select id="voice">
<option>Hindi Male</option>
<option>Hindi Female</option>
<option>English Male</option>
<option>English Female</option>
</select>
<button onclick="generate()">Generate Scenes</button>
<p id="status"></p>
</div>

<div class="card">
<h2>🎞️ Scene List</h2>
<div id="scenes">Generate scenes to see them here.</div>
</div>

<div class="card">
<h2>🎵 Audio ZIP</h2>
<button onclick="downloadZip()">Download All Audio ZIP</button>
</div>

<div class="card">
<h2>🎥 Video Editor</h2>
<p>Upload your generated video clips in scene order.</p>
<input type="file" id="videos" accept="video/*" multiple>
<button onclick="uploadVideos()">Upload Video Clips</button>
<p id="uploadStatus"></p>
<button onclick="mergeVideos()">Create Final MP4</button>
<p id="mergeStatus"></p>
<div id="finalVideo"></div>
</div>

<div class="card">
<h2>📌 Creator Tools</h2>
<button onclick="showSEO()">Generate SEO Suggestions</button>
<div id="seo"></div>
<button onclick="showPrompts()">Generate Thumbnail & Video Prompts</button>
<div id="prompts"></div>
</div>

<footer><small>Review your video before publishing.
External video generation and YouTube upload APIs
must be configured separately.</small></footer>
</main>

<script>
let projectId = "";

async function generate(){
 const topic=document.getElementById("topic").value.trim();
 if(!topic){alert("Please enter a topic");return;}
 const status=document.getElementById("status");
 status.innerText="Creating scenes...";
 const data={
  topic,
  channel:document.getElementById("channel").value,
  duration:document.getElementById("duration").value,
  language:document.getElementById("language").value,
  voice:document.getElementById("voice").value
 };
 try{
  const r=await fetch("/generate",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify(data)
  });
  const j=await r.json();
  if(!r.ok)throw new Error(j.error||"Error");
  projectId=j.project_id;
  document.getElementById("scenes").innerHTML="";
  j.scenes.forEach(s=>{
   const div=document.createElement("div");
   div.className="scene";
   const title=document.createElement("h3");
   title.textContent=s.title;
   const desc=document.createElement("p");
   desc.textContent=s.description;
   const voice=document.createElement("p");
   voice.textContent=s.voice;
   const btn=document.createElement("button");
   btn.textContent="Generate Audio";
   const audio=document.createElement("audio");
   audio.controls=true;
   audio.style.display="none";
   const link=document.createElement("a");
   link.style.display="none";
   link.textContent="Download Audio";
   btn.onclick=async()=>{
    btn.disabled=true;
    btn.textContent="Generating Audio...";
    try{
     const ar=await fetch("/audio/"+projectId+"/"+s.number,{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
       voice:data.voice,
       text:s.voice
      })
     });
     const aj=await ar.json();
     if(!ar.ok)throw new Error(aj.error||"Audio error");
     audio.src=aj.url;
     audio.style.display="block";
     link.href=aj.url;
     link.download="scene_"+s.number+".mp3";
     link.style.display="block";
     btn.textContent="Audio Ready";
    }catch(e){
     alert(e.message);
     btn.textContent="Generate Audio";
    }
    btn.disabled=false;
   };
   div.append(title,desc,voice,btn,audio,link);
   document.getElementById("scenes").appendChild(div);
  });
  status.innerText="Scenes created: "+j.scenes.length;
 }catch(e){status.innerText=e.message;}
}

async function downloadZip(){
 if(!projectId){alert("Generate scenes first");return;}
 window.location="/zip/"+projectId;
}

async function uploadVideos(){
 if(!projectId){alert("Generate scenes first");return;}
 const files=document.getElementById("videos").files;
 if(!files.length){alert("Select video clips first");return;}
 const fd=new FormData();
 fd.append("project_id",projectId);
 for(let f of files)fd.append("videos",f);
 const status=document.getElementById("uploadStatus");
 status.innerText="Uploading...";
 try{
  const r=await fetch("/upload-videos",{method:"POST",body:fd});
  const j=await r.json();
  if(!r.ok)throw new Error(j.error);
  status.innerText="Uploaded "+j.count+" video clips.";
 }catch(e){status.innerText=e.message;}
}

async function mergeVideos(){
 if(!projectId){alert("Generate scenes first");return;}
 const status=document.getElementById("mergeStatus");
 status.innerText="Creating final video...";
 try{
  const r=await fetch("/merge/"+projectId,{method:"POST"});
  const j=await r.json();
  if(!r.ok)throw new Error(j.error);
  status.innerText="Final video ready!";
  document.getElementById("finalVideo").innerHTML=
   '<a href="'+j.url+'" download>Download Final MP4</a>';
 }catch(e){status.innerText=e.message;}
}

function showSEO(){
 const t=document.getElementById("topic").value;
 if(!t){alert("Enter a topic first");return;}
 document.getElementById("seo").innerText=
 "Title: "+t+" | Description: "+t+
 " | Tags: YouTube, "+t+", video";
}
function showPrompts(){
 const t=document.getElementById("topic").value;
 if(!t){alert("Enter a topic first");return;}
 document.getElementById("prompts").innerText=
 "Thumbnail: Cinematic 16:9 image about "+t+
 ". Video prompt: realistic cinematic video about "+t+
 ", detailed scenes, smooth camera movement.";
}
</script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json(silent=True) or {}
    topic = str(data.get("topic", "")).strip()
    if not topic:
        return jsonify({"error": "Topic is required"}), 400

    duration = str(data.get("duration", "1"))
    count = DURATIONS.get(duration, 6)
    language = data.get("language", "Hindi")
    project_id = uuid.uuid4().hex[:12]

    scenes = make_scenes(topic, count, language)
    PROJECTS[project_id] = {
        "topic": topic,
        "channel": data.get("channel", ""),
        "voice": data.get("voice", "Hindi Male"),
        "scenes": scenes
    }
    return jsonify({
        "project_id": project_id,
        "scenes": scenes
    })


@app.route("/audio/<project_id>/<int:number>", methods=["POST"])
def create_audio(project_id, number):
    project_id = safe_id(project_id)
    project = PROJECTS.get(project_id)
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
    voice = VOICE.get(voice_name, VOICE["Hindi Male"])
    text = str(data.get("text", scene["voice"]))[:5000]

    filename = f"{project_id}_scene_{number}.mp3"
    path = AUDIO_DIR / filename

    try:
        async def save_speech():
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(path))

        asyncio.run(save_speech())
    except Exception as exc:
        return jsonify({"error": "Audio generation failed: " + str(exc)}), 500

    return jsonify({
        "url": url_for("get_audio", filename=filename)
    })


@app.route("/audio-file/<filename>")
def get_audio(filename):
    filename = secure_filename(filename)
    path = AUDIO_DIR / filename
    if not path.is_file():
        return "Audio not found", 404
    return send_file(path, mimetype="audio/mpeg")


@app.route("/zip/<project_id>")
def audio_zip(project_id):
    project_id = safe_id(project_id)
    project = PROJECTS.get(project_id)
    if not project:
        return "Project not found", 404

    memory = io.BytesIO()
    count = 0
    with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as archive:
        for scene in project["scenes"]:
            path = AUDIO_DIR / (
                f"{project_id}_scene_{scene['number']}.mp3"
            )
            if path.is_file():
                archive.write(
                    path,
                    arcname=f"scene_{scene['number']}.mp3"
                )
                count += 1

    if not count:
        return "Generate at least one scene audio first.", 400

    memory.seek(0)
    return send_file(
        memory,
        mimetype="application/zip",
        as_attachment=True,
        download_name="YouTube_AI_Studio_Audio.zip"
    )


@app.route("/upload-videos", methods=["POST"])
def upload_videos():
    project_id = safe_id(request.form.get("project_id", ""))
    if project_id not in PROJECTS:
        return jsonify({"error": "Project not found"}), 404

    files = request.files.getlist("videos")
    if not files:
        return jsonify({"error": "No video files selected"}), 400

    saved = []
    for index, file in enumerate(files, start=1):
        if not file.filename:
            continue
        ext = Path(file.filename).suffix.lower()
        if ext not in [".mp4", ".mov", ".mkv", ".webm"]:
            continue
        name = f"{project_id}_clip_{index:03d}{ext}"
        file.save(VIDEO_DIR / name)
        saved.append(name)

    PROJECTS[project_id]["videos"] = saved
    return jsonify({"count": len(saved), "files": saved})


@app.route("/merge/<project_id>", methods=["POST"])
def merge_videos(project_id):
    project_id = safe_id(project_id)
    project = PROJECTS.get(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    clips = project.get("videos", [])
    if not clips:
        return jsonify({"error": "Upload video clips first"}), 400

    ffmpeg = os.environ.get("FFMPEG_PATH", "ffmpeg")
    output = OUTPUT_DIR / f"{project_id}_final.mp4"
    inputs = []

    for clip in clips:
        path = VIDEO_DIR / secure_filename(clip)
        if path.is_file():
            inputs.append(path)

    if not inputs:
        return jsonify({"error": "No valid video clips found"}), 400

    list_file = OUTPUT_DIR / f"{project_id}_list.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for path in inputs:
            safe_path = str(path.resolve()).replace("'", "'\\''")
            f.write("file '" + safe_path + "'\n")

    try:
        result = subprocess.run(
            [
                ffmpeg, "-y", "-f", "concat", "-safe", "0",
                "-i", str(list_file), "-c", "copy", str(output)
            ],
            capture_output=True,
            text=True,
            timeout=900
        )
        if result.returncode != 0:
            return jsonify({
                "error": "FFmpeg could not merge these clips. "
                         "They may have different formats or settings. "
                         "Check that FFmpeg is installed."
            }), 500
    except FileNotFoundError:
        return jsonify({
            "error": "FFmpeg is not installed on the server."
        }), 500
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Video merge timed out"}), 504

    return jsonify({
        "url": url_for("get_video", filename=output.name)
    })


@app.route("/video-file/<filename>")
def get_video(filename):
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


@app.errorhandler(413)
def too_large(error):
    return jsonify({"error": "Upload is too large. Reduce file size."}), 413


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
