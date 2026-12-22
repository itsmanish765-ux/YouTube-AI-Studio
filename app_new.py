
from flask import Flask, request, jsonify, render_template_string, send_file
import asyncio
import edge_tts
import io

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
body{margin:0;padding:16px;background:#101827;color:white;font-family:Arial}
.container{max-width:750px;margin:auto}
.card{background:#1d293b;padding:18px;border-radius:14px;margin:15px 0}
h1,h2{color:#55d6be}
input,select,textarea{width:100%;padding:12px;border:0;border-radius:8px;margin:8px 0;box-sizing:border-box;font-size:16px}
textarea{min-height:220px}
button{width:100%;padding:14px;margin:8px 0;border:0;border-radius:8px;background:#16a085;color:white;font-size:16px;font-weight:bold}
.scene{border-bottom:1px solid #435066;padding:12px 0}
audio{width:100%;margin-top:12px}
.small{color:#b9c5d6;font-size:13px}
</style>
</head>
<body>
<div class="container">
<h1>YouTube AI Studio</h1>
<p>Complete AI Video Planning & Voice Studio</p>

<div class="card">
<h2>1. Video Settings</h2>
<label>Video Topic</label>
<input id="topic" value="A Beautiful Day in an Indian Village">

<label>Video Type</label>
<select id="type">
<option>Shorts (30-60 seconds)</option>
<option>Full Video (8-12 minutes)</option>
</select>

<label>Category</label>
<select id="category">
<option>Village Life</option>
<option>Motivation</option>
<option>History</option>
<option>Science & Space</option>
<option>Facts & Knowledge</option>
<option>Mystery & Stories</option>
</select>

<label>Target Audience</label>
<select id="audience">
<option>USA</option>
<option>UK</option>
<option>Canada</option>
<option>Australia</option>
</select>

<label>Video Style</label>
<select id="style">
<option>Cinematic Storytelling</option>
<option>Documentary</option>
<option>Emotional</option>
<option>Suspense</option>
</select>

<button onclick="generatePlan()">Generate Video Plan</button>
<p id="planStatus" class="small"></p>
</div>

<div class="card">
<h2>2. Six Scene Video Plan</h2>
<div id="scenes">Your scenes will appear here.</div>
</div>

<div class="card">
<h2>3. American English AI Voice</h2>
<p class="small">Male Voice | American Accent | Natural Speed</p>
<label>Voice-over Script</label>
<textarea id="narration">Welcome to a beautiful day in an Indian village.

As the morning sun rises, the village slowly comes to life.

Across the green fields, nature creates a beautiful picture of village life.

Every farmer's hard work helps bring food from the land to our tables.

In a village, simple moments and friendly neighbours make life special.

Listen to the birds and enjoy the calm beauty of the countryside.

As the sun sets, another beautiful day in the village comes to an end.</textarea>

<button id="voiceButton" onclick="generateVoice()">Generate AI Voice MP3</button>
<p id="voiceStatus" class="small">Audio not generated yet.</p>
<audio id="player" controls style="display:none"></audio>
<a id="download" style="display:none;color:#55d6be" download="youtube-voiceover.mp3">Download MP3</a>
</div>

<div class="card">
<h2>4. YouTube Details</h2>
<p>Description: Explore the beauty of traditional Indian village life through cinematic storytelling.</p>
<p>Hashtags: #VillageLife #Cinematic #Storytelling #YouTubeShorts</p>
<p>Audience Question: Which scene did you enjoy most?</p>
<p>Call to Action: Like, Subscribe and Share!</p>
</div>
</div>

<script>
async function generatePlan(){
const topic=document.getElementById("topic").value.trim();
if(!topic){alert("Enter a topic");return;}

const scenes=[
["SCENE 1: MORNING","The sun rises over a peaceful Indian village.","A new day begins as golden sunlight gently wakes the village."],
["SCENE 2: GREEN FIELDS","Beautiful green farms stretch toward the horizon.","Across the green fields, nature creates a beautiful picture of village life."],
["SCENE 3: FARMERS","A hardworking farmer cares for his land.","Every farmer's hard work helps bring food from the land to our tables."],
["SCENE 4: VILLAGE LIFE","Neighbours share a warm and welcoming moment.","In a village, simple moments and friendly neighbours make life special."],
["SCENE 5: NATURE","Birds fly above trees and peaceful countryside.","Listen to the birds and enjoy the calm beauty of the countryside."],
["SCENE 6: SUNSET","A golden sunset brings a beautiful day to an end.","As the sun sets, another beautiful day in the village comes to an end."]
];

let html="";
let narration="Welcome to "+topic+".\\n\\n";

scenes.forEach(s=>{
html+=`<div class="scene"><b>${s[0]}</b><p>Visual: ${s[1]}</p><p>Voice-over: ${s[2]}</p><p class="small">AI Video Prompt: 4K realistic cinematic visuals, vertical 9:16, ${s[1]} Smooth camera movement, natural lighting, no text, no watermark.</p></div>`;
narration+=s[2]+"\\n\\n";
});

document.getElementById("scenes").innerHTML=html;
document.getElementById("narration").value=narration;
document.getElementById("planStatus").innerText="Video plan ready!";
}

async function generateVoice(){
const text=document.getElementById("narration").value.trim();
if(!text){alert("Enter voice-over text");return;}

const button=document.getElementById("voiceButton");
const status=document.getElementById("voiceStatus");
button.disabled=true;
status.innerText="Generating MP3. Please wait...";

try{
const response=await fetch("/generate_voice",{
method:"POST",
headers:{"Content-Type":"application/json"},
body:JSON.stringify({text:text})
});

if(!response.ok){
const err=await response.json();
throw new Error(err.error||"Voice generation failed");
}

const blob=await response.blob();
const url=URL.createObjectURL(blob);

const player=document.getElementById("player");
player.src=url;
player.style.display="block";

const link=document.getElementById("download");
link.href=url;
link.style.display="block";
link.innerText="Download Your MP3 Audio";

status.innerText="Your MP3 is ready!";
}catch(error){
status.innerText="Error: "+error.message;
}finally{
button.disabled=false;
}
}
</script>
</body>
</html>
"""

@app.route("/")
def home():
    return render_template_string(HTML)

@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}
    text = data.get("text", "").strip()

    if not text:
        return jsonify({"error": "Voice-over text is required"}), 400

    if len(text) > 10000:
        return jsonify({"error": "Text is too long"}), 400

    async def make_audio():
        audio = io.BytesIO()
        voice = edge_tts.Communicate(
            text,
            "en-US-GuyNeural",
            rate="-5%"
        )
        async for chunk in voice.stream():
            if chunk["type"] == "audio":
                audio.write(chunk["data"])
        audio.seek(0)
        return audio

    try:
        audio_file = asyncio.run(make_audio())

        if audio_file.getbuffer().nbytes == 0:
            return jsonify({"error": "No audio received"}), 502

        return send_file(
            audio_file,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="youtube-voiceover.mp3"
        )

    except Exception:
        app.logger.exception("AI voice generation failed")
        return jsonify({
            "error": "Voice service unavailable. Please try again later."
        }), 502

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
