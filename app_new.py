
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
*{box-sizing:border-box}
body{margin:0;background:#101827;color:white;font-family:Arial;padding:12px}
.card{max-width:750px;margin:15px auto;background:#1e293b;padding:20px;border-radius:16px}
h1{text-align:center;color:#38bdf8}
p{text-align:center;color:#cbd5e1}
label{display:block;margin-top:15px;font-weight:bold}
input,select,button{width:100%;padding:13px;margin-top:8px;border:0;border-radius:8px;font-size:16px}
input,select{background:#f8fafc;color:#111827}
button{background:#2563eb;color:white;font-weight:bold;cursor:pointer}
.copy{background:#059669}
#result{white-space:pre-wrap;line-height:1.7;margin-top:20px;overflow-wrap:anywhere}
.small{font-size:12px;color:#94a3b8;text-align:center}
</style>
</head>
<body>
<div class="card">
<h1>🎬 YouTube AI Studio</h1>
<p>Global Video Creator - Free Demo</p>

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

<button onclick="generate()">✨ Generate New Video Plan</button>
<button class="copy" onclick="copyPlan()">📋 Copy Video Plan</button>

<div id="result">Your video plan will appear here.</div>
<p class="small">Free template-based demo. No paid AI API is connected.</p>
</div>

<script>
async function generate(){
let topic=document.getElementById("topic").value.trim();
let result=document.getElementById("result");

if(!topic){
result.innerText="Please enter a video topic.";
return;
}

result.innerText="Creating a new video plan...";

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
.catch(()=>alert("Please select and copy the text manually."));
}else{
alert("Please select and copy the text manually.");
}
}
</script>
</body>
</html>
"""

STORIES = {
"Village Life": [
[
("Sunrise", "Golden sunrise over green Indian fields."),
("Village Streets", "Peaceful village lanes with traditional homes."),
("Farmers", "Farmers working together in the fields."),
("Daily Life", "Children, cattle and families enjoying village life."),
("Nature", "Beautiful trees, birds and peaceful countryside."),
("Sunset", "A stunning orange sunset over the village.")
],
[
("Morning", "Soft morning light falling on a rural landscape."),
("The Fields", "Wide green farms stretching to the horizon."),
("Hard Work", "A farmer carefully working on his land."),
("Community", "Neighbours sharing a warm village moment."),
("Peaceful Nature", "Birds flying above trees and open fields."),
("Evening", "A beautiful cinematic village evening.")
]
],
"Mystery & Stories": [
[
("The Mystery", "Introduce a mysterious place and an unanswered question."),
("First Clue", "Reveal an unusual clue connected to the story."),
("Investigation", "Follow the characters as they explore the mystery."),
("Unexpected Discovery", "Show a surprising new piece of information."),
("The Truth", "Connect the clues and reveal the explanation."),
("The Ending", "Finish with a memorable conclusion.")
],
[
("Opening Question", "Present a strange event that needs an explanation."),
("The Location", "Show the setting with suspenseful atmosphere."),
("A New Clue", "Introduce a detail that changes the investigation."),
("The Search", "Show the journey toward understanding the event."),
("The Reveal", "Explain the surprising connection."),
("Final Thought", "End with a question for the audience.")
]
],
"History": [
[
("Historical Opening", "Show the world during the historical period."),
("The Background", "Introduce the people and place."),
("Daily Life", "Show how ordinary people lived."),
("Turning Point", "Present an important historical change."),
("The Legacy", "Show how the event influenced later generations."),
("Conclusion", "Summarise why this history matters today.")
]
],
"Science & Space": [
[
("Big Question", "Open with a fascinating scientific question."),
("The Discovery", "Introduce the discovery or scientific idea."),
("How It Works", "Explain the basic science with clear visuals."),
("Amazing Detail", "Show an interesting example or observation."),
("Why It Matters", "Explain its importance in everyday life."),
("Final Answer", "Summarise the discovery and leave a thought.")
]
],
"Motivation": [
[
("The Challenge", "Introduce a relatable challenge."),
("The First Step", "Show someone beginning a positive journey."),
("Consistency", "Show practice, patience and steady progress."),
("The Obstacle", "Present a difficulty and a thoughtful response."),
("The Progress", "Show the results of continued effort."),
("The Message", "End with an encouraging message.")
]
],
"Facts & Knowledge": [
[
("Surprising Question", "Open with an interesting question."),
("Fact One", "Present the first useful fact."),
("Fact Two", "Explain another surprising detail."),
("Real Example", "Show a clear real-world example."),
("What It Means", "Explain why the information matters."),
("Quick Summary", "Review the key facts.")
]
]
}

HOOKS = [
"Have you ever wondered about this? Today, we explore {topic}.",
"Welcome to an unforgettable journey into {topic}.",
"Get ready to discover something fascinating about {topic}.",
"Stay with us as we uncover the story of {topic}."
]

MUSIC = [
"Use gentle cinematic instrumental music with natural ambient sounds.",
"Use emotional orchestral music that gradually builds toward the ending.",
"Use calm atmospheric music with subtle background effects.",
"Use inspiring instrumental music with a smooth cinematic finish."
]

CAMERAS = [
"Slow drone movement, smooth camera transitions and natural lighting.",
"Wide establishing shot followed by detailed close-up shots.",
"Slow motion, gentle camera movement and cinematic depth.",
"Smooth tracking shots with realistic environmental details."
]

@app.route("/")
def home():
    return render_template_string(HTML)

@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json(silent=True) or {}

    topic = str(data.get("topic", "")).strip()[:300]
    mode = data.get("mode", "Shorts (30-60 seconds)")
    category = data.get("category", "Village Life")
    audience = data.get("audience", "Worldwide English")
    style = data.get("style", "Cinematic Storytelling")

    if not topic:
        return jsonify({"error": "Please enter a topic."}), 400

    if category not in STORIES:
        category = "Village Life"

    scenes = random.choice(STORIES[category])
    hook = random.choice(HOOKS).format(topic=topic)
    music = random.choice(MUSIC)
    camera = random.choice(CAMERAS)

    is_short = mode.startswith("Shorts")
    ratio = "9:16 vertical" if is_short else "16:9 widescreen"

    lines = []
    lines.append("YOUTUBE AI STUDIO - VIDEO PLAN")
    lines.append("=" * 38)
    lines.append("")
    lines.append("VIDEO TOPIC: " + topic)
    lines.append("VIDEO TYPE: " + mode)
    lines.append("CATEGORY: " + category)
    lines.append("AUDIENCE: " + audience)
    lines.append("STYLE: " + style)
    lines.append("VIDEO FORMAT: " + ratio)
    lines.append("")

    lines.append("1. YOUTUBE TITLE")
    title_options = [
        topic + " | An Unforgettable Journey",
        "Discover " + topic + " | Cinematic Story",
        topic + " - A Beautiful Story to Remember"
    ]
    lines.append(random.choice(title_options))
    lines.append("")

    lines.append("2. OPENING HOOK")
    lines.append(hook)
    lines.append("")

    lines.append("3. SIX CINEMATIC SCENES")
    lines.append("")

    for index, (name, visual) in enumerate(scenes):
        lines.append("SCENE " + str(index + 1) + ": " + name.upper())
        lines.append("Visual: " + visual)

        if is_short:
            voice = [
                "Every great journey begins with a single moment.",
                "Look closely and discover the details around us.",
                "Behind every scene, there is a story worth sharing.",
                "This moment reminds us what really matters.",
                "The beauty of this journey is all around us.",
                "And this is a moment we will always remember."
            ][index]
        else:
            voice = [
                "Let us begin by exploring " + topic + ". Every detail introduces another part of this journey.",
                "As we move forward, notice the surroundings and the little details that make this story special.",
                "Here we discover more about the people, events and experiences connected with this topic.",
                "Every journey has an important moment. This is where the story takes a new direction.",
                "Take a moment to understand the meaning and importance of everything we have explored.",
                "As our journey comes to an end, remember the most meaningful moments from this story."
            ][index]

        lines.append("English Voice-over: " + voice)
        lines.append(
            "AI Video Prompt: 4K realistic " + style +
            " visuals, " + ratio + ", " + visual +
            " " + camera + " No text, no watermark."
        )
        lines.append("")

    lines.append("4. BACKGROUND MUSIC")
    lines.append(music)
    lines.append("")

    lines.append("5. THUMBNAIL IDEA")
    lines.append("Create a bright, eye-catching image showing: " + topic)
    lines.append("Thumbnail text: " + random.choice([
        "AMAZING JOURNEY!",
        "DISCOVER THE STORY!",
        "YOU MUST SEE THIS!",
        "UNBELIEVABLE!"
    ]))
    lines.append("")

    lines.append("6. YOUTUBE DESCRIPTION")
    lines.append(
        "Welcome to our video about " + topic + ". "
        "Explore this " + style + " presentation in " + category +
        ". Created for viewers in " + audience +
        ". Enjoy the journey and share your favourite moment in the comments."
    )
    lines.append("")

    lines.append("7. HASHTAGS")
    lines.append(
        "#YouTube #Cinematic #Storytelling #" +
        category.replace(" ", "").replace("&", "") +
        " #VideoCreator"
    )
    lines.append("")

    lines.append("8. AUDIENCE QUESTION")
    lines.append("Which scene did you enjoy the most? Share your thoughts below.")
    lines.append("")

    lines.append("9. CALL TO ACTION")
    lines.append("Like, Subscribe and Share for more videos!")
    lines.append("")

    lines.append("IMPORTANT")
    lines.append(
        "This is a free template-based demo. It varies scenes and text "
        "using built-in templates. It does not connect to a real AI API "
        "or create video files or voice audio."
    )
    if not is_short:
        lines.append(
            "Full Video mode provides a six-scene starter outline, "
            "not a complete 8-12 minute narration script."
        )

    return jsonify({"result": "\\n".join(lines)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
