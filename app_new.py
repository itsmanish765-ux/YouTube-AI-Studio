
from flask import Flask, request, jsonify, render_template_string, send_file
import asyncio
import io
import json
import edge_tts

app = Flask(__name__)

DEFAULT_SCRIPT = """
A beautiful day begins in an Indian village, as golden sunlight gently touches every home.

Fresh air moves across the countryside, and endless green fields shine beneath the morning sky.

Farmers head into their fields, working with care and dedication. Their hard work brings food from the land to our tables.

Around the village, neighbours greet one another, children enjoy simple moments, and old traditions keep everyone connected.

Birds fly over the trees as a soft breeze moves through the countryside.

By evening, the golden sun slowly sets behind the fields, bringing peace to the village.

This is more than a place. It is our home, our culture, and our identity.

My village, my pride. Subscribe to MyVillageStories786 for more beautiful village stories. Like, share, and stay connected!
"""

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#101827;color:white;font-family:Arial;padding:15px}
.container{max-width:850px;margin:auto}
h1{text-align:center;color:#38bdf8}
.card{background:#1e293b;padding:18px;border-radius:14px;margin:15px 0}
input,select,textarea{width:100%;padding:13px;margin:8px 0;border:0;border-radius:8px;font-size:16px}
textarea{min-height:150px}
button{width:100%;padding:14px;background:#0ea5e9;color:white;border:0;border-radius:9px;font-size:16px;font-weight:bold;margin:8px 0}
.scene{background:#334155;padding:14px;border-radius:10px;margin:12px 0}
.scene h3{color:#7dd3fc}
.small{color:#cbd5e1;font-size:14px}
a{color:#7dd3fc}
#status{white-space:pre-wrap;color:#fde68a}
</style>
</head>
<body>
<div class="container">

<h1>🎬 YouTube AI Studio</h1>
<p style="text-align:center">Complete AI Video Planning & Voice Studio</p>

<div class="card">
<h2>1. Video Settings</h2>
<label>Video Topic</label>
<input id="topic" value="Beautiful Indian Village Life">

<label>Video Format</label>
<select id="format">
<option value="9:16">YouTube Shorts 9:16</option>
<option value="16:9">YouTube Video 16:9</option>
</select>

<label>Target Audience</label>
<select id="audience">
<option>USA Audience</option>
<option>India Audience</option>
<option>Worldwide Audience</option>
</select>

<label>Video Style</label>
<select id="style">
<option>Cinematic Realistic 4K</option>
<option>Ultra Realistic Documentary</option>
<option>Beautiful Nature Film</option>
</select>

<button onclick="makePlan()">Generate Video Plan</button>
</div>

<div class="card">
<h2>2. Six Scene Video Prompts</h2>
<div id="scenes"></div>
<button onclick="downloadPrompts()">Download All Video Prompts</button>
</div>

<div class="card">
<h2>3. English Voice-over Script</h2>
<p class="small">Approximately 60-second narration. You can edit it.</p>
<textarea id="script"></textarea>
<button onclick="makeVoice()">Generate AI Voice MP3</button>
<p id="status"></p>
<audio id="player" controls style="width:100%;display:none"></audio>
<br>
<a id="downloadAudio" style="display:none" download="MyVillageStories786-Voice.mp3">Download Voice MP3</a>
</div>

<div class="card">
<h2>4. YouTube Details</h2>
<p id="ytTitle"></p>
<p id="ytDescription"></p>
<p id="hashtags"></p>
<button onclick="copyYouTube()">Copy YouTube Details</button>
</div>

<div class="card">
<h2>5. Channel Branding</h2>
<h3>🌾 MyVillageStories786</h3>
<p>Like 👍 Share ↗️ Subscribe 🔔</p>
<p class="small">Indian Village Life • Farming • Village Traditions • Nature</p>
</div>

</div>

<script>
const defaultScript = __DEFAULT_SCRIPT__;

const sceneData = [
{title:"SCENE 1 — MORNING",visual:"A peaceful Indian village at sunrise, golden sunlight falling over traditional village houses, birds flying in the sky, soft morning mist, cinematic drone establishing shot."},
{title:"SCENE 2 — GREEN FIELDS",visual:"Wide green agricultural fields in rural India, fresh morning breeze, beautiful crops moving gently, sunlight shining across the landscape, cinematic slow camera movement."},
{title:"SCENE 3 — FARMERS",visual:"Indian farmers working in green fields, a tractor moving through farmland, realistic farming activities, wide drone view, cinematic documentary style."},
{title:"SCENE 4 — VILLAGE LIFE",visual:"Beautiful everyday Indian village life, traditional homes, neighbours greeting each other, children playing, village pathways, warm natural lighting, realistic cinematic shots."},
{title:"SCENE 5 — NATURE",visual:"Beautiful Indian countryside nature, large green trees, birds flying, peaceful village pond, gentle breeze, natural cinematic camera movement."},
{title:"SCENE 6 — SUNSET",visual:"Beautiful golden sunset behind an Indian village, orange sky over green fields, peaceful village silhouettes, cinematic slow motion, emotional ending shot."}
];

function makePlan(){
    const topic=document.getElementById("topic").value||"Indian Village Life";
    const format=document.getElementById("format").value;
    const audience=document.getElementById("audience").value;
    const style=document.getElementById("style").value;

    let html="";

    sceneData.forEach((scene,i)=>{
        const prompt=scene.visual+" Topic: "+topic+". Style: "+style+". Format: "+format+". Audience: "+audience+". High quality, smooth camera movement, natural lighting, professional cinematic video.";

        html+=`<div class="scene">
        <h3>${scene.title}</h3>
        <p>${scene.visual}</p>
        <b>Video Prompt:</b>
        <textarea id="prompt${i}" readonly>${prompt}</textarea>
        <button onclick="copyPrompt(${i})">Copy This Scene Prompt</button>
        </div>`;
    });

    document.getElementById("scenes").innerHTML=html;
    document.getElementById("script").value=defaultScript;

    document.getElementById("ytTitle").innerText=
    "Title: Beautiful Indian Village Life | MyVillageStories786";

    document.getElementById("ytDescription").innerText=
    "Description: Experience the beauty of Indian village life, green fields, hardworking farmers, village traditions and peaceful nature. Subscribe to MyVillageStories786 for more village stories!";

    document.getElementById("hashtags").innerText=
    "#MyVillageStories786 #IndianVillageLife #VillageLife #Farming #VillageStories #Nature";

    document.getElementById("status").innerText="Video plan ready — 6 scenes created.";
}

function copyPrompt(i){
    const text=document.getElementById("prompt"+i).value;
    navigator.clipboard.writeText(text).then(()=>alert("Scene prompt copied!"));
}

function downloadPrompts(){
    let text="MyVillageStories786 — SIX VIDEO PROMPTS\n\n";
    sceneData.forEach((scene)=>{
        text+=scene.title+"\n"+scene.visual+"\n\n";
    });
    const blob=new Blob([text],{type:"text/plain"});
    const url=URL.createObjectURL(blob);
    const a=document.createElement("a");
    a.href=url;
    a.download="MyVillageStories786-Video-Prompts.txt";
    a.click();
    URL.revokeObjectURL(url);
}

async function makeVoice(){
    const text=document.getElementById("script").value.trim();
    const status=document.getElementById("status");
    const button=document.querySelector("button[onclick='makeVoice()']");

    if(!text){
        status.innerText="Please enter a voice-over script.";
        return;
    }

    status.innerText="Generating voice MP3... Please wait.";
    button.disabled=true;
    button.innerText="Generating...";

    try{
        const response=await fetch("/generate_voice",{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify({text:text})
        });

        if(!response.ok){
            const error=await response.json();
            throw new Error(error.error||"Voice generation failed.");
        }

        const blob=await response.blob();
        const url=URL.createObjectURL(blob);

        const player=document.getElementById("player");
        player.src=url;
        player.style.display="block";

        const download=document.getElementById("downloadAudio");
        download.href=url;
        download.style.display="inline-block";
        download.innerText="⬇ Download Voice MP3";

        status.innerText="Voice MP3 is ready!";
    }catch(error){
        status.innerText="Error: "+error.message;
    }finally{
        button.disabled=false;
        button.innerText="Generate AI Voice MP3";
    }
}

function copyYouTube(){
    const text=
    document.getElementById("ytTitle").innerText+"\n\n"+
    document.getElementById("ytDescription").innerText+"\n\n"+
    document.getElementById("hashtags").innerText;

    navigator.clipboard.writeText(text).then(()=>alert("YouTube details copied!"));
}

document.addEventListener("DOMContentLoaded",makePlan);
</script>
</body>
</html>
"""

HTML = HTML.replace("__DEFAULT_SCRIPT__", json.dumps(DEFAULT_SCRIPT))


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/health")
def health():
    return jsonify({"status": "ok", "app": "YouTube AI Studio"})


@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}
    text = data.get("text", "").strip()

    if not text:
        return jsonify({"error": "Voice script is empty."}), 400

    if len(text) > 5000:
        return jsonify({"error": "Script is too long. Keep it under 5000 characters."}), 400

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
            download_name="MyVillageStories786-Voice.mp3"
        )
    except Exception as e:
        return jsonify({"error": "Voice generation failed: " + str(e)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
