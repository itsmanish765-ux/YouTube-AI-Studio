
from flask import Flask, request, jsonify, render_template_string, send_file
import re
import io
import asyncio
import zipfile
import edge_tts

app = Flask(__name__)

VOICES = {
    "hi_male": "hi-IN-MadhurNeural",
    "hi_female": "hi-IN-SwaraNeural",
    "en_male": "en-US-GuyNeural",
    "en_female": "en-US-JennyNeural"
}

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>

<style>
* { box-sizing: border-box; }

body {
    font-family: Arial, sans-serif;
    background: #0f172a;
    color: white;
    padding: 12px;
    margin: 0;
}

.card {
    background: #1e293b;
    padding: 18px;
    border-radius: 16px;
    max-width: 750px;
    margin: 15px auto;
}

h1 {
    color: #fb7185;
    text-align: center;
    font-size: 26px;
}

h2 { color: #38bdf8; }

.subtitle {
    text-align: center;
    color: #cbd5e1;
}

input, select, button {
    width: 100%;
    padding: 13px;
    margin: 8px 0;
    border: none;
    border-radius: 9px;
    font-size: 15px;
}

input, select {
    background: #f8fafc;
    color: #111827;
}

button {
    background: #e11d48;
    color: white;
    font-weight: bold;
    cursor: pointer;
}

button:disabled {
    opacity: 0.6;
    cursor: wait;
}

.copy-btn { background: #0284c7; }
.voice-btn { background: #7c3aed; }
.download-btn { background: #059669; }
.all-btn { background: #ea580c; }

.shot {
    background: #334155;
    padding: 15px;
    border-radius: 12px;
    margin: 15px 0;
    line-height: 1.6;
    overflow-wrap: anywhere;
}

.shot h2 { color: #7dd3fc; }

.tag {
    color: #fbbf24;
    font-weight: bold;
}

.info {
    background: #0f172a;
    padding: 12px;
    border-radius: 9px;
    margin: 12px 0;
}

#error { color: #fca5a5; }

audio {
    width: 100%;
    margin-top: 10px;
}

.footer {
    text-align: center;
    color: #94a3b8;
    font-size: 13px;
    margin-top: 20px;
}

label {
    display: block;
    color: #cbd5e1;
    margin-top: 12px;
}

@media(max-width:480px) {
    .card { padding: 14px; }
    h1 { font-size: 23px; }
}
</style>
</head>

<body>
<div class="card">

<h1>🎬 YouTube AI Studio</h1>
<p class="subtitle">Complete AI Video & Voice Studio</p>

<h2>⚙️ Video Settings</h2>

<div class="info">
<p>🎥 Duration: 60 Seconds</p>
<p>🎞️ Shots: 6 × 10 Seconds</p>
<p>🎙️ Voice-over: Hindi & English</p>
<p>📱 Format: Vertical 9:16</p>
<p>✨ Quality: Cinematic 4K</p>
</div>

<input id="topic" maxlength="250"
placeholder="Enter your video topic...">

<button id="generateBtn" onclick="generate()">
🚀 Generate 6 Video Shots
</button>

<h2>🎙️ MP3 Voice Settings</h2>

<label>Choose Language</label>
<select id="language" onchange="updateVoiceText()">
<option value="en">English</option>
<option value="hi">Hindi</option>
</select>

<label>Choose Voice</label>
<select id="gender">
<option value="male">Male Voice</option>
<option value="female">Female Voice</option>
</select>

<button class="all-btn" id="allBtn"
onclick="generateAll()" disabled>
🎵 Generate All 6 MP3 (ZIP)
</button>

<p id="error"></p>
<div id="result"></div>

<div class="footer">
YouTube AI Studio | Video & MP3 Creator
</div>

</div>

<script>
let currentShots = [];

function addText(parent, tag, text, className) {
    const el = document.createElement(tag);
    el.textContent = text;
    if (className) el.className = className;
    parent.appendChild(el);
    return el;
}

function getVoiceKey() {
    const language = document.getElementById("language").value;
    const gender = document.getElementById("gender").value;
    return language + "_" + gender;
}

function getVoiceText(shot) {
    return document.getElementById("language").value === "hi"
        ? shot.voice_hi
        : shot.voice;
}

function updateVoiceText() {
    document.querySelectorAll(".voice-text").forEach((el, index) => {
        if (currentShots[index]) {
            el.textContent = getVoiceText(currentShots[index]);
        }
    });
}

async function copyText(text, button, original) {
    try {
        await navigator.clipboard.writeText(text);
        button.textContent = "✅ Copied!";
    } catch (e) {
        button.textContent = "Copy unavailable";
    }

    setTimeout(() => {
        button.textContent = original;
    }, 1800);
}

async function generate() {
    const topic = document.getElementById("topic").value.trim();
    const result = document.getElementById("result");
    const errorBox = document.getElementById("error");
    const button = document.getElementById("generateBtn");

    errorBox.textContent = "";
    result.innerHTML = "";
    currentShots = [];
    document.getElementById("allBtn").disabled = true;

    if (!topic) {
        errorBox.textContent = "Please enter your video topic.";
        return;
    }

    button.disabled = true;
    button.textContent = "⏳ Creating Video Plan...";

    try {
        const response = await fetch("/generate", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({topic})
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Generation failed.");
        }

        currentShots = data.shots;

        addText(result, "h2", "🎥 Your 60 Second Video Plan");

        data.shots.forEach((shot, index) => {
            const box = document.createElement("div");
            box.className = "shot";

            addText(box, "h2", shot.title);
            addText(box, "p", "⏱️ Duration: " + shot.duration);
            addText(box, "p", "🎬 Visual: " + shot.visual);
            addText(box, "p", "🎙️ Voice-over:");

            const voiceText = addText(
                box, "p", getVoiceText(shot), "voice-text"
            );

            const copyVoice = addText(
                box, "button", "📋 Copy Voice-over Text", "copy-btn"
            );

            copyVoice.addEventListener("click", () => {
                copyText(
                    getVoiceText(shot),
                    copyVoice,
                    "📋 Copy Voice-over Text"
                );
            });

            addText(box, "p", "✨ AI Video Prompt:", "tag");
            addText(box, "p", shot.prompt);

            const copyPrompt = addText(
                box, "button", "📋 Copy AI Video Prompt", "copy-btn"
            );

            copyPrompt.addEventListener("click", () => {
                copyText(
                    shot.prompt, copyPrompt,
                    "📋 Copy AI Video Prompt"
                );
            });

            const mp3Button = addText(
                box, "button", "🎵 Generate Shot " +
                (index + 1) + " MP3", "voice-btn"
            );

            mp3Button.addEventListener("click", () => {
                generateOne(index, mp3Button);
            });

            const audioArea = document.createElement("div");
            audioArea.id = "audio-" + index;
            box.appendChild(audioArea);

            result.appendChild(box);
        });

        addText(result, "h2", "✅ Total Duration: 60 Seconds");

        document.getElementById("allBtn").disabled = false;

    } catch (error) {
        errorBox.textContent = error.message;
    } finally {
        button.disabled = false;
        button.textContent = "🚀 Generate 6 Video Shots";
    }
}

async function generateOne(index, button) {
    const shot = currentShots[index];
    const text = getVoiceText(shot);
    const errorBox = document.getElementById("error");

    if (!text) {
        errorBox.textContent = "Voice-over text is missing.";
        return;
    }

    button.disabled = true;
    button.textContent = "⏳ Creating MP3...";

    try {
        const response = await fetch("/generate_voice", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                text: text,
                voice: getVoiceKey()
            })
        });

        if (!response.ok) {
            const data = await response.json();
            throw new Error(data.error || "MP3 generation failed.");
        }

        const blob = await response.blob();
        showAudio(blob, index);

        button.textContent = "✅ MP3 Ready";

    } catch (error) {
        errorBox.textContent = error.message;
        button.textContent = "❌ Try Again";
    } finally {
        button.disabled = false;
    }
}

function showAudio(blob, index) {
    const url = URL.createObjectURL(blob);
    const area = document.getElementById("audio-" + index);
    area.innerHTML = "";

    const audio = document.createElement("audio");
    audio.controls = true;
    audio.src = url;
    area.appendChild(audio);

    const download = document.createElement("a");
    download.href = url;
    download.download = "Shot_" + (index + 1) + ".mp3";
    download.textContent = "⬇️ Download Shot " + (index + 1) + " MP3";
    download.style.display = "block";
    download.style.color = "#86efac";
    download.style.marginTop = "12px";
    area.appendChild(download);
}

async function generateAll() {
    const button = document.getElementById("allBtn");
    const errorBox = document.getElementById("error");

    if (currentShots.length !== 6) return;

    button.disabled = true;
    button.textContent = "⏳ Creating 6 MP3 Files...";

    try {
        const texts = currentShots.map(shot => getVoiceText(shot));

        const response = await fetch("/generate_all_voice", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                texts: texts,
                voice: getVoiceKey()
            })
        });

        if (!response.ok) {
            const data = await response.json();
            throw new Error(data.error || "MP3 ZIP failed.");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);

        const link = document.createElement("a");
        link.href = url;
        link.download = "YouTube_AI_Studio_6_MP3.zip";
        link.click();

        button.textContent = "✅ All 6 MP3 Downloaded";

        setTimeout(() => URL.revokeObjectURL(url), 60000);

    } catch (error) {
        errorBox.textContent = error.message;
        button.textContent = "❌ Try Again";
    } finally {
        button.disabled = false;
        if (button.textContent !== "❌ Try Again") {
            setTimeout(() => {
                button.textContent = "🎵 Generate All 6 MP3 (ZIP)";
            }, 2500);
        }
    }
}
</script>
</body>
</html>
"""


def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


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

    if not topic:
        return jsonify({"error": "Please enter a video topic."}), 400

    if len(topic) > 250:
        return jsonify({
            "error": "Topic must be under 250 characters."
        }), 400

    scenes = [
        {
            "title": "Shot 1 - Cinematic Opening",
            "visual": "A beautiful wide establishing shot of " + topic +
                      ". Show the environment and atmosphere.",
            "voice": "Every great story begins with a beautiful moment. "
                     "Welcome to an unforgettable journey through " + topic + ".",
            "voice_hi": "हर खूबसूरत कहानी की शुरुआत एक खास पल से होती है। "
                        + topic + " के इस यादगार सफर में आपका स्वागत है।",
            "camera": "Slow aerial drone movement towards the main subject."
        },
        {
            "title": "Shot 2 - Beautiful Details",
            "visual": "Show close-up details, natural surroundings and "
                      "interesting elements connected with " + topic + ".",
            "voice": "Look closely, and you will discover details that "
                     "make this story truly special.",
            "voice_hi": "ध्यान से देखिए, यहाँ की छोटी-छोटी चीजें "
                        "इस कहानी को बेहद खास बनाती हैं।",
            "camera": "Smooth tracking shots and cinematic close-ups."
        },
        {
            "title": "Shot 3 - Main Story",
            "visual": "Show the main activities, people and important "
                      "moments connected with " + topic + ".",
            "voice": "This is where the real story comes alive, "
                     "with meaningful moments and unforgettable experiences.",
            "voice_hi": "यहीं से असली कहानी शुरू होती है, "
                        "खास पलों और यादगार अनुभवों के साथ।",
            "camera": "Medium shots and natural camera tracking."
        },
        {
            "title": "Shot 4 - Hard Work and Action",
            "visual": "Show dedication, hard work and meaningful action "
                      "related to " + topic + ".",
            "voice": "Behind every beautiful achievement, there is "
                     "dedication, patience and hard work.",
            "voice_hi": "हर खूबसूरत उपलब्धि के पीछे मेहनत, "
                        "लगन और धैर्य की एक कहानी होती है।",
            "camera": "Cinematic side tracking and detailed action shots."
        },
        {
            "title": "Shot 5 - Emotional Golden Moment",
            "visual": "Create an emotional scene about " + topic +
                      " with warm golden-hour lighting.",
            "voice": "Some moments cannot be explained in words. "
                     "They become beautiful memories forever.",
            "voice_hi": "कुछ पल ऐसे होते हैं जिन्हें शब्दों में "
                        "बयान नहीं किया जा सकता। वे हमेशा याद रहते हैं।",
            "camera": "Slow cinematic push-in and warm lighting."
        },
        {
            "title": "Shot 6 - Grand Cinematic Ending",
            "visual": "Create a stunning final wide shot of " + topic +
                      " with a memorable cinematic composition.",
            "voice": "Every journey has a story, and every story "
                     "leaves behind a beautiful memory.",
            "voice_hi": "हर सफर की अपनी एक कहानी होती है, "
                        "और हर कहानी एक खूबसूरत याद छोड़ जाती है।",
            "camera": "Smooth drone pull-back and cinematic fade-out."
        }
    ]

    shots = []

    for scene in scenes:
        prompt = (
            "Create a professional ultra-realistic cinematic 4K video. "
            "Aspect ratio 9:16 vertical. Duration exactly 10 seconds. "
            "Main subject: " + topic + ". "
            "Scene description: " + scene["visual"] + " "
            "Camera direction: " + scene["camera"] + " "
            "Lighting: realistic natural cinematic lighting. "
            "Use detailed textures, realistic movement, natural colors "
            "and professional composition. Avoid distorted objects."
        )

        shots.append({
            "title": scene["title"],
            "duration": "10 Seconds",
            "visual": scene["visual"],
            "voice": scene["voice"],
            "voice_hi": scene["voice_hi"],
            "prompt": prompt
        })

    return jsonify({
        "success": True,
        "topic": topic,
        "total_duration": "60 Seconds",
        "format": "Vertical 9:16",
        "quality": "Cinematic 4K",
        "shots": shots
    })


@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}

    text = clean_text(data.get("text"))
    voice_key = str(data.get("voice") or "en_male").strip()

    if not text:
        return jsonify({
            "error": "Please enter a voice-over script."
        }), 400

    if len(text) > 5000:
        return jsonify({
            "error": "Script is too long. Maximum 5000 characters."
        }), 400

    if voice_key not in VOICES:
        return jsonify({
            "error": "Selected voice is not supported."
        }), 400

    try:
        audio_data = create_audio(text, VOICES[voice_key])

        return send_file(
            io.BytesIO(audio_data),
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="YouTube_Voice.mp3"
        )

    except Exception:
        app.logger.exception("Voice generation failed")
        return jsonify({
            "error": "Voice generation failed. Please try again."
        }), 500


@app.route("/generate_all_voice", methods=["POST"])
def generate_all_voice():
    data = request.get_json(silent=True) or {}

    texts = data.get("texts")
    voice_key = str(data.get("voice") or "en_male").strip()

    if not isinstance(texts, list) or len(texts) != 6:
        return jsonify({
            "error": "Exactly 6 voice-over scripts are required."
        }), 400

    if voice_key not in VOICES:
        return jsonify({
            "error": "Selected voice is not supported."
        }), 400

    cleaned = [clean_text(item) for item in texts]

    if any(not item for item in cleaned):
        return jsonify({
            "error": "One or more voice-over scripts are empty."
        }), 400

    if any(len(item) > 5000 for item in cleaned):
        return jsonify({
            "error": "Each script must be under 5000 characters."
        }), 400

    try:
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
            download_name="YouTube_AI_Studio_6_MP3.zip"
        )

    except Exception:
        app.logger.exception("All voice generation failed")
        return jsonify({
            "error": "Could not generate all MP3 files. Please try again."
        }), 500


@app.route("/health")
def health():
    return jsonify({
        "status": "online",
        "app": "YouTube AI Studio",
        "voice_generation": "enabled",
        "supported_voices": list(VOICES.keys())
    })


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=10000,
        debug=False
    )
