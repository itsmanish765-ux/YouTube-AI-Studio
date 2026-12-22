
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
body{margin:0;background:#101827;color:white;font-family:Arial;padding:15px}
.card{max-width:750px;margin:15px auto;background:#1d293b;padding:18px;border-radius:14px}
h1,h2{color:#62d6ff}
input,select,textarea{width:100%;box-sizing:border-box;padding:12px;margin:8px 0;border:0;border-radius:8px}
button{width:100%;padding:14px;margin:8px 0;background:#08a5d5;color:white;border:0;border-radius:9px;font-weight:bold}
.scene{background:#29384d;padding:13px;margin:12px 0;border-radius:10px}
.small{color:#c4d3e5}
audio{width:100%;margin-top:12px}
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
<option>USA</option><option>UK</option>
<option>Canada</option><option>Australia</option>
</select>

<select id="style">
<option>Cinematic Storytelling</option>
<option>Documentary</option>
<option>Emotional</option>
<option>Suspense</option>
</select>

<button onclick="makePlan()">Generate Video Plan</button>
<p id="status"></p>
</div>

<div class="card">
<h2>2. Six Scene Video Plan</h2>
<div id="scenes"></div>
<button onclick="downloadPrompts()">Download All Video Prompts</button>
</div>

<div class="card">
<h2>3. American English AI Voice</h2>
<p>Male Voice | American Accent | Natural Speed</p>
<textarea id="script" rows="8" placeholder="Voice-over script will appear here"></textarea>
<button onclick="makeVoice()">Generate AI Voice MP3</button>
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
let sceneData = [];

function makePlan(){
 let topic=document.getElementById("topic").value;
 if(!topic.trim()){alert("Enter video topic");return;}

 let visuals=[
 ["MORNING","The sun rises over a peaceful Indian village.",
 "A new day begins as golden sunlight gently wakes the village."],
 ["GREEN FIELDS","Beautiful green farms stretch toward the horizon.",
 "Across the green fields, nature creates a beautiful picture of village life."],
 ["FARMERS","A hardworking farmer cares for his land.",
 "Every farmer's hard work helps bring food from the land to our tables."],
 ["VILLAGE LIFE","Neighbours share a warm and welcoming moment.",
 "In a village, simple moments and friendly neighbours make life special."],
 ["NATURE","Birds fly above trees and peaceful countryside.",
 "Listen to the birds and enjoy the calm beauty of the countryside."],
 ["SUNSET","A golden sunset brings a beautiful day to an end.",
 "As the sun sets, another beautiful day in the village comes to an end."]
 ];

 sceneData=visuals.map((s,i)=>({
  title:s[0],
  visual:s[1],
  voice:s[2],
  prompt:"4K realistic "+document.getElementById("style").value+
  " visuals, vertical 9:16. "+s[1]+
  " Smooth cinematic camera movement, natural lighting, no text, no watermark."
 }));

 document.getElementById("scenes").innerHTML=sceneData.map((s,i)=>`
 <div class="scene">
 <h3>SCENE ${i+1}: ${s.title}</h3>
 <p><b>Visual:</b> ${s.visual}</p>
 <p><b>Voice-over:</b> ${s.voice}</p>
 <p><b>AI Video Prompt:</b> ${s.prompt}</p>
 </div>`).join("");

 document.getElementById("script").value=sceneData.map(s=>s.voice).join("\\n\\n");
 document.getElementById("status").innerText="Video plan ready!";
}

function downloadPrompts(){
 if(!sceneData.length){alert("Generate Video Plan first");return;}
 let content=sceneData.map((s,i)=>
 "SCENE "+(i+1)+": "+s.title+"\\n"+s.prompt
 ).join("\\n\\n");
 let file=new Blob([content],{type:"text/plain"});
 let url=URL.createObjectURL(file);
 let a=document.createElement("a");
 a.href=url;a.download="YouTube_AI_Video_Prompts.txt";
 a.click();URL.revokeObjectURL(url);
}

async function makeVoice(){
 let text=document.getElementById("script").value;
 if(!text.trim()){alert("Voice script is empty");return;}
 document.getElementById("audioResult").innerText="Generating voice...";
 try{
  let response=await fetch("/generate_voice",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({text:text})
  });
  if(!response.ok) throw new Error("Voice generation failed");
  let blob=await response.blob();
  let url=URL.createObjectURL(blob);
  document.getElementById("audioResult").innerHTML=
   '<audio controls src="'+url+'"></audio>'+
   '<a id="downloadAudio">Download Your MP3 Audio</a>';
  let link=document.getElementById("downloadAudio");
  link.href=url;link.download="YouTube_AI_Voice.mp3";
 }catch(e){
  document.getElementById("audioResult").innerText="Error: "+e.message;
 }
}
makePlan();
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
        return jsonify({"error": "Voice script is empty"}), 400

    async def create_audio():
        audio = io.BytesIO()
        communicate = edge_tts.Communicate(
            text, "en-US-GuyNeural", rate="-5%"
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
