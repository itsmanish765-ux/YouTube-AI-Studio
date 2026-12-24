
import os
import io
import re
import json
import zipfile
import asyncio
import logging
from datetime import date

from flask import Flask, request, jsonify, render_template_string, send_file
import edge_tts

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

APP_NAME = "YouTube AI Studio PRO"

VOICES = {
    "Hindi": {
        "Male": "hi-IN-MadhurNeural",
        "Female": "hi-IN-SwaraNeural"
    },
    "English": {
        "Male": "en-US-GuyNeural",
        "Female": "en-US-JennyNeural"
    }
}

DURATIONS = {"1": 6, "3": 18, "5": 30, "10": 60}


def clean(value, limit=5000):
    value = str(value or "").strip()
    value = re.sub(r"\s+", " ", value)
    return value[:limit]


def make_scenes(channel, topic, duration, language, fmt):
    count = DURATIONS.get(str(duration), 6)

    titles_hi = [
        "शानदार शुरुआत", "विषय की पहचान", "मुख्य कहानी",
        "रोजमर्रा की जिंदगी", "खूबसूरत नजारा", "समापन"
    ]

    titles_en = [
        "Opening", "Introduction", "Main Story",
        "Daily Life", "Beautiful View", "Ending"
    ]

    visuals_hi = [
        "सुबह के खूबसूरत नजारे से शुरुआत करें।",
        "कैमरा धीरे-धीरे पूरे स्थान को दिखाए।",
        "मुख्य विषय का सिनेमैटिक क्लोजअप दिखाएं।",
        "प्राकृतिक गतिविधियों के दृश्य दिखाएं।",
        "वाइड एंगल में खूबसूरत दृश्य दिखाएं।",
        "धीमे कैमरा मूवमेंट से वीडियो समाप्त करें।"
    ]

    visuals_en = [
        "Start with a beautiful cinematic opening.",
        "Show the surroundings with smooth camera movement.",
        "Capture the main subject in cinematic detail.",
        "Show natural daily life activities.",
        "Capture a beautiful wide angle view.",
        "Finish with a gentle cinematic fade out."
    ]

    scenes = []

    for i in range(count):
        j = i % 6

        if language == "English":
            title = titles_en[j]
            visual = visuals_en[j]
            narration = (
                f"Welcome to {channel}. Today we explore {topic}. "
                f"This is scene {i+1}. Every moment has a story. "
                if j == 0 else
                f"Discover the beauty and story of {topic}. "
                if j == 1 else
                f"Look closely at this special moment. "
                if j == 2 else
                f"Everyday moments make life meaningful. "
                if j == 3 else
                f"Enjoy this beautiful view of {topic}. "
                if j == 4 else
                f"Thank you for watching {channel}. Like and subscribe."
            )
            prompt = (
                f"Cinematic realistic video of {topic}. "
                f"{visual} Scene {i+1}. Format {fmt}. "
                "Natural lighting, smooth camera movement, high detail."
            )
        else:
            title = titles_hi[j]
            visual = visuals_hi[j]
            narration = [
                f"नमस्कार दोस्तों! स्वागत है चैनल {channel} पर। आज की कहानी है {topic}।",
                f"{topic} की खूबसूरती और इसकी खास कहानी को करीब से जानिए।",
                "हर छोटे पल में एक खास एहसास छिपा होता है।",
                "छोटी-छोटी खुशियां ही जिंदगी को खूबसूरत बनाती हैं।",
                "इस खूबसूरत नजारे को देखकर मन खुश हो जाता है।",
                f"वीडियो देखने के लिए धन्यवाद। {channel} को सब्सक्राइब करें।"
            ][j]

            prompt = (
                f"सिनेमैटिक रियलिस्टिक वीडियो: {topic}। "
                f"{visual} सीन नंबर {i+1}। "
                f"फॉर्मेट {fmt}। प्राकृतिक रोशनी, स्मूथ कैमरा मूवमेंट।"
            )

        scenes.append({
            "number": i + 1,
            "title": title,
            "visual": visual,
            "voice_text": narration,
            "video_prompt": prompt
        })

    return scenes


def get_voice(language, gender):
    language = language if language in VOICES else "Hindi"
    gender = gender if gender in VOICES[language] else "Male"
    return VOICES[language][gender]


async def create_audio(text, voice):
    communicate = edge_tts.Communicate(text=text, voice=voice)
    audio = bytearray()

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])

    if not audio:
        raise RuntimeError("Audio generation failed")

    return bytes(audio)


