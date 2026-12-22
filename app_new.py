
from flask import Flask, request, jsonify, render_template_string
import random

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
body{margin:0;background:#101827;color:white;font-family:Arial;padding:15px}
.card{max-width:650px;margin:20px auto;background:#1e293b;padding:22px;border-radius:16px}
h1{text-align:center;color:#38bdf8}
p{text-align:center;color:#cbd5e1}
label{display:block;margin-top:15px}
input,select,button{box-sizing:border-box;width:100%;padding:13px;margin-top:8px;border:0;border-radius:8px;font-size:16px}
button{background:#2563eb;color:white;font-weight:bold;margin-top:20px}
#result{white-space:pre-wrap;line-height:1.7;margin-top:20px;overflow-wrap:anywhere}
</style>
</head>
<body>
<div class="card">
<h1>🎬 YouTube AI Studio</h1>
<p>Global Video Creator - Free Demo</p>

<label>Video Topic</label>
<input id="topic" placeholder="Enter your video topic">

<label>Video Type</label>
<select id="mode">
<option>Shorts (30-60 seconds)</option>
<option>Full Video (8-12 minutes)</option>
</select>

<label>Category</label>
<select id="category">
<option>Village Life</option>
<option>Mystery & Stories</option>
<option>History</option>
<option>Science & Space</option>
<option>Motivation</option>
<option>Facts & Knowledge</option>
</select>

<label>Target Audience</label>
<select id="audience">
<option>USA</option>
<option>United Kingdom</option>
<option>Canada</option>
<option>Australia</option>
<option>Worldwide English</option>
</select>

<label>Video Style</label>
<select id="style">
<option>Cinematic Storytelling</option>
<option>Documentary</option>
<option>Emotional</option>
<option>Suspense</option>
</select>

<button onclick="generate()">✨ Generate Video Plan</button>
<div id="result"></div>
</div>

<script>
async function generate(){
let topic=document.getElementById("topic").value.trim();
let result=document.getElementById("result");

if(!topic){
result.innerText="Please enter a video topic.";
return;
}

result.innerText="Creating your video plan...";

try{
let response=await fetch("/generate",{
method:"POST",
headers:{"Content-Type":"application/json"},
body:JSON.stringify({
topic:topic,
mode:document.getElementById("mode").value,
category:document.getElementById("category").value,
audience:document.getElementById("audience").value,
style:document.getElementById("style").value
})
});

let data=await response.json();
result.innerText=data.result || data.error || "Error occurred.";

}catch(e){
result.innerText="Connection error. Please try again.";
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

    topic = data.get("topic", "").strip()
    mode = data.get("mode", "Shorts")
    category = data.get("category", "Stories")
    audience = data.get("audience", "Worldwide English")
    style = data.get("style", "Cinematic")

    if not topic:
        return jsonify({"error": "Please enter a topic."}), 400

    scenes = [
        ("Opening Hook", "A cinematic opening shot introducing the topic."),
        ("Scene 2", "Show the main location and introduce the story."),
        ("Scene 3", "Show interesting details and important moments."),
        ("Scene 4", "Show the main action with beautiful cinematic visuals."),
        ("Scene 5", "Create an emotional or memorable highlight."),
        ("Final Scene", "End with a beautiful closing shot and a strong message.")
    ]

    lines = []

    lines.append("🎬 YOUTUBE AI STUDIO - VIDEO PLAN")
    lines.append("=" * 35)
    lines.append("")
    lines.append("VIDEO TOPIC: " + topic)
    lines.append("VIDEO TYPE: " + mode)
    lines.append("CATEGORY: " + category)
    lines.append("TARGET AUDIENCE: " + audience)
    lines.append("STYLE: " + style)
    lines.append("")

    lines.append("1. YOUTUBE TITLE")
    lines.append(topic + " | A Cinematic Story")
    lines.append("")

    lines.append("2. OPENING HOOK")
    lines.append(
        "Discover the beauty, emotion and unforgettable moments "
        "of " + topic + ". Stay with us until the end!"
    )
    lines.append("")

    lines.append("3. SIX VIDEO SCENES")

    for name, visual in scenes:
        lines.append("")
        lines.append(name.upper())
        lines.append("Visual: " + visual)
        lines.append(
            "Voice-over: Welcome to our journey. "
            "Experience " + topic + " through beautiful storytelling."
        )
        lines.append("Camera: Smooth cinematic movement and natural lighting.")

    lines.append("")
    lines.append("4. BACKGROUND MUSIC")
    lines.append("Use relaxing cinematic instrumental music.")
    lines.append("Add gentle ambient sounds where suitable.")
    lines.append("")

    lines.append("5. THUMBNAIL IDEA")
    lines.append("Use one eye-catching scene related to: " + topic)
    lines.append("Thumbnail text: AMAZING JOURNEY!")
    lines.append("")

    lines.append("6. YOUTUBE DESCRIPTION")
    lines.append(
        "Welcome to our video about " + topic + ". "
        "Enjoy this original " + style + " video made for "
        + audience + ". Subscribe for more videos!"
    )
    lines.append("")

    lines.append("7. HASHTAGS")
    lines.append("#YouTube #Storytelling #Cinematic #" +
                 category.replace(" ", ""))
    lines.append("")

    lines.append("8. AUDIENCE QUESTION")
    lines.append("What was your favourite moment? Tell us in the comments!")
    lines.append("")

    lines.append("9. CALL TO ACTION")
    lines.append("Like, Subscribe and Share!")

    lines.append("")
    lines.append("NOTE: This is a free template-based demo.")
    lines.append("It does not use an external AI API.")

    return jsonify({"result": "\n".join(lines)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
