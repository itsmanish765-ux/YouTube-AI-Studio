
import os
import io
import re
import json
import uuid
import zipfile
import asyncio
import logging

from flask import (
    Flask, request, jsonify, render_template_string,
    send_file
)
import edge_tts

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# ---------------- CONFIGURATION ----------------

VOICES = {
    "hi_male": "hi-IN-MadhurNeural",
    "hi_female": "hi-IN-SwaraNeural",
    "en_male": "en-US-GuyNeural",
    "en_female": "en-US-JennyNeural"
}

DURATIONS = {
    "1": 6,
    "3": 18,
    "5": 30,
    "10": 60
}

# ---------------- FREE SCRIPT GENERATOR ----------------

def clean_text(value):
    value = str(value or "").strip()
    value = re.sub(r"\s+", " ", value)
    return value[:5000]


def make_scenes(channel, topic, duration, language, video_format):
    count = DURATIONS.get(str(duration), 6)

    if language == "English":
        templates = [
            ("Opening", "Begin with a beautiful establishing shot of the location.",
             "Welcome to our channel. Today we are exploring {topic}."),
            ("Introduction", "Show the surroundings with a smooth camera movement.",
             "Every place has a story, and today we are discovering this special story."),
            ("Main Story", "Show the main subject in a cinematic close-up.",
             "Look closely at the details. They make this story meaningful."),
            ("Daily Life", "Show natural daily activities and people in the environment.",
             "These simple moments bring life and warmth to the story."),
            ("Beautiful View", "Capture a wide cinematic view with natural light.",
             "The beauty of this place is something worth remembering."),
            ("Ending", "Finish with a slow cinematic shot and a gentle fade out.",
             "Thank you for watching. Like, share and subscribe to {channel}.")
        ]
    else:
        templates = [
            ("शानदार शुरुआत", "सुबह के खूबसूरत नज़ारे के साथ वीडियो की शुरुआत करें।",
             "नमस्कार दोस्तों! स्वागत है आपका हमारे चैनल {channel} पर। आज हम देखेंगे {topic}।"),
            ("पहचान", "कैमरा धीरे-धीरे पूरे स्थान का नज़ारा दिखाए।",
             "हर जगह की अपनी एक कहानी होती है और आज हम उसी कहानी को जानेंगे।"),
            ("मुख्य कहानी", "मुख्य विषय का सुंदर और सिनेमैटिक क्लोज़अप दिखाएँ।",
             "इस कहानी का हर छोटा पल अपने अंदर एक खास एहसास समेटे हुए है।"),
            ("रोज़मर्रा की ज़िंदगी", "लोगों और आसपास की गतिविधियों के प्राकृतिक दृश्य दिखाएँ।",
             "छोटी-छोटी खुशियाँ ही हमारी ज़िंदगी को खूबसूरत बनाती हैं।"),
            ("खूबसूरत नज़ारा", "वाइड एंगल में प्राकृतिक रोशनी और सुंदर दृश्य दिखाएँ।",
             "इस खूबसूरती को देखकर मन खुश हो जाता है।"),
            ("समापन", "धीमे कैमरा मूवमेंट के साथ वीडियो समाप्त करें।",
             "अगर आपको यह वीडियो पसंद आया तो लाइक करें, शेयर करें और चैनल {channel} को सब्सक्राइब करें।")
        ]

    extra_lines_hi = [
        "यह नज़ारा सचमुच बहुत सुंदर है।",
        "यहाँ का वातावरण मन को सुकून देता है।",
        "हर तरफ एक अलग ही खूबसूरती दिखाई देती है।",
        "ऐसे पल हमेशा याद रहते हैं।",
        "यही इस कहानी की सबसे खास बात है।"
    ]

    extra_lines_en = [
        "This moment makes the experience special.",
        "There is beauty in every little detail.",
        "The atmosphere feels calm and welcoming.",
        "These are moments worth remembering.",
        "This is what makes the story unique."
    ]

    shots = []

    for i in range(count):
        name, visual, narration = templates[i % len(templates)]

        if i >= len(templates):
            if language == "English":
                narration = extra_lines_en[i % len(extra_lines_en)]
            else:
                narration = extra_lines_hi[i % len(extra_lines_hi)]

        narration = narration.format(
            channel=channel,
            topic=topic
        )

        if language == "English":
            prompt = (
                f"Cinematic realistic video, {visual} "
                f"Topic: {topic}. Shot {i + 1}. "
                f"Format: {video_format}. Natural lighting, smooth camera movement."
            )
        else:
            prompt = (
                f"सिनेमैटिक रियलिस्टिक वीडियो। {visual} "
                f"विषय: {topic}। सीन नंबर {i + 1}। "
                f"फॉर्मेट: {video_format}। प्राकृतिक रोशनी और स्मूथ कैमरा मूवमेंट।"
            )

        shots.append({
            "number": i + 1,
            "title": name,
            "visual": visual,
            "voice_text": narration,
            "video_prompt": prompt
        })

    return shots


