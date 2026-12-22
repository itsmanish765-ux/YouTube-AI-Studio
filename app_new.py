
from flask import Flask, request, jsonify, render_template_string
import os
import json
from openai import OpenAI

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
#result{white-space:pre-wrap;line-height:1.6;margin-top:20px;overflow-wrap:anywhere}
</style>
</head>
<body>
<div class="card">
<h1>🎬 YouTube AI Studio</h1>
<p>Global AI Video Creator</p>

<label>Video Topic</label>
<input id="topic" placeholder="Example: The Mystery of the Lost City">

<label>Video Type</label>
<select id="mode">
<option>Shorts (30-60 seconds)</option>
<option>Full Video (8-12 minutes)</option>
</select>

<label>Category</label>
<select id="category">
<option>Mystery & Stories</option>
<option>Horror Fiction</option>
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

<button onclick="generate()">✨ Generate Complete Video Plan</button>
<div id="result"></div>
</div>

<script>
async function generate(){
let topic=document.getElementById("topic").value.trim();
let result=document.getElementById("result");
if(!topic){result.innerText="Please enter a video topic.";return;}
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
result.innerText=data.result || data.error || "Something went wrong.";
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

    if not topic:
        return jsonify({"error": "Please enter a topic."}), 400

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return jsonify({
            "result": "Website is working! AI generation needs an OPENAI_API_KEY configured in Render Environment."
        })

    try:
        client = OpenAI(api_key=api_key)

        prompt = f"""
Create a complete YouTube production plan in natural, engaging English.

Topic: {topic}
Video type: {data.get('mode')}
Category: {data.get('category')}
Target audience: {data.get('audience')}
Style: {data.get('style')}

Include:
1. Catchy SEO-friendly YouTube title.
2. Strong opening hook.
3. Complete original English voice-over script.
4. Scene-by-scene breakdown with visual prompts.
5. Background music and sound effect suggestions.
6. Thumbnail concept and thumbnail text.
7. SEO description.
8. Relevant search tags and hashtags.
9. Audience engagement question and call to action.

For Shorts, keep the script suitable for 30-60 seconds.
For Full Videos, structure it for 8-12 minutes.
Use culturally understandable English for the selected audience.
For mystery or horror, use fictional storytelling unless facts are verified.
Do not invent real-world facts.
"""

        answer = client.responses.create(
            model="gpt-4.1-mini",
            input=prompt
        )

        return jsonify({"result": answer.output_text})

    except Exception as e:
        return jsonify({
            "error": "AI generation failed. Check the Render environment and API configuration."
        }), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