def run_audio(text, voice):
    return asyncio.run(create_audio(text, voice))


HTML = r"""
<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio PRO</title>
<style>
*{box-sizing:border-box}
body{
 margin:0;padding:14px;background:#0b1120;color:white;
 font-family:Arial,sans-serif
}
.container{max-width:900px;margin:auto}
header{text-align:center;padding:18px 5px}
h1{color:#60a5fa;font-size:27px}
h2{color:#93c5fd;font-size:20px}
.card{
 background:#17243a;border:1px solid #334155;
 border-radius:14px;padding:16px;margin:14px 0
}
label{display:block;margin:12px 0 6px;font-weight:bold}
input,select,textarea{
 width:100%;padding:12px;border-radius:8px;
 border:1px solid #475569;background:#0b1729;
 color:white;font-size:15px
}
textarea{min-height:85px}
button{
 width:100%;padding:13px;border:0;border-radius:9px;
 margin-top:10px;background:#2563eb;color:white;
 font-weight:bold;font-size:15px
}
.green{background:#059669}
.purple{background:#7c3aed}
.orange{background:#ea580c}
.teal{background:#0f766e}
.item{
 padding:13px;margin:12px 0;background:#0b1729;
 border:1px solid #475569;border-radius:10px;
 overflow-wrap:anywhere
}
.item h3{color:#fbbf24}
.small{font-size:13px;color:#cbd5e1}
.output{white-space:pre-wrap;line-height:1.7}
.status{color:#86efac;margin-top:12px;white-space:pre-wrap}
.grid{
 display:grid;grid-template-columns:1fr 1fr;gap:8px
}
.tool{
 background:#263750;padding:12px;border-radius:9px;
 text-align:center;font-size:13px
}
footer{text-align:center;color:#94a3b8;padding:20px}
</style>
</head>
<body>
<div class="container">

<header>
<h1>🎬 YouTube AI Studio PRO</h1>
<div>Complete Creator Automation Dashboard</div>
<p class="small">Script • Voice • Scenes • SEO • Creator Tools</p>
</header>

<section class="card">
<h2>✨ Main Video Generator</h2>

<label>Channel Name</label>
<input id="channel" placeholder="Enter your channel name">

<label>Video Topic</label>
<textarea id="topic" placeholder="Enter your video topic"></textarea>

<label>Video Duration</label>
<select id="duration">
<option value="1">1 Minute</option>
<option value="3">3 Minutes</option>
<option value="5">5 Minutes</option>
<option value="10">10 Minutes</option>
</select>

<label>Language</label>
<select id="language">
<option>Hindi</option>
<option>English</option>
</select>

<label>Voice</label>
<select id="gender">
<option>Male</option>
<option>Female</option>
</select>

<label>Video Format</label>
<select id="format">
<option>Vertical 9:16</option>
<option>Landscape 16:9</option>
</select>

<button onclick="generate()">🚀 Generate Video Script & Scenes</button>
<div id="status" class="status"></div>
</section>

<section class="card">
<h2>🌟 11 Creator Features</h2>
<div class="grid">
<div class="tool">1. AI Script Generator</div>
<div class="tool">2. Shorts Generator</div>
<div class="tool">3. Scene Planner</div>
<div class="tool">4. AI Voice Studio</div>
<div class="tool">5. Thumbnail Designer</div>
<div class="tool">6. Image Prompts</div>
<div class="tool">7. YouTube SEO</div>
<div class="tool">8. Music Planner</div>
<div class="tool">9. Content Calendar</div>
<div class="tool">10. Village Story Mode</div>
<div class="tool">11. Creator Assistant</div>
</div>
</section>

<section class="card">
<h2>🎙️ AI Voice Studio</h2>
<button class="green" onclick="generateAll()">Generate All Scene MP3</button>
<button class="purple" onclick="generateComplete()">Generate Complete Voice MP3</button>
<button class="orange" onclick="downloadZip()">Download All MP3 ZIP</button>
<div id="audioStatus" class="status"></div>
</section>

<section class="card">
<h2>📱 Shorts Generator</h2>
<button onclick="makeShorts()">Generate Shorts Script</button>
<div id="shorts" class="output"></div>
</section>

<section class="card">
<h2>🖼️ Thumbnail & Image Prompt Designer</h2>
<button onclick="makeThumbnail()">Generate Thumbnail Prompt</button>
<button class="purple" onclick="makeImage()">Generate Image Prompts</button>
<div id="imageOutput" class="output"></div>
</section>

<section class="card">
<h2>🔎 YouTube SEO Studio</h2>
<button onclick="makeSEO()">Generate Title, Description & Tags</button>
<div id="seo" class="output"></div>
</section>

<section class="card">
<h2>🎵 Background Music Planner</h2>
<button onclick="makeMusic()">Generate Music Suggestions</button>
<div id="music" class="output"></div>
</section>

<section class="card">
<h2>📅 Content Calendar</h2>
<button onclick="makeCalendar()">Generate 7 Day Content Plan</button>
<div id="calendar" class="output"></div>
</section>

<section class="card">
<h2>🌾 Village Story Mode</h2>
<button onclick="makeVillage()">Generate 6 Part Village Story</button>
<div id="village" class="output"></div>
</section>

<section class="card">
<h2>🤖 Creator AI Assistant</h2>
<textarea id="question" placeholder="अपना सवाल लिखें..."></textarea>
<button class="purple" onclick="askAssistant()">Ask Creator Assistant</button>
<div id="assistant" class="output"></div>
</section>

<section class="card">
<h2>🎬 Generated Video Scenes</h2>
<div id="results">अभी कोई सीन तैयार नहीं है।</div>
</section>

<footer>YouTube AI Studio PRO | Creator Tools</footer>
</div>

<script>
let currentShots=[];

function val(id){
 return document.getElementById(id).value.trim();
}

function settings(){
 return {
  channel:val("channel"),
  topic:val("topic"),
  duration:val("duration"),
  language:val("language"),
  gender:val("gender"),
  format:val("format")
 };
}

function topicCheck(){
 if(!val("topic")){
  alert("पहले Video Topic लिखें।");
  return false;
 }
 return true;
}

async function post(url,data){
 const r=await fetch(url,{
  method:"POST",
  headers:{"Content-Type":"application/json"},
  body:JSON.stringify(data)
 });
 const j=await r.json();
 if(!r.ok) throw new Error(j.error||"Request failed");
 return j;
}

async function generate(){
 const d=settings();
 if(!d.channel||!d.topic){
  alert("Channel Name और Topic भरें।");return;
 }
 document.getElementById("status").textContent="सीन तैयार हो रहे हैं...";
 try{
  const r=await post("/generate",d);
  currentShots=r.shots;
  showShots();
  document.getElementById("status").textContent=
   r.count+" सीन तैयार हैं।";
 }catch(e){
  document.getElementById("status").textContent=e.message;
 }
}

function showShots(){
 const box=document.getElementById("results");
 box.innerHTML="";
 currentShots.forEach((s,i)=>{
  const div=document.createElement("div");
  div.className="item";
  const h=document.createElement("h3");
  h.textContent="Scene "+s.number+": "+s.title;
  div.appendChild(h);
  ["visual","voice_text","video_prompt"].forEach(k=>{
   const p=document.createElement("p");
   p.className="output";
   p.textContent=(k==="visual"?"Visual: ":k==="voice_text"?"Voice: ":"Video Prompt: ")+s[k];
   div.appendChild(p);
  });
  const b=document.createElement("button");
  b.textContent="Download Scene "+s.number+" MP3";
  b.onclick=()=>voiceOne(i);
  div.appendChild(b);
  box.appendChild(div);
 });
}

async function downloadBlob(url,data,name){
 const r=await fetch(url,{
  method:"POST",
  headers:{"Content-Type":"application/json"},
  body:JSON.stringify(data)
 });
 if(!r.ok){
  const e=await r.json();
  throw new Error(e.error||"Download failed");
 }
 const blob=await r.blob();
 const link=document.createElement("a");
 const objectUrl=URL.createObjectURL(blob);
 link.href=objectUrl;
 link.download=name;
 link.click();
 setTimeout(()=>URL.revokeObjectURL(objectUrl),3000);
}

async function voiceOne(i){
 const s=currentShots[i],d=settings();
 try{
  await downloadBlob("/voice",{
   text:s.voice_text,language:d.language,gender:d.gender
  },"scene_"+s.number+".mp3");
  document.getElementById("audioStatus").textContent="MP3 डाउनलोड शुरू हो गया।";
 }catch(e){
  document.getElementById("audioStatus").textContent=e.message;
 }
}

async function generateAll(){
 if(!currentShots.length){alert("पहले Scenes Generate करें।");return;}
 const d=settings();
 document.getElementById("audioStatus").textContent="सभी MP3 तैयार हो रही हैं...";
 try{
  await downloadBlob("/zip",{
   shots:currentShots,language:d.language,gender:d.gender
  },"youtube_scene_audio.zip");
  document.getElementById("audioStatus").textContent="सभी Scene MP3 की ZIP डाउनलोड हो रही है।";
 }catch(e){
  document.getElementById("audioStatus").textContent=e.message;
 }
}

async function generateComplete(){
 if(!currentShots.length){alert("पहले Scenes Generate करें।");return;}
 const d=settings();
 const text=currentShots.map(s=>s.voice_text).join(" ");
 try{
  await downloadBlob("/voice",{
   text:text,language:d.language,gender:d.gender
  },"complete_voice.mp3");
  document.getElementById("audioStatus").textContent="Complete Voice डाउनलोड शुरू हो गया।";
 }catch(e){
  document.getElementById("audioStatus").textContent=e.message;
 }
}

async function downloadZip(){await generateAll();}

function show(id,text){
 document.getElementById(id).textContent=text;
}

function makeShorts(){
 if(!topicCheck())return;
 const t=val("topic"),c=val("channel");
 show("shorts",
 "SHORTS SCRIPT\\n\\nHook: क्या आपने कभी "+t+" के बारे में सोचा है?\\n\\n"+
 "Main: आज हम आपको "+t+" की खास बातें बताएंगे।\\n\\n"+
 "Ending: ऐसी और वीडियो के लिए "+c+" को Subscribe करें।\\n\\n"+
 "Format: Vertical 9:16 | Short Video");
}

function makeThumbnail(){
 if(!topicCheck())return;
 show("imageOutput",
 "THUMBNAIL PROMPT\\n\\n"+
 "Create a professional YouTube thumbnail about "+val("topic")+
 ". Cinematic lighting, clear subject, vibrant background, "+
 "high contrast, professional composition, 16:9 landscape. "+
 "Leave space for a short title. No watermark.");
}

function makeImage(){
 if(!topicCheck())return;
 const t=val("topic");
 show("imageOutput",
 "IMAGE PROMPTS\\n\\n"+
 "1. Wide establishing shot of "+t+", cinematic realistic style.\\n\\n"+
 "2. Close-up detail of "+t+", natural lighting.\\n\\n"+
 "3. Beautiful environment showing "+t+", 4K visual quality.\\n\\n"+
 "4. Emotional cinematic scene about "+t+".");
}

function makeSEO(){
 if(!topicCheck())return;
 const t=val("topic"),c=val("channel");
 show("seo",
 "TITLE\\n"+t+" | Complete Video | "+c+
 "\\n\\nDESCRIPTION\\nWelcome to "+c+
 ". Watch our latest video about "+t+
 ". Like, share and subscribe.\\n\\n"+
 "TAGS\\n"+t+", YouTube, Hindi video, Shorts, "+c+
 ", video creator, entertainment");
}

function makeMusic(){
 if(!topicCheck())return;
 show("music",
 "MUSIC PLANNER\\n\\n"+
 "1. Opening: Soft cinematic instrumental.\\n"+
 "2. Main scenes: Gentle background music.\\n"+
 "3. Emotional scenes: Soft piano.\\n"+
 "4. Ending: Positive uplifting instrumental.\\n\\n"+
 "Use royalty-free or properly licensed music.");
}

function makeCalendar(){
 if(!topicCheck())return;
 const t=val("topic");
 let days=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"];
 show("calendar",days.map((d,i)=>
  d+": "+(i===0?"Main video: "+t:
  i===1?"Shorts: Introduction to "+t:
  i===2?"Behind the scenes":
  i===3?"Facts and tips about "+t:
  i===4?"Story video about "+t:
  i===5?"Audience questions":
  "Weekly highlights")).join("\\n\\n"));
}

function makeVillage(){
 const scenes=[
 "सुबह का सुंदर गांव और सूर्योदय।",
 "गांव के घर, बच्चे और पेड़-पौधे।",
 "गांव की रोजमर्रा की जिंदगी।",
 "किसानों की मेहनत, खेत और ट्रैक्टर।",
 "खूबसूरत गांव का सूर्यास्त।",
 "मेरा गांव, मेरी पहचान।"
 ];
 show("village",scenes.map((s,i)=>
  "Scene "+(i+1)+": "+s).join("\\n\\n"));
}

async function askAssistant(){
 const q=val("question");
 if(!q){alert("अपना सवाल लिखें।");return;}
 show("assistant","जवाब तैयार हो रहा है...");
 try{
  const r=await post("/assistant",{message:q,topic:val("topic")});
  show("assistant",r.reply);
 }catch(e){show("assistant",e.message);}
}
</script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "app": APP_NAME,
        "version": "2.0"
    })


@app.route("/generate", methods=["POST"])
def generate():
    try:
        data = request.get_json(silent=True) or {}
        channel = clean(data.get("channel"), 150)
        topic = clean(data.get("topic"), 1000)
        duration = str(data.get("duration", "1"))
        language = data.get("language", "Hindi")
        fmt = data.get("format", "Vertical 9:16")

        if not channel or not topic:
            return jsonify({"error": "Channel और Topic जरूरी हैं।"}), 400

        if duration not in DURATIONS:
            return jsonify({"error": "Invalid duration"}), 400

        if language not in ["Hindi", "English"]:
            return jsonify({"error": "Invalid language"}), 400

        if fmt not in ["Vertical 9:16", "Landscape 16:9"]:
            fmt = "Vertical 9:16"

        shots = make_scenes(channel, topic, duration, language, fmt)

        return jsonify({
            "success": True,
            "count": len(shots),
            "shots": shots
        })
    except Exception:
        logging.exception("Generate error")
        return jsonify({"error": "Script generation failed"}), 500


@app.route("/voice", methods=["POST"])
def voice():
    try:
        data = request.get_json(silent=True) or {}
        text = clean(data.get("text"), 20000)
        if not text:
            return jsonify({"error": "Voice text is required"}), 400

        audio = run_audio(
            text,
            get_voice(data.get("language"), data.get("gender"))
        )

        return send_file(
            io.BytesIO(audio),
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="voice.mp3"
        )
    except Exception:
        logging.exception("Voice error")
        return jsonify({"error": "MP3 generation failed. Check internet."}), 500


@app.route("/zip", methods=["POST"])
def download_zip():
    try:
        data = request.get_json(silent=True) or {}
        shots = data.get("shots", [])

        if not isinstance(shots, list) or not shots or len(shots) > 60:
            return jsonify({"error": "Generate 1 to 60 scenes first"}), 400

        voice = get_voice(data.get("language"), data.get("gender"))
        buffer = io.BytesIO()

        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for i, shot in enumerate(shots, 1):
                if not isinstance(shot, dict):
                    continue
                text = clean(shot.get("voice_text"), 5000)
                if not text:
                    continue
                audio = run_audio(text, voice)
                archive.writestr(f"scene_{i}.mp3", audio)

        buffer.seek(0)

        return send_file(
            buffer,
            mimetype="application/zip",
            as_attachment=True,
            download_name="youtube_scene_audio.zip"
        )
    except Exception:
        logging.exception("ZIP error")
        return jsonify({"error": "ZIP generation failed"}), 500


@app.route("/assistant", methods=["POST"])
def assistant():
    data = request.get_json(silent=True) or {}
    message = clean(data.get("message"), 1000)
    topic = clean(data.get("topic"), 500)

    if not message:
        return jsonify({"error": "Enter a question"}), 400

    lower = message.lower()

    if any(x in lower for x in ["script", "स्क्रिप्ट", "story", "कहानी"]):
        reply = (
            "Script बनाने के लिए Main Video Generator में Channel Name "
            "और Topic भरें। फिर Generate बटन दबाएं।"
        )
    elif any(x in lower for x in ["mp3", "voice", "आवाज", "ऑडियो"]):
        reply = (
            "पहले Scenes बनाएं। फिर अलग MP3 या Complete Voice MP3 "
            "डाउनलोड कर सकते हैं।"
        )
    elif any(x in lower for x in ["seo", "title", "टाइटल", "tags"]):
        reply = "YouTube SEO Studio खोलकर Title, Description और Tags बनाएं।"
    elif any(x in lower for x in ["village", "गांव", "गाँव"]):
        reply = "Village Story Mode में छह गांव के सीन तैयार कर सकते हैं।"
    else:
        reply = (
            "मैं YouTube AI Studio का फ्री टेम्पलेट आधारित सहायक हूं। "
            "आप Script, Scenes, Voice, Shorts और SEO टूल इस्तेमाल कर सकते हैं। "
            + ("आपका Topic: " + topic if topic else "")
        )

    return jsonify({"success": True, "reply": reply})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
