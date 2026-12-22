
from flask import Flask, request, jsonify, render_template_string
import random

app = Flask(__name__)

VOICE_PROFILE = {
    "voice": "Male",
    "accent": "American English",
    "tone": "Deep, Warm and Emotional",
    "speed": "Natural, Slightly Slow",
    "style": "Cinematic Storytelling"
}

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#101827;color:white;font-family:Arial;padding:12px}
.card{max-width:750px;margin:15px auto;background:#1e293b;padding:20px;border-radius:16px}
h1{text-align:center;color:#38bdf8}
p{color:#cbd5e1;line-height:1.6}
label{display:block;margin-top:15px;font-weight:bold}
input,select,button{width:100%;padding:13px;margin-top:8px;border:0;border-radius:8px;font-size:16px}
input,select{background:#f8fafc;color:#111827}
button{background:#2563eb;color:white;font-weight:bold}
.copy{background:#059669}
.voice{background:#172554;border:1px solid #2563eb;padding:14px;border-radius:10px;margin-top:15px;line-height:1.8}
#result{white-space:pre-wrap;line-height:1.7;margin-top:20px;overflow-wrap:anywhere}
.small{font-size:12px;color:#94a3b8;text-align:center}
</style>
</head>
<body>
<div class="card">
<h1>🎬 YouTube AI Studio</h1>
<p style="text-align:center">Global Video Creator</p>

<label>Video Topic</label>
<input id="topic" maxlength="300" placeholder="Enter your video topic">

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

<div class="voice">
<b>🎙️ DEFAULT AI VOICE PROFILE</b><br>
Voice: Male<br>
Accent: American English<br>
Tone: Deep, Warm & Emotional<br>
Speed: Natural, Slightly Slow<br>
Style: Cinematic Storytelling
</div>

<button onclick="generate()">✨ Generate Video Plan</button>
<button class="copy" onclick="copyPlan()">📋 Copy Video Plan</button>

<div id="result">Your video plan will appear here.</div>
<p class="small">Voice profile and script preparation demo. Real audio generation is not connected yet.</p>
</div>

<script>
async function generate(){
let topic=document.getElementById("topic").value.trim().replace(/^[:\\s]+/,"");
let result=document.getElementById("result");

if(!topic){
result.innerText="Please enter a video topic.";
return;
}

result.innerText="Creating your video plan and voice-over scripts...";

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
result.innerText=data.result || data.error || "Something went wrong.";
}catch(e){
result.innerText="Connection error. Please try again.";
}
}

function copyPlan(){
let text=document.getElementById("result").innerText;
if(!text || text==="Your video plan will appear here."){
alert("Generate a video plan first.");
return;
}
if(navigator.clipboard && window.isSecureContext){
navigator.clipboard.writeText(text)
.then(()=>alert("Video plan copied!"))
.catch(()=>alert("Please copy the text manually."));
}else{
alert("Please copy the text manually.");
}
}
</script>
</body>
</html>
"""

STORIES = {
"Village Life": [
("Morning", "Golden sunlight spreads across peaceful Indian village fields."),
("Green Fields", "Beautiful green farms stretch toward the horizon."),
("Farmers", "A hardworking farmer cares for his land."),
("Village Life", "Neighbours share a warm and welcoming moment."),
("Nature", "Birds fly above trees and peaceful countryside."),
("Sunset", "A golden sunset brings a beautiful day to an end.")
],
"Mystery & Stories": [
("The Mystery", "A mysterious place introduces an unanswered question."),
("First Clue", "An unusual clue appears."),
("Discovery", "A new discovery changes the story."),
("The Journey", "The story moves toward an explanation."),
("The Truth", "The mystery becomes clearer."),
("The Ending", "A memorable conclusion.")
],
"History": [
("The Beginning", "A historical place is introduced."),
("The Background", "People and traditions of the past."),
("Daily Life", "Everyday life in another time."),
("Turning Point", "An important historical moment."),
("The Legacy", "A lasting influence on the world."),
("Conclusion", "Why this history still matters.")
],
"Science & Space": [
("Big Question", "A fascinating scientific question."),
("Discovery", "An important scientific discovery."),
("How It Works", "A clear visual explanation."),
("Amazing Detail", "An interesting scientific example."),
("Importance", "Why this discovery matters."),
("Final Thought", "A memorable scientific conclusion.")
],
"Motivation": [
("The Challenge", "A person faces a new challenge."),
("First Step", "A positive journey begins."),
("Consistency", "Small steps create progress."),
("The Obstacle", "A challenge tests determination."),
("Progress", "Hard work brings improvement."),
("The Message", "An encouraging final message.")
],
"Facts & Knowledge": [
("Question", "An interesting question opens the story."),
("Fact One", "The first useful fact."),
("Fact Two", "Another surprising detail."),
("Example", "A real-world example."),
("Meaning", "Why the information matters."),
("Summary", "A quick and memorable summary.")
]
}

VILLAGE_VOICE = [
"Good morning, and welcome to a peaceful day in rural India.",
"Across the green fields, nature creates a beautiful picture of village life.",
"Every farmer's hard work helps bring food from the land to our tables.",
"In a village, simple moments and friendly neighbours make life special.",
"Listen to the birds and enjoy the calm beauty of the countryside.",
"As the sun sets, another beautiful day in the village comes to an end."
]

OTHER_VOICE = [
"Every great story begins with a moment worth discovering.",
"Look closer and notice the details that make this journey special.",
"Behind every scene, there is a story waiting to be understood.",
"This moment brings a new perspective to our journey.",
"Take a moment to appreciate what we have discovered.",
"And now, let us remember the most meaningful part of this story."
]

@app.route("/")
def home():
    return render_template_string(HTML)

@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json(silent=True) or {}
    topic = str(data.get("topic", "")).strip().lstrip(": ")[:300]
    mode = data.get("mode", "Shorts (30-60 seconds)")
    category = data.get("category", "Village Life")
    audience = data.get("audience", "USA")
    style = data.get("style", "Cinematic Storytelling")

    if not topic:
        return jsonify({"error": "Please enter a topic."}), 400

    if category not in STORIES:
        category = "Village Life"

    scenes = STORIES[category]
    voices = VILLAGE_VOICE if category == "Village Life" else OTHER_VOICE
    ratio = "9:16 vertical" if mode.startswith("Shorts") else "16:9 widescreen"

    lines = [
        "YOUTUBE AI STUDIO - VIDEO PLAN",
        "=" * 38,
        "",
        "VIDEO TOPIC: " + topic,
        "VIDEO TYPE: " + mode,
        "CATEGORY: " + category,
        "AUDIENCE: " + audience,
        "STYLE: " + style,
        "VIDEO FORMAT: " + ratio,
        "",
        "VOICE PROFILE",
        "Voice: " + VOICE_PROFILE["voice"],
        "Accent: " + VOICE_PROFILE["accent"],
        "Tone: " + VOICE_PROFILE["tone"],
        "Speed: " + VOICE_PROFILE["speed"],
        "Style: " + VOICE_PROFILE["style"],
        "",
        "1. YOUTUBE TITLE",
        topic + " | An Unforgettable Journey",
        "",
        "2. OPENING HOOK",
        "Discover the beauty and story of " + topic + ".",
        "",
        "3. SIX CINEMATIC SCENES",
        ""
    ]

    for i, (name, visual) in enumerate(scenes):
        lines.extend([
            "SCENE " + str(i+1) + ": " + name.upper(),
            "Visual: " + visual,
            "English Voice-over: " + voices[i],
            "AI Video Prompt: 4K realistic " + style +
            " visuals, " + ratio + ", " + visual +
            " Smooth cinematic camera movement, natural lighting, no text, no watermark.",
            ""
        ])

    lines.extend([
        "4. BACKGROUND MUSIC",
        "Use inspiring cinematic instrumental music with a smooth finish.",
        "",
        "5. THUMBNAIL IDEA",
        "Create an eye-catching cinematic thumbnail showing: " + topic,
        "",
        "6. YOUTUBE DESCRIPTION",
        "Explore " + topic + " through cinematic storytelling. " +
        "Made for " + audience + " viewers.",
        "",
        "7. HASHTAGS",
        "#YouTube #Cinematic #Storytelling #VillageLife",
        "",
        "8. AUDIENCE QUESTION",
        "Which scene did you enjoy the most?",
        "",
        "9. CALL TO ACTION",
        "Like, Subscribe and Share for more stories!",
        "",
        "VOICE GENERATION STATUS",
        "Voice profile and scene narration are ready for the next stage.",
        "Actual audio generation is not connected yet.",
        "No audio file has been created."
    ])

    return jsonify({"result": "\n".join(lines)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
