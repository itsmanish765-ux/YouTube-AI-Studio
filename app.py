
from flask import Flask, request, jsonify, render_template_string
import re

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>

<style>
* {
    box-sizing: border-box;
}

body {
    font-family: Arial, sans-serif;
    background: #0f172a;
    color: white;
    padding: 12px;
    margin: 0;
}

.card {
    background: #1e293b;
    padding: 20px;
    border-radius: 16px;
    max-width: 750px;
    margin: 15px auto;
}

h1 {
    color: #fb7185;
    text-align: center;
    font-size: 27px;
}

h2 {
    color: #38bdf8;
}

.subtitle {
    text-align: center;
    color: #cbd5e1;
}

input, button {
    width: 100%;
    padding: 14px;
    margin: 9px 0;
    border: none;
    border-radius: 9px;
    font-size: 15px;
}

input {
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

.copy-btn {
    background: #0284c7;
    margin-top: 12px;
}

.shot {
    background: #334155;
    padding: 16px;
    border-radius: 12px;
    margin: 15px 0;
    line-height: 1.7;
    overflow-wrap: anywhere;
}

.shot h2 {
    color: #7dd3fc;
}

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

#error {
    color: #fca5a5;
}

.footer {
    text-align: center;
    color: #94a3b8;
    font-size: 13px;
    margin-top: 20px;
}

@media(max-width: 480px) {
    .card {
        padding: 15px;
    }

    h1 {
        font-size: 23px;
    }
}
</style>
</head>

<body>

<div class="card">

<h1>🎬 YouTube AI Studio</h1>
<p class="subtitle">
Complete AI Video Planning Studio
</p>

<h2>⚙️ Video Settings</h2>

<div class="info">
<p>🎥 Duration: 60 Seconds</p>
<p>🎞️ Shots: 6 × 10 Seconds</p>
<p>🎙️ Voice-over: English</p>
<p>📱 Format: Vertical 9:16</p>
<p>✨ Quality: Cinematic 4K</p>
</div>

<input
id="topic"
type="text"
maxlength="250"
placeholder="Enter your video topic..."
>

<button id="generateBtn" onclick="generate()">
🚀 Generate 6 Video Shots
</button>

<p id="error"></p>
<div id="result"></div>

<div class="footer">
YouTube AI Studio | Video Planning System
</div>

</div>

<script>

function addText(parent, tag, text, className) {
    const element = document.createElement(tag);
    element.textContent = text;

    if (className) {
        element.className = className;
    }

    parent.appendChild(element);
    return element;
}

async function copyText(text, button) {
    try {
        await navigator.clipboard.writeText(text);
        button.textContent = "✅ Copied!";
    } catch (error) {
        button.textContent = "Copy not available";
    }

    setTimeout(() => {
        button.textContent = "📋 Copy AI Video Prompt";
    }, 2000);
}

async function generate() {

    const topic = document.getElementById("topic").value.trim();
    const result = document.getElementById("result");
    const errorBox = document.getElementById("error");
    const button = document.getElementById("generateBtn");

    errorBox.textContent = "";
    result.innerHTML = "";

    if (!topic) {
        errorBox.textContent = "Please enter your video topic.";
        return;
    }

    button.disabled = true;
    button.textContent = "⏳ Creating Video Plan...";

    addText(result, "p", "Creating your 6 cinematic scenes...");

    try {

        const response = await fetch("/generate", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                topic: topic
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Generation failed.");
        }

        result.innerHTML = "";

        addText(
            result,
            "h2",
            "🎥 Your 60 Second Video Plan"
        );

        data.shots.forEach((shot) => {

            const box = document.createElement("div");
            box.className = "shot";

            addText(box, "h2", shot.title);
            addText(box, "p", "⏱️ Duration: " + shot.duration);
            addText(box, "p", "🎬 Visual: " + shot.visual);
            addText(box, "p", "🎙️ English Voice-over: " + shot.voice);

            addText(box, "p", "✨ AI Video Prompt:", "tag");

            const prompt = document.createElement("p");
            prompt.textContent = shot.prompt;
            box.appendChild(prompt);

            const copyButton = document.createElement("button");
            copyButton.className = "copy-btn";
            copyButton.textContent = "📋 Copy AI Video Prompt";

            copyButton.addEventListener("click", () => {
                copyText(shot.prompt, copyButton);
            });

            box.appendChild(copyButton);
            result.appendChild(box);
        });

        addText(result, "h2", "✅ Total Duration: 60 Seconds");

    } catch (error) {

        result.innerHTML = "";
        errorBox.textContent = error.message || "Something went wrong.";

    } finally {

        button.disabled = false;
        button.textContent = "🚀 Generate 6 Video Shots";
    }
}