# ---------------- TEXT TO SPEECH ----------------

async def create_audio(text, voice):
    communicate = edge_tts.Communicate(
        text=text,
        voice=voice
    )

    audio = bytearray()

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])

    if not audio:
        raise RuntimeError("Audio could not be generated.")

    return bytes(audio)


def get_voice(language, gender):
    if language == "English":
        return VOICES["en_female"] if gender == "Female" else VOICES["en_male"]

    return VOICES["hi_female"] if gender == "Female" else VOICES["hi_male"]


def run_audio(text, voice):
    return asyncio.run(create_audio(text, voice))


# ---------------- MAIN WEBSITE ----------------

HTML = r"""
<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>

<style>
* { box-sizing: border-box; }

body {
    margin: 0;
    padding: 14px;
    background: #101827;
    color: white;
    font-family: Arial, sans-serif;
}

.container {
    max-width: 850px;
    margin: auto;
}

header {
    text-align: center;
    padding: 15px 5px;
}

h1 { color: #60a5fa; margin-bottom: 5px; }

.subtitle { color: #cbd5e1; }

.card {
    background: #1e293b;
    padding: 17px;
    border-radius: 14px;
    margin: 15px 0;
    border: 1px solid #334155;
}

h2 { color: #93c5fd; font-size: 20px; }

label {
    display: block;
    margin: 12px 0 6px;
    font-weight: bold;
}

input, select, textarea {
    width: 100%;
    padding: 12px;
    border-radius: 8px;
    border: 1px solid #475569;
    background: #0f172a;
    color: white;
    font-size: 15px;
}

textarea { min-height: 90px; resize: vertical; }

button {
    width: 100%;
    padding: 13px;
    border: 0;
    border-radius: 9px;
    margin-top: 12px;
    font-size: 15px;
    font-weight: bold;
    color: white;
    background: #2563eb;
    cursor: pointer;
}

button:disabled { opacity: .55; }

.green { background: #059669; }
.purple { background: #7c3aed; }
.orange { background: #ea580c; }

.shot {
    background: #0f172a;
    border: 1px solid #475569;
    padding: 13px;
    margin: 12px 0;
    border-radius: 10px;
}

.shot h3 { color: #fbbf24; }

.small { color: #cbd5e1; font-size: 13px; }

#status, #chatReply {
    white-space: pre-wrap;
    line-height: 1.6;
    margin-top: 12px;
}

footer {
    text-align: center;
    color: #94a3b8;
    padding: 20px 5px;
}
</style>
</head>

<body>
<div class="container">

<header>
<h1>🎬 YouTube AI Studio</h1>
<div class="subtitle">Complete AI Video & Voice Studio</div>
</header>

<section class="card">
<h2>✨ AI Video Automation</h2>

<label>Channel Name</label>
<input id="channel" placeholder="Enter your channel name">

<label>Video Topic</label>
<textarea id="topic" placeholder="Enter your video topic"></textarea>

<label>Video Duration</label>
<select id="duration">
<option value="1">1 Minute</option>
<option value="3">3 Minutes</option>
<option value="5">5 Minutes</option>
<option value="10">10 Minutes</option>
</select>

<label>Language</label>
<select id="language">
<option>Hindi</option>
<option>English</option>
</select>

<label>Voice</label>
<select id="gender">
<option>Male</option>
<option>Female</option>
</select>

<label>Video Format</label>
<select id="format">
<option value="Vertical 9:16">Vertical 9:16</option>
<option value="Landscape 16:9">Landscape 16:9</option>
</select>

<button onclick="generate()">🚀 Generate Complete AI Script & Scenes</button>
<button class="orange" onclick="nextVideo()">🎬 Next Video</button>

<div id="status"></div>
</section>

<section class="card">
<h2>🤖 ChatGPT Style AI Assistant</h2>
<textarea id="chatMessage" placeholder="अपना सवाल लिखें..."></textarea>
<button class="purple" onclick="sendChat()">💬 Send Message to AI</button>
<div id="chatReply"></div>
</section>

<section class="card">
<h2>🎙️ MP3 Voice Studio</h2>
<button class="green" onclick="generateAll()">🎵 Generate All Scene MP3</button>
<button class="purple" onclick="generateComplete()">🎧 Generate Complete Voice MP3</button>
<button class="orange" onclick="downloadZip()">📦 Download All MP3 ZIP</button>
<div id="audioStatus"></div>
</section>

<section class="card">
<h2>📋 Generated Video Scenes</h2>
<div id="results">अभी कोई वीडियो प्लान नहीं बना है।</div>
</section>

<footer>YouTube AI Studio | Free Template Creator</footer>

</div>

<script>
let currentShots = [];
let currentIndex = 0;

async function postData(url, data) {
    const response = await fetch(url, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(data)
    });

    const result = await response.json();

    if (!response.ok) {
        throw new Error(result.error || "Request failed");
    }

    return result;
}

function settings() {
    return {
        channel: document.getElementById("channel").value.trim(),
        topic: document.getElementById("topic").value.trim(),
        duration: document.getElementById("duration").value,
        language: document.getElementById("language").value,
        gender: document.getElementById("gender").value,
        format: document.getElementById("format").value
    };
}

async function generate() {
    const data = settings();

    if (!data.channel || !data.topic) {
        alert("Channel Name और Video Topic लिखें।");
        return;
    }

    const status = document.getElementById("status");
    status.textContent = "स्क्रिप्ट और सीन तैयार हो रहे हैं...";

    try {
        const result = await postData("/generate", data);
        currentShots = result.shots;
        currentIndex = 0;
        showShots();

        status.textContent =
            "सफल! " + currentShots.length + " सीन तैयार हैं।";
    } catch (error) {
        status.textContent = "Error: " + error.message;
    }
}

function showShots() {
    const box = document.getElementById("results");
    box.innerHTML = "";

    currentShots.forEach((shot, index) => {
        const div = document.createElement("div");
        div.className = "shot";

        const title = document.createElement("h3");
        title.textContent = "Scene " + shot.number + ": " + shot.title;
        div.appendChild(title);

        const visual = document.createElement("p");
        visual.textContent = "Visual: " + shot.visual;
        div.appendChild(visual);

        const narration = document.createElement("p");
        narration.textContent = "Voice Over: " + shot.voice_text;
        div.appendChild(narration);

        const prompt = document.createElement("p");
        prompt.className = "small";
        prompt.textContent = "Video Prompt: " + shot.video_prompt;
        div.appendChild(prompt);

        const button = document.createElement("button");
        button.textContent = "🎙️ Generate Scene " + shot.number + " MP3";
        button.onclick = () => generateOne(index);
        div.appendChild(button);

        box.appendChild(div);
    });
}

async function nextVideo() {
    currentIndex++;

    if (currentIndex >= currentShots.length) {
        alert("सभी तैयार सीन दिखाए जा चुके हैं।");
        return;
    }

    alert("अगले सीन नंबर " + currentShots[currentIndex].number +
          " के लिए तैयार हैं।");
}

async function sendChat() {
    const message = document.getElementById("chatMessage").value.trim();
    const reply = document.getElementById("chatReply");

    if (!message) {
        alert("पहले अपना सवाल लिखें।");
        return;
    }

    reply.textContent = "जवाब तैयार हो रहा है...";

    try {
        const result = await postData("/chat", {message: message});
        reply.textContent = result.reply;
    } catch (error) {
        reply.textContent = "Error: " + error.message;
    }
}

async function playAudio(url) {
    const audio = new Audio(url);
    await audio.play();
}

async function generateOne(index) {
    const shot = currentShots[index];
    const data = settings();

    document.getElementById("audioStatus").textContent =
        "Scene " + shot.number + " की MP3 बन रही है...";

    try {
        const response = await fetch("/generate_voice", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                text: shot.voice_text,
                language: data.language,
                gender: data.gender
            })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || "Audio error");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "scene_" + shot.number + ".mp3";
        a.click();

        document.getElementById("audioStatus").textContent =
            "Scene " + shot.number + " MP3 तैयार है।";
    } catch (error) {
        document.getElementById("audioStatus").textContent =
            "Error: " + error.message;
    }
}

async function generateAll() {
    if (!currentShots.length) {
        alert("पहले स्क्रिप्ट और सीन जनरेट करें।");
        return;
    }

    const data = settings();
    const status = document.getElementById("audioStatus");
    status.textContent = "सभी Scene MP3 तैयार हो रही हैं...";

    try {
        const result = await postData("/generate_all_voice", {
            shots: currentShots,
            language: data.language,
            gender: data.gender
        });

        status.textContent = result.message;
    } catch (error) {
        status.textContent = "Error: " + error.message;
    }
}

async function generateComplete() {
    if (!currentShots.length) {
        alert("पहले स्क्रिप्ट और सीन जनरेट करें।");
        return;
    }

    const data = settings();
    const text = currentShots.map(s => s.voice_text).join(" ");

    document.getElementById("audioStatus").textContent =
        "पूरी Voice MP3 तैयार हो रही है...";

    try {
        const response = await fetch("/generate_combined_voice", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                text: text,
                language: data.language,
                gender: data.gender
            })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || "Audio error");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "complete_voice.mp3";
        a.click();

        document.getElementById("audioStatus").textContent =
            "पूरी Voice MP3 तैयार है।";
    } catch (error) {
        document.getElementById("audioStatus").textContent =
            "Error: " + error.message;
    }
}

async function downloadZip() {
    if (!currentShots.length) {
        alert("पहले स्क्रिप्ट और सीन जनरेट करें।");
        return;
    }

    const data = settings();
    document.getElementById("audioStatus").textContent =
        "ZIP फाइल तैयार हो रही है...";

    try {
        const response = await fetch("/download_zip", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                shots: currentShots,
                language: data.language,
                gender: data.gender
            })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || "ZIP error");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "youtube_scene_audio.zip";
        a.click();

        document.getElementById("audioStatus").textContent =
            "ZIP फाइल डाउनलोड हो गई।";
    } catch (error) {
        document.getElementById("audioStatus").textContent =
            "Error: " + error.message;
    }
}
</script>
</body>
</html>
"""


