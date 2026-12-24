
# ============================================
# YOUTUBE AI STUDIO - ADVANCED VOICE GENERATOR
# Hindi + English Text To Speech
# MP3 Audio Download
# ============================================

import asyncio
import io
import logging
import re
import edge_tts

from flask import request, jsonify, send_file

# Voice Generator Settings
VOICE_TIMEOUT = 90
MAX_SCRIPT_LENGTH = 5000
MAX_AUDIO_SIZE = 15 * 1024 * 1024

# Supported AI Voices
ALLOWED_VOICES = {
    "en-US-GuyNeural",
    "en-US-JennyNeural",
    "hi-IN-MadhurNeural",
    "hi-IN-SwaraNeural",
}

# Default Voice
DEFAULT_VOICE = "hi-IN-MadhurNeural"


def voice_error(message, status=400):
    """Return a standard JSON error response."""
    return jsonify({
        "success": False,
        "error": message
    }), status


def validate_voice_text(value, default):
    """Validate and clean voice settings."""
    if value is None:
        return default

    value = str(value).strip()

    if not value:
        return default

    return value


def validate_audio_setting(value, default=0):
    """Keep audio settings within safe limits."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default

    return max(-50, min(50, number))


async def create_voice_audio(
    text,
    voice,
    rate,
    pitch,
    volume
):
    """Generate MP3 audio using Edge TTS."""

    audio_data = io.BytesIO()

    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=f"{rate:+d}%",
        pitch=f"{pitch:+d}Hz",
        volume=f"{volume:+d}%"
    )

    async for chunk in communicate.stream():

        if chunk["type"] == "audio":

            audio_data.write(chunk["data"])

            if audio_data.tell() > MAX_AUDIO_SIZE:
                raise ValueError("Generated audio is too large.")

    audio_data.seek(0)

    return audio_data


@app.route("/generate_voice", methods=["POST"])
def generate_voice():

    # ----------------------------------------
    # STEP 1 - Read incoming request
    # ----------------------------------------

    try:
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return voice_error(
                "Invalid request. Please send JSON data.",
                400
            )

        # ------------------------------------
        # STEP 2 - Read script and voice
        # ------------------------------------

        text = str(data.get("text") or "").strip()

        voice = validate_voice_text(
            data.get("voice"),
            DEFAULT_VOICE
        )

        # ------------------------------------
        # STEP 3 - Check empty script
        # ------------------------------------

        if not text:
            return voice_error(
                "Please enter a voice-over script.",
                400
            )

        # ------------------------------------
        # STEP 4 - Check script length
        # ------------------------------------

        if len(text) > MAX_SCRIPT_LENGTH:
            return voice_error(
                "Script is too long. Maximum 5000 characters allowed.",
                400
            )

        # ------------------------------------
        # STEP 5 - Check supported voice
        # ------------------------------------

        if voice not in ALLOWED_VOICES:
            return voice_error(
                "Selected voice is not supported.",
                400
            )

        # ------------------------------------
        # STEP 6 - Audio customization
        # ------------------------------------

        rate = validate_audio_setting(
            data.get("rate", 0)
        )

        pitch = validate_audio_setting(
            data.get("pitch", 0)
        )

        volume = validate_audio_setting(
            data.get("volume", 0)
        )

        # ------------------------------------
        # STEP 7 - Prepare audio generation
        # ------------------------------------

        audio_file = asyncio.run(
            asyncio.wait_for(
                create_voice_audio(
                    text=text,
                    voice=voice,
                    rate=rate,
                    pitch=pitch,
                    volume=volume
                ),
                timeout=VOICE_TIMEOUT
            )
        )

        # ------------------------------------
        # STEP 8 - Check generated audio
        # ------------------------------------

        audio_size = audio_file.getbuffer().nbytes

        if audio_size == 0:
            return voice_error(
                "No audio was generated. Please try again.",
                500
            )

        if audio_size > MAX_AUDIO_SIZE:
            return voice_error(
                "Generated audio exceeds the allowed size.",
                500
            )

        # ------------------------------------
        # STEP 9 - Reset audio position
        # ------------------------------------

        audio_file.seek(0)

        # ------------------------------------
        # STEP 10 - Send MP3 download
        # ------------------------------------

        response = send_file(
            audio_file,
            mimetype="audio/mpeg",
            as_attachment=True,
            download_name="YouTube_AI_Voice.mp3"
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"

        return response

    # ----------------------------------------
    # STEP 11 - Handle timeout errors
    # ----------------------------------------

    except asyncio.TimeoutError:

        app.logger.warning(
            "Voice generation timed out."
        )

        return voice_error(
            "Voice generation timed out. Please try again.",
            504
        )

    # ----------------------------------------
    # STEP 12 - Handle missing audio
    # ----------------------------------------

    except ValueError as error:

        app.logger.warning(
            "Voice generation validation error: %s",
            error
        )

        return voice_error(
            str(error),
            400
        )

    # ----------------------------------------
    # STEP 13 - Handle connection errors
    # ----------------------------------------

    except ConnectionError:

        app.logger.exception(
            "Voice service connection failed."
        )

        return voice_error(
            "Voice service connection failed. Please try again.",
            502
        )

    # ----------------------------------------
    # STEP 14 - Handle unexpected errors
    # ----------------------------------------

    except Exception:

        app.logger.exception(
            "Voice generation failed."
        )

        return voice_error(
            "Voice generation failed. Please try again.",
            500
        )

# ============================================
# END OF ADVANCED VOICE GENERATOR
# ============================================
