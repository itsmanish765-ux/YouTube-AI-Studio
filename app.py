
import os
import re
import io
import json
import asyncio
import zipfile
import logging
import urllib.request
import urllib.error

import edge_tts
from flask import (
    Flask, request, jsonify,
    render_template_string, send_file
)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

logging.basicConfig(level=logging.INFO)

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")

VOICES = {
    "hi_male": "hi-IN-MadhurNeural",
    "hi_female": "hi-IN-SwaraNeural",
    "en_male": "en-US-GuyNeural",
    "en_female": "en-US-JennyNeural"
}

DURATIONS = {
    "1": {"seconds": 60, "shots": 6},
    "3": {"seconds": 180, "shots": 18},
    "5": {"seconds": 300, "shots": 30},
    "10": {"seconds": 600, "shots": 60}
}

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>

<style>
* {box-sizing:border-box}

body {
    margin:0;
    padding:12px;
    background:#0f172a;
    color:white;
    font-family:Arial,sans-serif;
}

.card {
    max-width:850px;
    margin:15px auto;
    padding:18px;
    background:#1e293b;
    border-radius:16px;
}

h1 {text-align:center;color:#fb7185}
h2 {color:#38bdf8}
h3 {color:#7dd3fc}

.subtitle {
    text-align:center;
    color:#cbd5e1;
}

input,select,textarea,button {
    width:100%;
    padding:13px;
    margin:8px 0;
    border:0;
    border-radius:9px;
    font-size:15px;
}

input,select,textarea {
    background:#f8fafc;
    color:#111827;
}

textarea {
    min-height:90px;
    resize:vertical;
}

button {
    background:#e11d48;
    color:white;
    font-weight:bold;
    cursor:pointer;
}

button:disabled {
    opacity:.5;
    cursor:wait;
}

.blue {background:#0284c7}
.purple {background:#7c3aed}
.green {background:#059669}
.orange {background:#ea580c}
.dark {background:#334155}

.box {
    background:#0f172a;
    padding:14px;
    border-radius:10px;
    margin:12px 0;
    overflow-wrap:anywhere;
}

.shot {
    background:#334155;
    padding:14px;
    border-radius:12px;
    margin:14px 0;
    line-height:1.6;
    overflow-wrap:anywhere;
}

.small {
    color:#cbd5e1;
    font-size:13px;
}

.status {
    color:#86efac;
    font-weight:bold;
}

.error {
    color:#fca5a5;
    white-space:pre-wrap;
}

audio {width:100%;margin-top:10px}

a.download {
    display:block;
    padding:12px;
    background:#059669;
    color:white;
    text-align:center;
    border-radius:8px;
    text-decoration:none;
    margin-top:10px;
}

.progress {
    background:#0f172a;
    height:12px;
    border-radius:20px;
    overflow:hidden;
}

.bar {
    height:100%;
    width:0;
    background:#22c55e;
}

.footer {
    text-align:center;
    color:#94a3b8;
    margin-top:20px;
    font-size:13px;
}
</style>
</head>

<body>
<div class="card">

<h1>🎬 YouTube AI Studio</h1>
<p class="subtitle">Complete AI Video & Voice Studio</p>

<div class="box">
<h2>✨ AI Video Automation</h2>
<label>Channel Name</label>
<input id="channel" placeholder="Enter your YouTube channel name">

<label>Video Topic</label>
<input id="topic" maxlength="250"
placeholder="Example: My Beautiful Village">

<label>Video Duration</label>
<select id="duration">
<option value="1">1 Minute</option>
<option value="3">3 Minutes</option>
<option value="5">5 Minutes</option>
<option value="10">10 Minutes</option>
</select>

<label>Language</label>
<select id="language">
<option value="hi">Hindi</option>
<option value="en">English</option>
</select>

<label>Voice</label>
<select id="gender">
<option value="male">Male</option>
<option value="female">Female</option>
</select>

<label>Video Format</label>
<select id="format">
<option value="9:16">Vertical 9:16</option>
<option value="16:9">Landscape 16:9</option>
</select>

<button id="generateBtn" onclick="generatePlan()">
🚀 Generate Complete AI Script & Scenes
</button>

<button class="orange" onclick="nextVideo()">
🎬 Next Video
</button>
</div>

<div class="box">
<h2>🤖 ChatGPT Style AI Assistant</h2>
<div id="chatHistory"></div>

<textarea id="chatMessage"
placeholder="Ask AI anything about your video..."></textarea>

<button class="blue" onclick="sendChat()">
💬 Send Message to AI
</button>
</div>

<div class="box">
<h2>🎙️ MP3 Voice Studio</h2>

<button class="purple" id="allBtn"
onclick="generateAll()" disabled>
🎵 Generate All Scene MP3
</button>

<button class="green" id="combinedBtn"
onclick="generateCombined()" disabled>
🎧 Generate Complete Voice MP3
</button>

<button class="green" id="zipBtn"
onclick="downloadZip()" disabled>
📦 Download All MP3 ZIP
</button>

<div class="progress">
<div class="bar" id="progressBar"></div>
</div>
</div>

<p id="status" class="status"></p>
<p id="error" class="error"></p>

<div id="result"></div>

<div class="footer">
YouTube AI Studio | Complete AI Creator Platform
</div>
</div>

<script>
let currentShots = [];
let busy = false;

function status(t) {
    document.getElementById("status").textContent = t;
}

function errorText(t) {
    document.getElementById("error").textContent = t;
}

function progress(v) {
    document.getElementById("progressBar").style.width = v + "%";
}

async function api(url, data) {
    const r = await fetch(url, {
        method:"POST",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify(data)
    });

    if (!r.ok) {
        let message = "Server error";
        try {
            const d = await r.json();
            message = d.error || message;
        } catch(e) {}
        throw new Error(message);
    }
    return r;
}

function voiceKey() {
    return document.getElementById("language").value +
        "_" + document.getElementById("gender").value;
}

function voiceText(shot) {
    return document.getElementById("language").value === "hi"
        ? shot.voice_hi : shot.voice;
}

function add(parent, tag, text, cls) {
    const el = document.createElement(tag);
    el.textContent = text;
    if (cls) el.className = cls;
    parent.appendChild(el);
    return el;
}

async function generatePlan() {
    if (busy) return;

    const topic = document.getElementById("topic").value.trim();

    if (!topic) {
        errorText("Please enter a video topic.");
        return;
    }

    busy = true;
    errorText("");
    status("AI is preparing your complete video plan...");
    progress(0);

    const btn = document.getElementById("generateBtn");
    btn.disabled = true;

    document.getElementById("result").innerHTML = "";
    currentShots = [];

    document.getElementById("allBtn").disabled = true;
    document.getElementById("zipBtn").disabled = true;
    document.getElementById("combinedBtn").disabled = true;

    try {
        const r = await api("/generate", {
            topic:topic,
            duration:document.getElementById("duration").value,
            language:document.getElementById("language").value,
            channel:document.getElementById("channel").value,
            format:document.getElementById("format").value
        });

        const data = await r.json();
        currentShots = data.shots;

        const result = document.getElementById("result");

        add(result,"h2","🎬 "+data.total_duration+" Video Plan");
        add(result,"p","Total Scenes: "+currentShots.length);

        currentShots.forEach((shot,index) => {
            const box = document.createElement("div");
            box.className = "shot";

            add(box,"h3",shot.title);
            add(box,"p","⏱️ "+shot.duration);
            add(box,"p","🎥 Visual: "+shot.visual);
            add(box,"p","🎙️ Voice-over:");
            add(box,"p",voiceText(shot));

            add(box,"p","✨ AI Video Prompt:");
            add(box,"p",shot.prompt);

            const copy = add(box,"button","📋 Copy Video Prompt","blue");
            copy.onclick = async () => {
                try {
                    await navigator.clipboard.writeText(shot.prompt);
                    copy.textContent = "Copied!";
                } catch(e) {
                    copy.textContent = "Copy unavailable";
                }
            };

            const audioButton = add(
                box,"button","🎵 Generate MP3","purple"
            );

            audioButton.onclick = () =>
                generateOne(index,audioButton);

            const area = document.createElement("div");
            area.id = "audio-"+index;
            box.appendChild(area);

            result.appendChild(box);
        });

        document.getElementById("allBtn").disabled = false;
        document.getElementById("zipBtn").disabled = false;
        document.getElementById("combinedBtn").disabled = false;

        status("✅ AI script and "+currentShots.length+" scenes ready!");

    } catch(e) {
        errorText(e.message);
    } finally {
        busy = false;
        btn.disabled = false;
    }
}

function nextVideo() {
    document.getElementById("topic").value = "";
    document.getElementById("topic").focus();
    status("Enter the next video topic.");
}

async function sendChat() {
    const input = document.getElementById("chatMessage");
    const message = input.value.trim();

    if (!message) return;

    const history = document.getElementById("chatHistory");
    add(history,"p","You: "+message,"small");
    input.value = "";

    status("AI Assistant is thinking...");

    try {
        const r = await api("/chat", {
            message:message,
            topic:document.getElementById("topic").value,
            duration:document.getElementById("duration").value,
            language:document.getElementById("language").value
        });

        const data = await r.json();
        add(history,"div","AI: "+data.reply,"box");
        status("AI Assistant replied.");
    } catch(e) {
        errorText(e.message);
    }
}

function showAudio(blob,index,name) {
    const area = document.getElementById("audio-"+index);
    if (!area) return;

    area.innerHTML = "";

    const url = URL.createObjectURL(blob);
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.src = url;

    area.appendChild(audio);

    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.textContent = "💾 Save "+name;
    link.className = "download";
    area.appendChild(link);
}

async function generateOne(index,button) {
    const shot = currentShots[index];
    if (!shot) return;

    button.disabled = true;
    button.textContent = "Creating MP3...";

    try {
        const r = await api("/generate_voice", {
            text:voiceText(shot),
            voice:voiceKey()
        });

        const blob = await r.blob();
        showAudio(blob,index,"Shot_"+(index+1)+".mp3");
        button.textContent = "✅ MP3 Ready";
    } catch(e) {
        errorText(e.message);
        button.textContent = "Try Again";
    } finally {
        button.disabled = false;
    }
}

async function generateAll() {
    if (busy || !currentShots.length) return;

    busy = true;
    const btn = document.getElementById("allBtn");
    btn.disabled = true;
    document.getElementById("zipBtn").disabled = true;

    let done = 0;

    try {
        for (let i=0;i<currentShots.length;i++) {
            status("Generating MP3 "+(i+1)+" of "+currentShots.length);

            const r = await api("/generate_voice", {
                text:voiceText(currentShots[i]),
                voice:voiceKey()
            });

            const blob = await r.blob();
            showAudio(blob,i,"Shot_"+(i+1)+".mp3");

            done++;
            progress(done/currentShots.length*100);
        }

        status("🎉 All "+done+" MP3 clips are ready!");

    } catch(e) {
        errorText(e.message);
    } finally {
        busy = false;
        btn.disabled = false;
        document.getElementById("zipBtn").disabled = false;
    }
}

async function generateCombined() {
    if (!currentShots.length) return;

    const btn = document.getElementById("combinedBtn");
    btn.disabled = true;
    btn.textContent = "Creating complete voice...";

    try {
        const texts = currentShots.map(voiceText);

        const r = await api("/generate_combined_voice", {
            texts:texts,
            voice:voiceKey()
        });

        const blob = await r.blob();
        const url = URL.createObjectURL(blob);

        const result = document.getElementById("result");
        const box = document.createElement("div");
        box.className = "box";

        add(box,"h3","🎧 Complete Voice MP3 Ready");

        const audio = document.createElement("audio");
        audio.controls = true;
        audio.src = url;
        box.appendChild(audio);

        const link = document.createElement("a");
        link.href = url;
        link.download = "Complete_Voice.mp3";
        link.textContent = "💾 Save Complete Voice MP3";
        link.className = "download";
        box.appendChild(link);

        result.prepend(box);
        status("Complete voice MP3 ready!");

    } catch(e) {
        errorText(e.message);
    } finally {
        btn.disabled = false;
        btn.textContent = "🎧 Generate Complete Voice MP3";
    }
}

async function downloadZip() {
    if (!currentShots.length) return;

    const btn = document.getElementById("zipBtn");
    btn.disabled = true;
    btn.textContent = "Creating ZIP...";

    try {
        const r = await api("/generate_all_voice", {
            texts:currentShots.map(voiceText),
            voice:voiceKey()
        });

        const blob = await r.blob();
        const url = URL.createObjectURL(blob);

        const link = document.createElement("a");
        link.href = url;
        link.download = "YouTube_AI_Studio_MP3.zip";
        link.click();

        setTimeout(()=>URL.revokeObjectURL(url),60000);
        status("ZIP download started!");

    } catch(e) {
        errorText(e.message);
    } finally {
        btn.disabled = false;
        btn.textContent = "📦 Download All MP3 ZIP";
    }
}
</script>
</body>
</html>
"""


def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def openai_request(messages, max_tokens=7000):
    if not OPENAI_API_KEY:
        raise ValueError(
            "OpenAI API Key is not configured in Render."
        )

    payload = {
        "model": OPENAI_MODEL,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": max_tokens
    }

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + OPENAI_API_KEY
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))

        return result["choices"][0]["message"]["content"]

    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")
        app.logger.error("OpenAI API error: %s", detail[:1000])
        raise ValueError(
            "AI API request failed. Check API key, billing and model settings."
        )


def extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text)
    text = re.sub(r"```$", "", text)
    start = text.find("{")
    end = text.rfind("}")

    if start < 0 or end < start:
        raise ValueError("AI did not return valid JSON.")

    return json.loads(text[start:end+1])


def validate_voice(data):
    key = clean_text(data.get("voice") or "hi_male")
    if key not in VOICES:
        raise ValueError("Unsupported voice selection.")
    return key


def validate_script(text):
    text = clean_text(text)
    if not text:
        raise ValueError("Voice-over script is empty.")
    if len(text) > 5000:
        raise ValueError("Each voice script must be under 5000 characters.")
    return text


async def make_audio(text, voice):
    communicate = edge_tts.Communicate(text, voice)
    audio = io.BytesIO()

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.write(chunk["data"])

    result = audio.getvalue()

    if not result:
        raise ValueError("Voice service returned empty audio.")

    return result


def create_audio(text, voice):
    return asyncio.run(make_audio(text, voice))


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json(silent=True) or {}

    topic = clean_text(data.get("topic"))
    duration = clean_text(data.get("duration") or "1")
    language = clean_text(data.get("language") or "hi")
    channel = clean_text(data.get("channel") or "My Channel")
    video_format = clean_text(data.get("format") or "9:16")

    if not topic:
        return jsonify({"error": "Please enter a video topic."}), 400

    if len(topic) > 250:
        return jsonify({"error": "Topic is too long."}), 400

    if duration not in DURATIONS:
        return jsonify({"error": "Select a valid duration."}), 400

    if language not in ("hi", "en"):
        return jsonify({"error": "Unsupported language."}), 400

    if video_format not in ("9:16", "16:9"):
        return jsonify({"error": "Unsupported video format."}), 400

    settings = DURATIONS[duration]
    shot_count = settings["shots"]
    seconds = settings["seconds"]

    language_name = "Hindi" if language == "hi" else "English"

    system_prompt = """
You are a professional YouTube video scriptwriter and scene planner.
Return ONLY valid JSON.
Create original, meaningful and non-repetitive narration.
Every scene must have a useful visual description and video prompt.
Keep narration appropriate for approximately 10 seconds of natural speech.
Do not repeat the same sentence to fill time.
"""

    user_prompt = f"""
Create a complete {duration}-minute YouTube video plan.

Topic: {topic}
Channel name: {channel}
Language: {language_name}
Format: {video_format}
Total duration: {seconds} seconds.
Number of scenes: exactly {shot_count}.
Each scene target: approximately 10 seconds.

Return JSON in this exact structure:
{{
  "shots": [
    {{
      "title": "Scene title",
      "visual": "Detailed visual description",
      "voice": "English narration",
      "voice_hi": "Hindi narration",
      "prompt": "Detailed cinematic video generation prompt"
    }}
  ]
}}

Rules:
- Return exactly {shot_count} scenes.
- Give each scene a different purpose.
- Create a beginning, middle and satisfying ending.
- Make the narration relevant to the topic.
- Include channel name and a natural subscribe reminder in the ending.
- Video prompts should specify {video_format}, cinematic realistic visuals,
  camera movement, lighting and scene continuity.
- Do not claim a finished video file has been rendered.
"""

    try:
        answer = openai_request(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=16000
        )

        result = extract_json(answer)
        shots = result.get("shots", [])

        if not isinstance(shots, list) or len(shots) != shot_count:
            raise ValueError(
                "AI returned an incorrect number of scenes. Please try again."
            )

        cleaned_shots = []

        for index, shot in enumerate(shots, start=1):
            if not isinstance(shot, dict):
                raise ValueError("Invalid scene returned by AI.")

            voice = clean_text(shot.get("voice"))
            voice_hi = clean_text(shot.get("voice_hi"))
            visual = clean_text(shot.get("visual"))
            prompt = clean_text(shot.get("prompt"))
            title = clean_text(shot.get("title"))

            if not voice or not voice_hi or not visual or not prompt:
                raise ValueError("AI returned an incomplete scene.")

            cleaned_shots.append({
                "title": title or "Scene " + str(index),
                "duration": "Approximately 10 Seconds",
                "visual": visual,
                "voice": voice,
                "voice_hi": voice_hi,
                "prompt": prompt
            })

        return jsonify({
            "success": True,
            "topic": topic,
            "total_duration": duration + " Minutes",
            "total_seconds": seconds,
            "shots": cleaned_shots,
            "video_rendered": False,
            "message": "Script and video prompts are ready."
        })

    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    except Exception:
        app.logger.exception("Script generation failed")
        return jsonify({
            "error": "AI script generation failed. Please try again."
        }), 500


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}

    message = clean_text(data.get("message"))
    topic = clean_text(data.get("topic"))
    duration = clean_text(data.get("duration") or "1")
    language = clean_text(data.get("language") or "hi")

    if not message:
        return jsonify({"error": "Please enter a message."}), 400

    if len(message) > 3000:
        return jsonify({"error": "Message is too long."}), 400

    try:
        answer = openai_request([
            {
                "role": "system",
                "content": (
                    "You are the helpful AI Assistant inside YouTube AI Studio. "
                    "Help with video ideas, scripts, scenes, titles, descriptions, "
                    "voiceovers and creator workflows. Be clear and practical. "
                    "Do not claim that you have generated an actual video file."
                )
            },
            {
                "role": "user",
                "content": (
                    "Current topic: " + topic +
                    ". Duration: " + duration +
                    " minutes. Language: " + language +
                    ". User message: " + message
                )
            }
        ], max_tokens=2000)

        return jsonify({"success": True, "reply": answer})

    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    except Exception:
        app.logger.exception("Chat failed")
        return jsonify({"error": "AI chat failed. Please try again."}), 500


@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}

    try:
        text = validate_script(data.get("text"))
        voice_key = validate_voice(data)

        audio_data = create_audio(text, VOICES[voice_key])

        return send_file(
            io.BytesIO(audio_data),
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="YouTube_Voice.mp3"
        )

    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    except Exception:
        app.logger.exception("Voice generation failed")
        return jsonify({"error": "Voice generation failed."}), 500


@app.route("/generate_combined_voice", methods=["POST"])
def generate_combined_voice():
    data = request.get_json(silent=True) or {}

    try:
        texts = data.get("texts")
        voice_key = validate_voice(data)

        if not isinstance(texts, list) or not texts or len(texts) > 60:
            raise ValueError("Invalid scene list.")

        cleaned = [validate_script(t) for t in texts]
        combined = " ".join(cleaned)

        if len(combined) > 20000:
            raise ValueError("Combined script is too long.")

        audio_data = create_audio(combined, VOICES[voice_key])

        return send_file(
            io.BytesIO(audio_data),
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="Complete_Voice.mp3"
        )

    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    except Exception:
        app.logger.exception("Combined voice failed")
        return jsonify({"error": "Combined voice generation failed."}), 500


@app.route("/generate_all_voice", methods=["POST"])
def generate_all_voice():
    data = request.get_json(silent=True) or {}

    try:
        texts = data.get("texts")
        voice_key = validate_voice(data)

        if not isinstance(texts, list) or not texts or len(texts) > 60:
            raise ValueError("Invalid scene list.")

        cleaned = [validate_script(t) for t in texts]

        zip_buffer = io.BytesIO()

        with zipfile.ZipFile(
            zip_buffer, "w", zipfile.ZIP_DEFLATED
        ) as archive:

            for index, script in enumerate(cleaned, start=1):
                audio_data = create_audio(script, VOICES[voice_key])
                archive.writestr(
                    "Shot_" + str(index) + ".mp3",
                    audio_data
                )

        zip_buffer.seek(0)

        return send_file(
            zip_buffer,
            mimetype="application/zip",
            as_attachment=True,
            download_name="YouTube_AI_Studio_MP3.zip"
        )

    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    except Exception:
        app.logger.exception("ZIP generation failed")
        return jsonify({"error": "Could not create MP3 ZIP."}), 500


@app.route("/health")
def health():
    return jsonify({
        "status": "online",
        "app": "YouTube AI Studio",
        "ai_assistant": bool(OPENAI_API_KEY),
        "script_generation": bool(OPENAI_API_KEY),
        "voice_generation": "enabled",
        "individual_mp3": "enabled",
        "combined_mp3": "enabled",
        "zip_download": "enabled",
        "supported_durations": list(DURATIONS.keys()),
        "supported_voices": list(VOICES.keys()),
        "actual_video_rendering": "not configured"
    })


@app.errorhandler(413)
def file_too_large(error):
    return jsonify({"error": "Request is too large."}), 413


@app.errorhandler(404)
def not_found(error):
    return jsonify({"error": "Page not found."}), 404


@app.errorhandler(500)
def internal_error(error):
    return jsonify({"error": "Internal server error."}), 500


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000)),
        debug=False
    )