# ---------------- ROUTES ----------------

@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "app": "YouTube AI Studio",
        "mode": "free-template"
    })


@app.route("/generate", methods=["POST"])
def generate():
    try:
        data = request.get_json(silent=True) or {}

        channel = clean_text(data.get("channel"))
        topic = clean_text(data.get("topic"))
        duration = str(data.get("duration", "1"))
        language = data.get("language", "Hindi")
        video_format = data.get("format", "Vertical 9:16")

        if not channel or not topic:
            return jsonify({"error": "Channel Name और Topic जरूरी हैं।"}), 400

        if duration not in DURATIONS:
            return jsonify({"error": "Invalid video duration."}), 400

        if language not in ["Hindi", "English"]:
            return jsonify({"error": "Invalid language."}), 400

        if video_format not in ["Vertical 9:16", "Landscape 16:9"]:
            video_format = "Vertical 9:16"

        shots = make_scenes(
            channel, topic, duration, language, video_format
        )

        return jsonify({
            "success": True,
            "count": len(shots),
            "shots": shots,
            "message": "Video plan generated without paid AI API."
        })

    except Exception:
        logging.exception("Script generation error")
        return jsonify({"error": "Script generation failed."}), 500


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    message = clean_text(data.get("message"))

    if not message:
        return jsonify({"error": "Please enter a message."}), 400

    lower = message.lower()

    if any(word in lower for word in ["script", "स्क्रिप्ट", "कहानी", "story"]):
        reply = (
            "मैं फ्री टेम्पलेट आधारित सहायक हूँ। "
            "वीडियो बनाने के लिए ऊपर Channel Name और Video Topic भरें, "
            "फिर Generate Complete AI Script & Scenes दबाएँ।"
        )
    elif any(word in lower for word in ["mp3", "voice", "आवाज", "ऑडियो"]):
        reply = (
            "पहले वीडियो के सीन तैयार करें। फिर हर सीन की अलग MP3, "
            "पूरी Voice MP3 या सभी MP3 की ZIP बना सकते हैं।"
        )
    elif any(word in lower for word in ["youtube", "यूट्यूब", "channel", "चैनल"]):
        reply = (
            "अपने चैनल के लिए एक अच्छा Topic चुनें, "
            "वीडियो की भाषा और आवाज़ चुनें और Generate बटन दबाएँ। "
            "वीडियो अपलोड करने से पहले उसे खुद जाँचें।"
        )
    else:
        reply = (
            "मैं अभी बिना बाहरी AI API के चलने वाला सामान्य सहायक हूँ। "
            "मैं तुम्हें Script Generator और MP3 फीचर इस्तेमाल करने में मदद कर सकता हूँ। "
            "अपना वीडियो Topic ऊपर भरकर Generate दबाएँ।"
        )

    return jsonify({"success": True, "reply": reply})


