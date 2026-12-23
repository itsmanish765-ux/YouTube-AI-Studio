
from flask import Flask, request, jsonify, send_file
import asyncio
import io
import edge_tts
import json

app = Flask(__name__)

DEFAULT_SCRIPT = """A beautiful day begins in an Indian village.
Golden sunlight touches the green fields and village homes.
Farmers work hard in their fields with dedication.
Children play and neighbours share happy moments.
Birds fly above the trees in the fresh countryside air.
As evening arrives, the golden sun sets behind the fields.
My village, my pride."""

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
*{box-sizing:border-box}
body{
 margin:0;padding:16px;background:#101827;color:white;
 font-family:Arial,sans-serif
}
.container{max-width:850px;margin:auto}
h1{text-align:center;color:#38bdf8}
.subtitle{text-align:center;color:#cbd5e1}
.card{
 background:#1e293b;padding:16px;border-radius:14px;
 margin:15px 0;border:1px solid #334155
}
h2{color:#38bdf8;font-size:20px}
label{display:block;margin:12px 0 6px}
input,textarea,select{
 width:100%;padding:12px;border-radius:8px;
 border:1px solid #475569;background:#0f172a;
 color:white;font-size:15px
}
textarea{min-height:110px;resize:vertical}
button{
 width:100%;padding:13px;margin-top:12px;
 border:0;border-radius:9px;background:#0284c7;
 color:white;font-size:16px;font-weight:bold
}
button:active{opacity:.8}
.scene{
 background:#0f172a;padding:13px;border-radius:10px;
 margin:12px 0;border:1px solid #334155
}
.scene h3{color:#fbbf24;margin:0 0 8px}
.scene p{line-height:1.5;color:#e2e8f0}
.small{color:#94a3b8;font-size:13px}
#status{color:#fbbf24;white-space:pre-wrap}
a{color:#38bdf8}
</style>
</head>
<body>
<div class="container">

<h1>🎬 YouTube AI Studio</h1>
<p class="subtitle">Your All-in-One Video Planning & Voice Studio</p>

<div class="card">
<h2>1. Video Topic</h2>
<label>Enter your video topic</label>
<input id="topic" value="Indian Village Life"
placeholder="Enter your video topic">

<button onclick="makeScenes()">Generate Six Scenes</button>
<div id="scenes"></div>
</div>

<div class="card">
<h2>2. Voice Over Studio</h2>
<label>Voice Script</label>
<textarea id="script"></textarea>

<label>Voice Language</label>
<select id="voice">
<option value="en-US-GuyNeural">English Male</option>
<option value="en-US-JennyNeural">English Female</option>
<option value="hi-IN-MadhurNeural">Hindi Male</option>
<option value="hi-IN-SwaraNeural">Hindi Female</option>
</select>

<label>
<input type="checkbox" id="addCta" style="width:auto">
 Add Like / Subscribe message
</label>

<label>Optional Subscribe Message</label>
<input id="cta" value="Subscribe for more amazing videos!">

<button onclick="generateVoice()">Generate Voice MP3</button>
<p id="status"></p>
<div id="audioResult"></div>
</div>

<div class="card">
<h2>3. YouTube Details</h2>
<label>Video Title</label>
<input id="title" value="Beautiful Indian Village Life">

<label>Description</label>
<textarea id="description">Explore the beauty of Indian village life, green fields, farming and beautiful sunsets.</textarea>

<label>Hashtags</label>
<input id="hashtags" value="#IndianVillage #VillageLife #Farming #Nature">

<button onclick="copyDetails()">Copy YouTube Details</button>
<p id="copyStatus"></p>
</div>

</div>

<script>
const defaultScript = __DEFAULT_SCRIPT__;

const sceneData = [
 ["MORNING","Golden sunrise over a peaceful Indian village, village homes, birds flying and warm morning light."],
 ["GREEN FIELDS","Wide cinematic view of beautiful green agricultural fields, gentle wind and natural countryside scenery."],
 ["FARMERS","Indian farmers working in green fields, tractor moving through farmland, realistic farming life."],
 ["VILLAGE LIFE","Traditional village homes, children playing, people walking and daily rural life."],
 ["NATURE","Beautiful trees, birds, countryside paths and peaceful natural surroundings."],
 ["SUNSET","Golden sunset behind village fields, warm orange sky and a peaceful cinematic ending."]
];

function makeScenes(){
 const topic=document.getElementById("topic").value.trim();
 if(!topic){alert("Please enter a video topic.");return;}
 const area=document.getElementById("scenes");
 area.innerHTML="";
 sceneData.forEach((scene,index)=>{
  const prompt=scene[1]+" Video topic: "+topic+
   ". Cinematic realistic style, smooth camera movement, vertical 9:16.";
  const div=document.createElement("div");
  div.className="scene";
  const heading=document.createElement("h3");
  heading.textContent="Scene "+(index+1)+": "+scene[0];
  const description=document.createElement("p");
  description.textContent=prompt;
  const copy=document.createElement("button");
  copy.textContent="Copy Scene Prompt";
  copy.onclick=()=>copyText(prompt);
  div.appendChild(heading);
  div.appendChild(description);
  div.appendChild(copy);
  area.appendChild(div);
 });
}

function copyText(text){
 if(navigator.clipboard && navigator.clipboard.writeText){
  navigator.clipboard.writeText(text).then(()=>{
   alert("Copied successfully!");
  }).catch(()=>fallbackCopy(text));
 }else{fallbackCopy(text);}
}

function fallbackCopy(text){
 const box=document.createElement("textarea");
 box.value=text;
 document.body.appendChild(box);
 box.select();
 document.execCommand("copy");
 box.remove();
 alert("Copied!");
}

async function generateVoice(){
 const status=document.getElementById("status");
 const result=document.getElementById("audioResult");
 let script=document.getElementById("script").value.trim();

 if(!script){alert("Please enter a voice script.");return;}

 if(document.getElementById("addCta").checked){
  const cta=document.getElementById("cta").value.trim();
  if(cta) script += "\n\n"+cta;
 }

 status.textContent="Generating voice... Please wait.";
 result.innerHTML="";

 try{
  const response=await fetch("/generate_voice",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({
    text:script,
    voice:document.getElementById("voice").value
   })
  });

  const data=await response.json();

  if(!response.ok){
   throw new Error(data.error || "Voice generation failed.");
  }

  const audio=document.createElement("audio");
  audio.controls=true;
  audio.src=data.audio_url;

  const link=document.createElement("a");
  link.href=data.audio_url;
  link.download="youtube_voice.mp3";
  link.textContent="Download MP3";

  result.appendChild(audio);
  result.appendChild(document.createElement("br"));
  result.appendChild(link);
  status.textContent="Voice generated successfully!";
 }catch(error){
  status.textContent="Error: "+error.message;
 }
}

function copyDetails(){
 const details=
 "Title: "+document.getElementById("title").value+
 "\n\nDescription: "+document.getElementById("description").value+
 "\n\nHashtags: "+document.getElementById("hashtags").value;
 copyText(details);
 document.getElementById("copyStatus").textContent="Details copied!";
}

document.getElementById("script").value=defaultScript;
makeScenes();
</script>
</body>
</html>
"""

@app.route("/")
def home():
    return HTML

@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "app": "YouTube AI Studio"
    })

@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}
    text = data.get("text", "").strip()
    voice = data.get("voice", "en-US-GuyNeural")

    allowed_voices = [
        "en-US-GuyNeural",
        "en-US-JennyNeural",
        "hi-IN-MadhurNeural",
        "hi-IN-SwaraNeural"
    ]

    if not text:
        return jsonify({"error": "Voice script is empty."}), 400

    if len(text) > 5000:
        return jsonify({"error": "Script is too long. Maximum 5000 characters."}), 400

    if voice not in allowed_voices:
        voice = "en-US-GuyNeural"

    async def create_audio():
        audio = io.BytesIO()
        communicate = edge_tts.Communicate(
            text,
            voice,
            rate="+0%",
            volume="+0%"
        )
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.write(chunk["data"])
        audio.seek(0)
        return audio

    try:
        audio_file = asyncio.run(create_audio())

        if audio_file.getbuffer().nbytes == 0:
            return jsonify({"error": "No audio was generated."}), 500

        return send_file(
            audio_file,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="youtube_voice.mp3"
        )

    except Exception as error:
        return jsonify({"error": str(error)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
