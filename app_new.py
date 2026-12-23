from flask import Flask, request, jsonify, send_file
import asyncio
import io
import json
import edge_tts

app = Flask(__name__)

DEFAULT_SCRIPT = """A beautiful day begins in an Indian village.
Golden sunlight touches the green fields and village homes.
Farmers work hard in their fields with dedication.
Children play and neighbours share happy moments.
Birds fly above the trees in the fresh countryside air.
As evening arrives, the golden sun sets behind the fields.
My village, my pride, my identity."""

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube AI Studio</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#101827;color:#f7f9fc;font-family:Arial,sans-serif;padding:16px}
.wrap{max-width:900px;margin:auto}
h1{font-size:27px;margin:8px 0;color:#fff}
.sub{color:#b9c5d6;margin:0 0 20px}
.card{background:#1b293b;border:1px solid #34445b;border-radius:14px;padding:16px;margin:14px 0}
h2{font-size:19px;margin:0 0 12px}
label{display:block;margin:12px 0 6px;color:#dbe5f2}
input,textarea,select{width:100%;padding:12px;border-radius:9px;border:1px solid #52647d;background:#0f1928;color:white;font-size:16px}
textarea{min-height:145px;resize:vertical;line-height:1.5}
button,.download{display:inline-block;border:0;border-radius:9px;background:#2f80ed;color:white;padding:12px 15px;font-size:15px;font-weight:bold;margin:10px 7px 0 0;text-decoration:none;cursor:pointer}
button.secondary{background:#43536a}
button:disabled{opacity:.6;cursor:wait}
.scene{background:#111d2c;border:1px solid #3a4b63;border-radius:10px;padding:12px;margin:10px 0}
.scene h3{margin:0 0 8px;font-size:15px;color:#8fc4ff}
.scene p{white-space:pre-wrap;line-height:1.45;margin:0}
.small{font-size:13px;color:#aebbd0}
#status{min-height:22px;color:#9bd3a8;margin-top:10px}
audio{width:100%;margin-top:12px}
.check{display:flex;gap:9px;align-items:center}
.check input{width:auto}
@media(max-width:520px){body{padding:10px}.card{padding:13px}h1{font-size:23px}button,.download{width:100%;margin-right:0}}
</style>
</head>
<body>
<div class="wrap">
  <h1>🎬 YouTube AI Studio</h1>
  <p class="sub">Create your village video plan, scene prompts and voice-over MP3.</p>

  <section class="card">
    <h2>1. Video Plan – Six Scenes</h2>
    <label for="topic">Video topic</label>
    <input id="topic" value="Indian Village Life" placeholder="Enter your video topic">
    <button type="button" onclick="makePlan()">Generate Scene Plan</button>
    <button type="button" class="secondary" onclick="downloadPrompts()">Download All Scene Prompts</button>
    <div id="scenes"></div>
  </section>

  <section class="card">
    <h2>2. Voice Over Studio</h2>
    <label for="script">Voice-over script</label>
    <textarea id="script"></textarea>
    <label for="voice">Choose voice</label>
    <select id="voice">
      <option value="en-US-GuyNeural" selected>American English – Male</option>
      <option value="en-US-JennyNeural">American English – Female</option>
      <option value="hi-IN-MadhurNeural">Hindi – Male</option>
      <option value="hi-IN-SwaraNeural">Hindi – Female</option>
    </select>
    <label class="check"><input type="checkbox" id="addCta"> Add a like/subscribe line at the end</label>
    <label for="cta">Optional closing line</label>
    <input id="cta" value="Like and subscribe for more amazing village stories.">
    <button type="button" id="voiceBtn" onclick="makeVoice()">Generate Voice MP3</button>
    <div id="status" role="status"></div>
    <audio id="audio" controls hidden></audio>
    <a id="downloadAudio" class="download" hidden>Download Voice MP3</a>
  </section>

  <section class="card">
    <h2>3. YouTube Details</h2>
    <label for="ytTitle">Video title</label>
    <input id="ytTitle" value="Beautiful Indian Village Life | My Village Stories">
    <label for="ytDescription">Description</label>
    <textarea id="ytDescription">Experience the beauty of Indian village life, green fields, hardworking farmers and peaceful sunsets.</textarea>
    <label for="ytTags">Hashtags</label>
    <input id="ytTags" value="#IndianVillage #VillageLife #MyVillageStories #Farming">
    <button type="button" onclick="copyDetails()">Copy YouTube Details</button>
  </section>
  <p class="small">Note: This studio creates scene prompts and voice-over audio. It does not render complete video clips yet.</p>
</div>

<script>
const defaultScript = __DEFAULT_SCRIPT__;

const sceneData = [
  {
    name:"SCENE 1 – MORNING",
    prompt:"A peaceful Indian village at sunrise, golden sunlight slowly spreading over small village houses, soft morning mist, birds flying across the sky, cinematic realistic documentary style, vertical 9:16, smooth slow camera movement, natural warm light, 4K, no text, no watermark."
  },
  {
    name:"SCENE 2 – GREEN FIELDS",
    prompt:"Wide beautiful green agricultural fields in an Indian village, gentle breeze moving the crops, a narrow path through the fields, distant trees and blue sky, cinematic realistic look, vertical 9:16, slow drone-style camera movement, natural colors, 4K, no text, no watermark."
  },
  {
    name:"SCENE 3 – FARMERS",
    prompt:"Hardworking Indian farmers working in rich green fields with a tractor nearby, authentic rural farming atmosphere, soil and crops visible, respectful documentary style, vertical 9:16, smooth tracking camera movement, realistic natural daylight, 4K, no text, no watermark."
  },
  {
    name:"SCENE 4 – VILLAGE LIFE",
    prompt:"Beautiful everyday village life in India, traditional homes, a village lane, neighbours greeting each other and children playing in the distance, warm authentic atmosphere, cinematic realism, vertical 9:16, gentle camera movement, 4K, no text, no watermark."
  },
  {
    name:"SCENE 5 – NATURE",
    prompt:"Peaceful Indian countryside nature, large green trees, birds resting on branches, a calm pond and fresh rural surroundings, soft sunlight, cinematic realistic photography, vertical 9:16, slow smooth camera pan, 4K, no text, no watermark."
  },
  {
    name:"SCENE 6 – SUNSET",
    prompt:"A beautiful golden sunset over an Indian village and green fields, warm orange sky behind distant trees and village rooftops, peaceful emotional ending, cinematic realistic style, vertical 9:16, slow pull-back camera movement, 4K, no text, no watermark."
  }
];

let currentPrompts = [];

function escapeHtml(value){
  return String(value).replace(/[&<>"']/g, function(ch){
    return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch];
  });
}

function makePlan(){
  const topic = document.getElementById("topic").value.trim() || "Indian Village Life";
  currentPrompts = sceneData.map((scene, index) => ({
    name: scene.name,
    prompt: scene.prompt.replaceAll("Indian village", topic).replaceAll("Indian Village", topic)
  }));
  const container = document.getElementById("scenes");
  container.innerHTML = currentPrompts.map((scene, index) => `
    <div class="scene">
      <h3>${escapeHtml(scene.name)}</h3>
      <p>${escapeHtml(scene.prompt)}</p>
      <button type="button" class="secondary" onclick="copyScene(${index})">Copy This Scene</button>
    </div>
  `).join("");
  document.getElementById("script").value = defaultScript;
  document.getElementById("status").textContent = "Six scene prompts are ready.";
}

async function copyText(text){
  try{
    await navigator.clipboard.writeText(text);
    document.getElementById("status").textContent = "Copied successfully.";
  }catch(error){
    const box = document.createElement("textarea");
    box.value = text;
    document.body.appendChild(box);
    box.select();
    document.execCommand("copy");
    box.remove();
    document.getElementById("status").textContent = "Copied.";
  }
}

function copyScene(index){
  if(currentPrompts[index]) copyText(currentPrompts[index].prompt);
}

function downloadPrompts(){
  if(!currentPrompts.length) makePlan();
  const content = currentPrompts.map((scene, i) => scene.name + "\n" + scene.prompt).join("\n\n");
  const blob = new Blob([content], {type:"text/plain;charset=utf-8"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "YouTube_AI_Scene_Prompts.txt";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  document.getElementById("status").textContent = "Scene prompts downloaded.";
}

async function makeVoice(){
  const button = document.getElementById("voiceBtn");
  const status = document.getElementById("status");
  const audio = document.getElementById("audio");
  const download = document.getElementById("downloadAudio");
  let text = document.getElementById("script").value.trim();
  const voice = document.getElementById("voice").value;

  if(document.getElementById("addCta").checked){
    const cta = document.getElementById("cta").value.trim();
    if(cta) text += "\n\n" + cta;
  }
  if(!text){
    status.textContent = "Please enter your voice-over script.";
    return;
  }

  button.disabled = true;
  button.textContent = "Generating...";
  status.textContent = "Please wait while your voice MP3 is created.";
  audio.hidden = true;
  download.hidden = true;

  try{
    const response = await fetch("/generate_voice", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({text:text, voice:voice})
    });

    if(!response.ok){
      let message = "Voice generation failed. Please try again.";
      try{
        const errorData = await response.json();
        if(errorData.error) message = errorData.error;
      }catch(ignore){}
      throw new Error(message);
    }

    const blob = await response.blob();
    if(!blob.size) throw new Error("The MP3 file is empty. Please try again.");

    const audioUrl = URL.createObjectURL(blob);
    audio.src = audioUrl;
    audio.hidden = false;
    download.href = audioUrl;
    download.download = "YouTube_AI_Voice.mp3";
    download.textContent = "⬇ Download Voice MP3";
    download.hidden = false;
    status.textContent = "Your voice MP3 is ready. You can play it or download it.";
  }catch(error){
    status.textContent = "Error: " + error.message;
  }finally{
    button.disabled = false;
    button.textContent = "Generate Voice MP3";
  }
}

function copyDetails(){
  const details =
    "Title: " + document.getElementById("ytTitle").value +
    "\n\nDescription: " + document.getElementById("ytDescription").value +
    "\n\nHashtags: " + document.getElementById("ytTags").value;
  copyText(details);
}

window.addEventListener("DOMContentLoaded", function(){
  try{
    makePlan();
    console.log("YouTube AI Studio Ready");
  }catch(error){
    document.getElementById("status").textContent = "Error: " + error.message;
  }
});
</script>
</body>
</html>
"""

HTML = HTML.replace("__DEFAULT_SCRIPT__", json.dumps(DEFAULT_SCRIPT))


@app.route("/")
def home():
    return HTML


@app.route("/health")
def health():
    return jsonify({"status": "ok", "app": "YouTube AI Studio"})


@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()
    voice = str(data.get("voice") or "en-US-GuyNeural").strip()

    allowed_voices = {
        "en-US-GuyNeural",
        "en-US-JennyNeural",
        "hi-IN-MadhurNeural",
        "hi-IN-SwaraNeural",
    }

    if not text:
        return jsonify({"error": "Please enter a voice-over script."}), 400
    if len(text) > 5000:
        return jsonify({"error": "Script is too long. Please keep it under 5000 characters."}), 400
    if voice not in allowed_voices:
        return jsonify({"error": "Selected voice is not supported."}), 400

    audio_file = io.BytesIO()

    async def create_audio():
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(audio_file)

    try:
        asyncio.run(create_audio())
        audio_file.seek(0)
        return send_file(
            audio_file,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="YouTube_AI_Voice.mp3",
        )
    except Exception:
        app.logger.exception("Voice generation failed")
        return jsonify({"error": "Voice generation failed. Please try again in a moment."}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