@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    try:
        data = request.get_json(silent=True) or {}
        text = clean_text(data.get("text"))
        language = data.get("language", "Hindi")
        gender = data.get("gender", "Male")

        if not text:
            return jsonify({"error": "Voice text is required."}), 400

        if len(text) > 5000:
            return jsonify({"error": "Text is too long. Maximum 5000 characters."}), 400

        voice = get_voice(language, gender)
        audio = run_audio(text, voice)

        return send_file(
            io.BytesIO(audio),
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="scene_voice.mp3"
        )

    except Exception:
        logging.exception("Voice generation error")
        return jsonify({
            "error": "MP3 नहीं बन पाई। इंटरनेट कनेक्शन जाँचें और फिर कोशिश करें।"
        }), 500


@app.route("/generate_combined_voice", methods=["POST"])
def generate_combined_voice():
    try:
        data = request.get_json(silent=True) or {}
        text = clean_text(data.get("text"))
        language = data.get("language", "Hindi")
        gender = data.get("gender", "Male")

        if not text:
            return jsonify({"error": "Voice text is required."}), 400

        if len(text) > 20000:
            return jsonify({"error": "Combined text is too long."}), 400

        audio = run_audio(text, get_voice(language, gender))

        return send_file(
            io.BytesIO(audio),
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="complete_voice.mp3"
        )

    except Exception:
        logging.exception("Complete voice error")
        return jsonify({"error": "Complete MP3 generation failed."}), 500


