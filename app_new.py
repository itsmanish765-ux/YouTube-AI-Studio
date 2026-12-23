
@app.route("/generate_voice", methods=["POST"])
def generate_voice():
    data = request.get_json(silent=True) or {}

    text = str(data.get("text") or "").strip()
    voice = str(data.get("voice") or "hi-IN-MadhurNeural").strip()

    allowed_voices = {
        "en-US-GuyNeural",
        "en-US-JennyNeural",
        "hi-IN-MadhurNeural",
        "hi-IN-SwaraNeural",
    }

    if not text:
        return jsonify({
            "error": "Please enter a voice-over script."
        }), 400

    if len(text) > 5000:
        return jsonify({
            "error": "Script is too long. Maximum 5000 characters allowed."
        }), 400

    if voice not in allowed_voices:
        return jsonify({
            "error": "Selected voice is not supported."
        }), 400

    audio_file = io.BytesIO()

    async def create_audio():
        communicate = edge_tts.Communicate(text, voice)

        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])

    try:
        asyncio.run(create_audio())
        audio_file.seek(0)

        if audio_file.getbuffer().nbytes == 0:
            return jsonify({
                "error": "No audio was generated."
            }), 500

        return send_file(
            audio_file,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="YouTube_AI_Voice.mp3",
        )

    except Exception:
        app.logger.exception("Voice generation failed")

        return jsonify({
            "error": "Voice generation failed. Please try again."
        }), 500