</script>

</body>
</html>
"""

@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/generate", methods=["POST"])
def generate():

    data = request.get_json(silent=True) or {}

    topic = str(data.get("topic") or "").strip()

    if not topic:
        return jsonify({
            "error": "Please enter a video topic."
        }), 400

    if len(topic) > 250:
        return jsonify({
            "error": "Topic must be under 250 characters."
        }), 400

    topic = re.sub(r"\s+", " ", topic)

    scenes = [

        {
            "title": "Shot 1 - Cinematic Opening",
            "visual": (
                "Begin with a beautiful wide establishing shot of "
                + topic +
                ". Show the environment, atmosphere and surroundings "
                "with a cinematic opening."
            ),
            "voice": (
                "Every great story begins with a beautiful moment. "
                "Welcome to an unforgettable journey through "
                + topic + "."
            ),
            "camera": (
                "Start with a slow aerial drone movement, "
                "then gently move towards the main subject."
            )
        },

        {
            "title": "Shot 2 - Beautiful Details",
            "visual": (
                "Show close-up details, natural surroundings, "
                "beautiful textures and interesting elements "
                "connected with " + topic + "."
            ),
            "voice": (
                "Look closely, and you will discover details "
                "that make this place and its story truly special."
            ),
            "camera": (
                "Use smooth tracking shots, close-up details "
                "and gentle cinematic camera movements."
            )
        },

        {
            "title": "Shot 3 - Main Story",
            "visual": (
                "Show the main activities, people and important "
                "moments connected with " + topic +
                ". Create a lively and engaging scene."
            ),
            "voice": (
                "This is where the real story comes alive, "
                "with meaningful moments, movement and unforgettable experiences."
            ),
            "camera": (
                "Use medium shots, natural camera tracking "
                "and smooth transitions between subjects."
            )
        },

        {
            "title": "Shot 4 - Hard Work and Action",
            "visual": (
                "Show dedication, hard work and meaningful action "
                "related to " + topic +
                ". Highlight the people and activities behind the story."
            ),
            "voice": (
                "Behind every beautiful achievement, there is "
                "dedication, patience and the power of hard work."
            ),
            "camera": (
                "Use cinematic side tracking, detailed action shots "
                "and natural slow-motion moments."
            )
        },

        {
            "title": "Shot 5 - Emotional Golden Moment",
            "visual": (
                "Create an emotional and beautiful scene about "
                + topic +
                ". Use warm golden-hour lighting and a memorable atmosphere."
            ),
            "voice": (
                "Some moments cannot be explained in words. "
                "They become beautiful memories that stay with us forever."
            ),
            "camera": (
                "Use a slow cinematic push-in, warm lighting "
                "and gentle depth of field."
            )
        },

        {
            "title": "Shot 6 - Grand Cinematic Ending",
            "visual": (
                "Create a stunning final wide shot of "
                + topic +
                ". End with a powerful and memorable cinematic composition."
            ),
            "voice": (
                "Every journey has a story, and every story "
                "leaves behind a beautiful memory. This is a story worth remembering."
            ),
            "camera": (
                "Finish with a smooth drone pull-back, "
                "beautiful natural light and a cinematic fade-out."
            )
        }

    ]

    shots = []

    for scene in scenes:

        prompt = (
            "Create a professional ultra-realistic cinematic 4K video. "
            "Aspect ratio 9:16 vertical. "
            "Duration exactly 10 seconds. "
            "Main subject: " + topic + ". "
            "Scene description: " + scene["visual"] + " "
            "Camera direction: " + scene["camera"] + " "
            "Lighting: realistic natural cinematic lighting. "
            "Visual quality: detailed textures, realistic movement, "
            "natural colors and professional composition. "
            "Use smooth transitions and stable camera movement. "
            "Keep the scene visually consistent and avoid distorted objects."
        )

        shots.append({
            "title": scene["title"],
            "duration": "10 Seconds",
            "visual": scene["visual"],
            "voice": scene["voice"],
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


@app.route("/health")
def health():

    return jsonify({
        "status": "online",
        "app": "YouTube AI Studio"
    })


if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=10000,
        debug=False
    )