@app.route("/generate_all_voice", methods=["POST"])
def generate_all_voice():
    try:
        data = request.get_json(silent=True) or {}
        shots = data.get("shots", [])
        language = data.get("language", "Hindi")
        gender = data.get("gender", "Male")

        if not shots or len(shots) > 60:
            return jsonify({"error": "Please generate 1 to 60 scenes first."}), 400

        voice = get_voice(language, gender)
        completed = 0

        for shot in shots:
            text = clean_text(shot.get("voice_text"))
            if text:
                run_audio(text, voice)
                completed += 1

        return jsonify({
            "success": True,
            "message": str(completed) + " Scene MP3 सफलतापूर्वक तैयार और जाँच ली गईं। ZIP डाउनलोड करने के लिए Download All MP3 ZIP दबाएँ।"
        })

    except Exception:
        logging.exception("All voice test error")
        return jsonify({"error": "All scene audio generation failed."}), 500


@app.route("/download_zip", methods=["POST"])
def download_zip():
    try:
        data = request.get_json(silent=True) or {}
        shots = data.get("shots", [])
        language = data.get("language", "Hindi")
        gender = data.get("gender", "Male")

        if not shots or len(shots) > 60:
            return jsonify({"error": "Please generate scenes first."}), 400

        voice = get_voice(language, gender)
        zip_buffer = io.BytesIO()

        with zipfile.ZipFile(
            zip_buffer, "w", zipfile.ZIP_DEFLATED
        ) as archive:
            for shot in shots:
                text = clean_text(shot.get("voice_text"))
                if not text:
                    continue

                audio = run_audio(text, voice)
                number = shot.get("number", 1)
                archive.writestr(
                    f"scene_{number}.mp3",
                    audio
                )

        zip_buffer.seek(0)

        return send_file(
            zip_buffer,
            mimetype="application/zip",
            as_attachment=True,
            download_name="youtube_scene_audio.zip"
        )

    except Exception:
        logging.exception("ZIP generation error")
        return jsonify({"error": "ZIP generation failed. Please try again."}), 500


# ---------------- START SERVER ----------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
