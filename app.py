
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
body {
    font-family:Arial;
    background:#101827;
    color:white;
    padding:15px;
}
.card {
    background:#1e293b;
    padding:20px;
    border-radius:15px;
    max-width:650px;
    margin:15px auto;
}
input,button {
    box-sizing:border-box;
    width:100%;
    padding:14px;
    margin:9px 0;
    border:0;
    border-radius:8px;
}
button {
    background:#ef4444;
    color:white;
    font-weight:bold;
}
.shot {
    background:#334155;
    padding:15px;
    border-radius:10px;
    margin:12px 0;
    line-height:1.6;
}
h1 {color:#f87171;text-align:center}
h2 {color:#38bdf8}
</style>
</head>
<body>

<div class="card">
<h1>🎬 YouTube AI Studio</h1>
<p style="text-align:center">Complete AI Video Planning Studio</p>

<h2>Video Settings</h2>

<input id="topic" placeholder="Enter your video topic">

<p>Video Duration: 60 Seconds</p>
<p>Video Shots: 6 × 10 Seconds</p>
<p>Voice-over: English</p>
<p>Video Format: Vertical 9:16</p>

<button onclick="generate()">Generate 6 Video Shots</button>

<div id="result"></div>
</div>

<script>
async function generate() {
    let topic = document.getElementById("topic").value;
    let result = document.getElementById("result");

    if (!topic) {
        result.innerHTML = "Please enter a video topic.";
        return;
    }

    result.innerHTML = "Creating your 6 video shots...";

    try {
        let r = await fetch("/generate", {
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify({topic:topic})
        });

        let data = await r.json();

        result.innerHTML = "<h2>🎥 Your 60 Second Video Plan</h2>";

        data.shots.forEach(shot => {
            result.innerHTML += `
            <div class="shot">
            <h2>${shot.title}</h2>
            <b>Duration:</b> ${shot.duration}<br>
            <b>Visual:</b> ${shot.visual}<br><br>
            <b>English Voice-over:</b> ${shot.voice}<br><br>
            <b>AI Video Prompt:</b> ${shot.prompt}
            </div>`;
        });

        result.innerHTML += "<h2>✅ Total: 60 Seconds</h2>";

    } catch(e) {
        result.innerHTML = "Something went wrong. Try again.";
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
    data = request.get_json()
    topic = data.get("topic", "").strip()

    if not topic:
        return jsonify({"error": "Enter a topic"}), 400

    scenes = [
        ("Shot 1 - Opening",
         "A beautiful cinematic opening introducing " + topic + ".",
         "Welcome to a beautiful journey. Discover the story of " + topic + "."),
        ("Shot 2 - Details",
         "Show the surroundings, important details and atmosphere of " + topic + ".",
         "Every little detail tells a unique story and creates a special feeling."),
        ("Shot 3 - Main Story",
         "Show the main activities and important moments related to " + topic + ".",
         "This is where the real story begins, full of life, movement and meaning."),
        ("Shot 4 - Hard Work",
         "Show people, effort, action and meaningful moments connected with " + topic + ".",
         "Behind every beautiful moment, there is dedication, effort and hard work."),
        ("Shot 5 - Emotional Moment",
         "Create a beautiful emotional cinematic scene about " + topic + ".",
         "Some moments stay in our hearts and remind us what truly matters."),
        ("Shot 6 - Grand Ending",
         "Show a stunning cinematic closing scene for " + topic + ".",
         "Every journey has a story. And every story leaves a beautiful memory.")
    ]

    shots = []

    for title, visual, voice in scenes:
        shots.append({
            "title": title,
            "duration": "10 Seconds",
            "visual": visual,
            "voice": voice,
            "prompt": (
                "Ultra realistic cinematic 4K video, vertical 9:16, "
                + visual +
                " Smooth camera movement, natural lighting, "
                "professional cinematic storytelling."
            )
        })

    return jsonify({
        "topic": topic,
        "total_duration": "60 Seconds",
        "shots": shots
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
