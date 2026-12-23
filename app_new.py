
from flask import Flask, request, jsonify, render_template_string, send_file
import asyncio
import io
import edge_tts

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#101827;color:white;font-family:Arial;padding:15px}
.card{max-width:750px;margin:15px auto;background:#1d293b;padding:18px;border-radius:14px}
h1,h2{color:#62d6ff}
input,select,textarea{width:100%;padding:12px;margin:8px 0;border:0;border-radius:8px;font-size:15px}
button{width:100%;padding:14px;margin:8px 0;background:#08a5d5;color:white;border:0;border-radius:9px;font-weight:bold;font-size:16px;cursor:pointer}
button:disabled{opacity:.6;cursor:wait}
.scene{background:#29384d;padding:13px;margin:12px 0;border-radius:10px;overflow-wrap:anywhere}
.small{color:#c4d3e5}
#status{color:#facc15;font-weight:bold;padding:10px}
audio{width:100%;margin-top:12px}
a{color:#62d6ff}
</style>
</head>
<body>

<div class="card">
<h1>YouTube AI Studio</h1>
<p class="small">Complete AI Video Planning & Voice Studio</p>

<h2>1. Video Settings</h2>

<input id="topic" value="A Beautiful Day in an Indian Village" placeholder="Video Topic">

<select id="type">
<option>Shorts (30-60 seconds)</option>
<option>Full Video (8-12 minutes)</option>
</select>

<select id="audience">
<option>USA</option>
<option>UK</option>
<option>Canada</option>
<option>Australia</option>
</select>

<select id="style">
<option>Cinematic Storytelling</option>
<option>Documentary</option>
<option>Emotional</option>
<option>Suspense</option>
</select>

<button type="button" id="planButton" onclick="makePlan()">
Generate Video Plan
</button>

<p id="status">Ready! Enter your topic and generate your plan.</p>
</div>

<div class="card">
<h2>2. Six Scene Video Plan</h2>
<div id="scenes"></div>
<button type="button" onclick="downloadPrompts()">Download All Video Prompts</button>
</div>

<div class="card">
<h2>3. American English AI Voice</h2>
<p>Male Voice | American Accent | Natural Speed</p>

<textarea id="script" rows="8" placeholder="Voice-over script will appear here"></textarea>

<button type="button" id="voiceButton" onclick="makeVoice()">
Generate AI Voice MP3
</button>

<div id="audioResult"></div>
</div>

<div class="card">
<h2>4. YouTube Details</h2>
<textarea id="description" rows="3">Explore the beauty of traditional Indian village life through cinematic storytelling.</textarea>
<p>#VillageLife #Cinematic #Storytelling #YouTubeShorts</p>
<p>Audience Question: Which scene did you enjoy most?</p>
<p>Call to Action: Like, Subscribe and Share!</p>
</div>

<script>
"use strict";

let sceneData = [];

const visuals = [
["MORNING",
"The sun rises over a peaceful Indian village.",
"A new day begins as golden sunlight gently wakes the village."],

["GREEN FIELDS",
"Beautiful green farms stretch toward the horizon.",
"Across the green fields, nature creates a beautiful picture of village life."],

["FARMERS",
"A hardworking farmer works in his fields with a tractor.",
"Every farmer's hard work helps bring food from the land to our tables."],

["VILLAGE LIFE",
"Neighbours share a warm and welcoming moment.",
"In a village, simple moments and friendly neighbours make life special."],

["NATURE",
"Birds fly above trees and peaceful countryside.",
"Listen to the birds and enjoy the calm beauty of the countryside."],

["SUNSET",
"A golden sunset brings a beautiful day to an end.",
"As the sun sets, another beautiful day in the village comes to an end."]
];

function makePlan() {
    const button = document.getElementById("planButton");
    const status = document.getElementById("status");
    const scenes = document.getElementById("scenes");

    try {
        const topic = document.getElementById("topic").value.trim();

        if (!topic) {
            status.innerText = "Please enter a video topic.";
            return;
        }

        button.disabled = true;
        button.innerText = "Generating Video Plan...";
        status.innerText = "Creating your six scenes...";

        const style = document.getElementById("style").value;
        const audience = document.getElementById("audience").value;
        const videoType = document.getElementById("type").value;

        sceneData = visuals.map((s, i) => ({
            title: s[0],
            visual: s[1],
            voice: s[2],
            prompt:
                "Create a video about " + topic + ". " +
                "4K realistic " + style +
                " visuals, vertical 9:16. " +
                s[1] +
                " Smooth cinematic camera movement, natural lighting, " +
                "professional composition, no text, no watermark. " +
                "Target audience: " + audience +
                ". Video format: " + videoType + "."
        }));

        scenes.innerHTML = "";

        sceneData.forEach((s, i) => {
            const box = document.createElement("div");
            box.className = "scene";

            const heading = document.createElement("h3");
            heading.textContent = "SCENE " + (i + 1) + ": " + s.title;
            box.appendChild(heading);

            [
                ["Visual: ", s.visual],
                ["Voice-over: ", s.voice],
                ["AI Video Prompt: ", s.prompt]
            ].forEach(item => {
                const p = document.createElement("p");
                const b = document.createElement("b");
                b.textContent = item[0];
                p.appendChild(b);
                p.appendChild(document.createTextNode(item[1]));
                box.appendChild(p);
            });

            scenes.appendChild(box);
        });

        document.getElementById("script").value =
            sceneData.map(s => s.voice).join("\\n\\n");

        status.innerText =
            "SUCCESS! Your 6 scene video plan is ready.";

    } catch (error) {
        status.innerText = "ERROR: " + error.message;
        console.error(error);
    } finally {
        button.disabled = false;
        button.innerText = "Generate Video Plan";
    }
}

function downloadPrompts() {
    if (!sceneData.length) {
        alert("Please generate the video plan first.");
        return;
    }

    const content = sceneData.map((s, i) =>
        "SCENE " + (i + 1) + ": " + s.title +
        "\\nVISUAL: " + s.visual +
        "\\nVOICE: " + s.voice +
        "\\nPROMPT: " + s.prompt
    ).join("\\n\\n");

    const file = new Blob([content], {type:"text/plain"});
    const url = URL.createObjectURL(file);
    const a = document.createElement("a");

    a.href = url;
    a.download = "YouTube_AI_Video_Prompts.txt";
    a.click();

    setTimeout(() => URL.revokeObjectURL(url), 2000);
}

async function makeVoice() {
    const button = document.getElementById("voiceButton");
    const result = document.getElementById("audioResult");
    const text = document.getElementById("script").value.trim();

    if (!text) {
        result.innerText = "Please enter a voice script.";
        return;
    }

    button.disabled = true;
    button.innerText = "Generating Voice...";
    result.innerText = "Please wait. Creating MP3...";

    try {
        const response = await fetch("/generate_voice", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({text: text})
        });

        if (!response.ok) {
            let errorData = await response.json();
            throw new Error(errorData.error || "Voice generation failed");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);

        result.innerHTML = "";

        const audio = document.createElement("audio");
        audio.controls = true;
        audio.src = url;

        const link = document.createElement("a");
        link.href = url;
        link.download = "YouTube_AI_Voice.mp3";
        link.textContent = "Download Your MP3 Audio";
        link.style.display = "block";
        link.style.marginTop = "15px";

        result.appendChild(audio);
        result.appendChild(link);

        result.insertAdjacentText("beforeend", " MP3 ready!");

    } catch (error) {
        result.innerText = "VOICE ERROR: " + error.message;
    } finally {
        button.disabled = false;
        button.innerText = "Generate AI Voice MP3";
    }
}

window.addEventListener("DOMContentLoaded", function() {
    try {
        makePlan();
    } catch (error) {
        document.getElementById("status").innerText =
            "Startup Error: " + error.message;
        console.error(error);
    }
});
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

@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", "")).strip()

    if not text:
        return jsonify({"error": "Voice script is empty"}), 400

    if len(text) > 5000:
        return jsonify({"error": "Voice script is too long"}), 400

    async def create_audio():
        audio = io.BytesIO()

        communicate = edge_tts.Communicate(
            text,
            "en-US-GuyNeural",
            rate="-5%"
        )

        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.write(chunk["data"])

        audio.seek(0)
        return audio

    try:
        audio = asyncio.run(create_audio())

        return send_file(
            audio,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="YouTube_AI_Voice.mp3"
        )

    except Exception as error:
        app.logger.exception("Voice generation error")
        return jsonify({"error": str(error)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
