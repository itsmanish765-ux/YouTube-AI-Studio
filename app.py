
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html>
<head>
<title>YouTube AI Studio</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {font-family:Arial;background:#101827;color:white;text-align:center;padding:25px}
.card {background:#1e293b;padding:22px;border-radius:15px;max-width:500px;margin:auto}
input,button {padding:13px;width:90%;margin:10px;border-radius:8px;border:0}
button {background:#ef4444;color:white;font-weight:bold}
</style>
</head>
<body>
<div class="card">
<h1>🎬 YouTube AI Studio</h1>
<p>Complete AI Powered YouTube Studio</p>
<input id="topic" placeholder="Enter your video topic">
<button onclick="generate()">Generate Video Idea</button>
<div id="result"></div>
</div>
<script>
async function generate(){
let topic=document.getElementById('topic').value;
let result=document.getElementById('result');
if(!topic){result.innerText="Please enter a topic";return;}
result.innerText="Generating...";
let r=await fetch('/generate',{
method:'POST',
headers:{'Content-Type':'application/json'},
body:JSON.stringify({topic:topic})
});
let data=await r.json();
result.innerText=data.result;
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
    data = request.get_json()
    topic = data.get("topic", "").strip()
    if not topic:
        return jsonify({"result": "Enter a topic first."})
    return jsonify({
        "result": "Your video topic: " + topic +
        "\\n\\nVideo idea created! AI API connection is the next step."
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
