# YouTube AI Studio PRO — Developer Documentation

## 1. Purpose and scope

This repository contains a single-file Flask application (`app.py`) with an HTML/JavaScript dashboard embedded in Python. It supports a lightweight creator workflow: project creation, scene planning, narration audio, prompt/planning utilities, clip upload and concatenation, and downloadable archives.

**Important distinction:** the current implementation is not a fully connected generative-AI production system. Most “AI” planning functions return deterministic templates. Provider environment variables are displayed as labels; they do not install or activate providers. The implemented external media integration is Edge TTS for speech synthesis. FFmpeg is used for concatenating uploaded video clips.

## 2. Requirements

- Python 3.10+ recommended.
- Flask.
- `edge-tts` for narration generation.
- Gunicorn for production WSGI serving.
- FFmpeg on the server's `PATH` for video merging.

Install Python dependencies:

```bash
pip install Flask edge-tts gunicorn
```

FFmpeg is a separate operating-system executable. Install it using the package manager or deployment mechanism for the host, then verify that `ffmpeg` is available on `PATH`.

## 3. Run the application

From the directory containing `app.py`:

```bash
python app.py
```

The development server listens on `0.0.0.0` and uses `PORT`, defaulting to `5000`.

For Gunicorn:

```bash
gunicorn app:app --bind 0.0.0.0:$PORT
```

`app` is the Flask application object. Do not enable Flask debug mode on a public deployment.

## 4. Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `PORT` | `5000` | Port used by the direct `python app.py` startup path. |
| `SECRET_KEY` | `youtube-ai-studio-local-secret-change-me` | Flask secret key. Set a unique persistent secret in deployment. |
| `TEXT_PROVIDER` | `template` | Provider label returned by status/agent responses. Does not connect an LLM. |
| `IMAGE_PROVIDER` | `not_configured` | Provider label returned by thumbnail prompt response/status. Does not render images. |
| `MUSIC_PROVIDER` | `not_configured` | Provider label returned by music planner/status. Does not generate music. |
| `VIDEO_PROVIDER` | `not_configured` | Provider label returned by status. No video-generation integration is implemented. |

Changing a provider label is not equivalent to configuring API credentials or implementing an integration.

## 5. Runtime storage

The application creates these directories next to `app.py` at import/startup:

| Directory | Purpose |
|---|---|
| `data/` | SQLite database. |
| `audio/` | Scene narration MP3 files. |
| `video/` | Uploaded video clips. |
| `images/` | Reserved project image storage; current routes do not generate image files. |
| `output/` | Merged videos and temporary FFmpeg concat list files. |
| `backups/` | Reserved backup directory; project backup downloads are assembled in memory. |
| `uploads/` | Reserved upload directory; current video upload route writes to `video/`. |

SQLite database: `data/youtube_studio.db`.

### Persistence and deployment

The project database and media are written to the local filesystem. On a host with an ephemeral filesystem, files may be lost when the service is replaced or restarted according to that host's lifecycle. Configure persistent storage and mount it appropriately if projects/media must survive deployments. Back up the SQLite database and media directories together.

The `PROJECTS` dictionary is only an in-process cache. SQLite is the persistent project store.

## 6. Dashboard workflow

1. Open `/` to load the dashboard.
2. Enter a channel name and topic, then choose duration, language, and voice.
3. Create a project. The server stores a project ID and generates a starter scene list.
4. Copy the project ID into the Scene Planner / Voice Studio section and load its scenes.
5. Generate one scene's audio or all non-empty scene audio. Audio uses Edge TTS.
6. Download the generated MP3 files as a ZIP.
7. Optionally upload video clips to the project and request a merge. Merging requires FFmpeg and compatible input clips.
8. Download the final MP4 or a project backup ZIP.

The prompt, SEO, Shorts, calendar, village story, agent, and music tools return planning text/data. They do not publish content to YouTube/Instagram or create image/music/video assets.

## 7. Project and scene behavior

### Duration mapping

The project generator maps the selected duration value to a fixed scene count:

| Request value | Dashboard label | Scene count |
|---|---:|---:|
| `1` | 1 minute | 6 |
| `3` | 3 minutes | 12 |
| `5` | 5 minutes | 20 |
| `10` | 10 minutes | 30 |

This is a scene-count mapping, not a guarantee of finished video duration. Scene narration is a short starter template and actual spoken duration depends on the text and TTS output.

The language value is stored in the project, but the generic `make_scenes` template text itself is English. The voice label selects a TTS voice independently of the stored language.

### Edge TTS voices

| Dashboard label | Edge TTS voice ID |
|---|---|
| Hindi Male | `hi-IN-MadhurNeural` |
| Hindi Female | `hi-IN-SwaraNeural` |
| English Male | `en-US-GuyNeural` |
| English Female | `en-US-JennyNeural` |

If `edge-tts` is unavailable or synthesis fails, the route returns an error payload. TTS also depends on the external Edge TTS service being reachable.

## 8. HTTP API reference

All JSON POST endpoints expect a JSON object with `Content-Type: application/json`, except `/upload-videos`, which uses multipart form data. Successful JSON responses generally include `success: true`; failures generally include `success: false` and `error`.

### Core project API

| Method and path | Input | Behavior / response |
|---|---|---|
| `POST /generate` | JSON: `topic` (aliases: `video_topic`, `title`, `prompt`), `channel` (alias `channel_name`), `duration`, `language`, `voice` | Creates a project, starter scenes, and a unique project ID. Duration is normalized to `1`, `3`, `5`, or `10`; invalid values become `1`. |
| `GET /projects` | None | Returns newest-first lightweight project summaries, not full scene data. |
| `GET /project/<project_id>` | Path ID | Returns the full saved project. Unknown IDs return 404. |
| `POST /project/<project_id>/delete` | Path ID | Deletes the project and its notes/agent tasks. |
| `GET /health` | None | Returns app/version, configured provider labels, and timestamp. This is not a deep health check. |
| `GET /api/status` | None | Returns feature names, agent count, voice labels, and stored project count. |

Example: create a project:

```bash
curl -X POST http://localhost:5000/generate \
  -H "Content-Type: application/json" \
  -d '{"channel":"Future Vision AI","topic":"AI in 2027","duration":"1","language":"English","voice":"English Female"}'
```

Example: list projects:

```bash
curl http://localhost:5000/projects
```

### Audio API

| Method and path | Input | Behavior / response |
|---|---|---|
| `POST /project/<project_id>/scene-audio` | JSON: `scene_number`; optional `voice` | Generates one scene MP3 and returns `audio_file` and `audio_url`. Scene number is 1-based. |
| `POST /project/<project_id>/generate-all-audio` | Optional JSON: `voice` | Generates audio for each non-empty scene; stops and returns an error if a scene fails. |
| `GET /audio/<filename>` | Path filename | Serves an audio file from `audio/`. |
| `GET /project/<project_id>/audio-zip` | Path ID | Downloads existing scene MP3s as a ZIP. Returns 404 if no usable audio files exist. |

Example:

```bash
curl -X POST http://localhost:5000/project/PROJECT_ID/scene-audio \
  -H "Content-Type: application/json" \
  -d '{"scene_number":1,"voice":"Hindi Male"}'
```

### Creator planning tools

These endpoints use deterministic templates and return JSON. Unless stated otherwise, pass `{"topic":"..."}`.

| Method and path | Additional input | Returned content |
|---|---|---|
| `POST /tools/thumbnail` | Topic | Thumbnail prompt text and configured image-provider label; no image file. |
| `POST /tools/image-prompt` | Topic | General image prompt text; no image file. |
| `POST /tools/seo` | Topic | Topic-derived title, description, tags, and hashtags. |
| `POST /tools/shorts` | Topic | 9:16 / 30–60 second starter script, caption, hashtags. |
| `POST /tools/music` | `mood` (default `Cinematic`) | Mood plan and provider label; no music file. |
| `POST /tools/calendar` | `days` (default 7; clamped to 1–30) | Date-stamped ideas alternating Short and Long Video. |
| `POST /tools/village` | Topic | Fixed six-scene Indian-village story template. |
| `POST /tools/assistant` | `question` or `message` (required) | Master Agent template acknowledgement. Empty message returns 400. |

Example:

```bash
curl -X POST http://localhost:5000/tools/seo \
  -H "Content-Type: application/json" \
  -d '{"topic":"AI in 2027"}'
```

### Agents and privacy notes

| Method and path | Input | Behavior |
|---|---|---|
| `GET /agents` | None | Returns the eight agent definitions. |
| `POST /agents/chat` | JSON: `message` or `question` (required), optional `agent` | Returns a template acknowledgement and records the task in SQLite. Unknown agent names resolve to Master Agent. |
| `GET /privacy/notes` | None | Returns up to the latest 100 privacy notes. |
| `POST /privacy/notes` | JSON: `category` (default `general`), `message` | Saves a privacy note. |

Agent aliases include `master`, `youtube`, `instagram`, `script`, `thumbnail`, `audio`, `video`, and `planning`.

### Video upload, merge, and backup

| Method and path | Input | Behavior |
|---|---|---|
| `POST /upload-videos` | Multipart: `project_id`, one or more files under `videos` | Accepts `.mp4`, `.mov`, `.webm`, `.mkv`; saves clips in `video/` and updates the project clip list. |
| `GET /video/<filename>` | Path filename | Serves an uploaded clip. |
| `POST /merge/<project_id>` | Path ID | Concatenates existing project clips using FFmpeg concat demuxer and `-c copy`. |
| `GET /download/<filename>` | Path filename | Downloads a final output file from `output/`. |
| `GET /project/<project_id>/backup` | Path ID | Downloads project JSON plus matching project-named files from `audio/`, `video/`, and `images/`. |

Video merge example:

```bash
curl -X POST http://localhost:5000/merge/PROJECT_ID
```

The merge route does not normalize or transcode clips. FFmpeg stream-copy concatenation can fail when clip streams/codecs/parameters differ. The route uses a 600-second subprocess timeout.

Upload limit: Flask is configured for a maximum request size of 500 MiB. The actual host/proxy may impose a lower limit.

## 9. Data contracts and implementation details

### Project JSON shape

A newly created project includes fields similar to:

```json
{
  "id": "generated-hex-id",
  "channel": "Future Vision AI",
  "topic": "AI in 2027",
  "title": "AI in 2027",
  "duration": "1",
  "language": "English",
  "voice": "English Female",
  "scenes": [
    {
      "scene_number": 1,
      "title": "Scene 1: AI in 2027",
      "text": "Welcome to scene 1. Today we are exploring AI in 2027. Let's discover something interesting together.",
      "image_prompt": "Cinematic realistic visual ...",
      "video_prompt": "Create a cinematic video scene ...",
      "audio_file": "",
      "video_file": ""
    }
  ],
  "videos": [],
  "video_clips": [],
  "status": "Created",
  "review_status": "Not reviewed",
  "upload_status": "Not uploaded"
}
```

The example is abbreviated to one scene; actual scene count follows the duration mapping above. Full project JSON is persisted in the `project_json` SQLite column so additional fields can round-trip without adding a database column for each field.

### SQLite tables

- `projects`: indexed by creation timestamp; stores searchable summary columns plus full project JSON.
- `notes`: project-associated notes.
- `agent_tasks`: agent name, task, result, status, and creation timestamp; indexed by project ID.
- `privacy_notes`: category and message with creation timestamp.

`init_database()` creates tables/indexes and adds `project_json` to older `projects` tables when missing.

### Filename and text normalization

`clean_text()` trims values and limits them to 10,000 characters. `safe_filename()` replaces characters outside `[A-Za-z0-9_.-]` with underscores and caps the result at 150 characters. These are basic normalization helpers, not a complete authorization system.

## 10. Browser dashboard implementation

The HTML/CSS/JavaScript dashboard is stored in `DASHBOARD_HTML` and served by `GET /`. Browser functions call the same-origin JSON API through the shared `api()` helper. The UI includes project generation/listing, scene loading, scene/all-audio generation, ZIP download, planning tools, agent chat, video upload/merge, backup, privacy notes, and health/status checks.

The dashboard does not include an automatic publishing integration. A successful project or planning response does not upload or publish content to a social platform.

## 11. Security, reliability, and known limitations

Before public or multi-user use:

1. Add authentication and per-user project authorization. Currently, anyone who can reach the service can call the exposed routes.
2. Replace the development fallback `SECRET_KEY` with a strong deployment secret.
3. Add CSRF protections if cookie-authenticated browser sessions are introduced.
4. Validate upload content beyond filename extension and consider malware scanning.
5. Enforce storage quotas and cleanup policies; user uploads can consume disk space.
6. Restrict download/serve access to assets belonging to the authenticated user.
7. Use persistent storage for SQLite and media on ephemeral hosting.
8. Add provider integrations explicitly; provider-label environment variables alone do not provide AI generation.
9. Consider a background job queue for long TTS/video tasks. The current Flask request waits synchronously for generation/merge.
10. Treat `/health` as a liveness endpoint only.

Additional behavior to be aware of:

- `generate_all_audio` processes scenes sequentially and stops at the first synthesis error.
- Audio ZIP export includes only scene files whose recorded file exists on disk.
- Project backup scans media directories for filenames containing the project ID.
- Uploaded clips replace the project's `video_clips` list on each upload request; prior files may remain on disk but no longer be listed in that project.
- The generic scene template does not expand its narration to match the nominal video duration.
- `language` is stored as project metadata but does not automatically rewrite generic scene narration.
- `GET /favicon.ico` returns an empty 204 response.

## 12. Suggested smoke tests

After startup, test:

```bash
curl http://localhost:5000/health
curl http://localhost:5000/api/status
curl -X POST http://localhost:5000/generate \
  -H "Content-Type: application/json" \
  -d '{"topic":"AI in 2027","duration":"1"}'
curl http://localhost:5000/projects
```

Then use the returned project ID to test project detail and audio generation. Audio tests require `edge-tts` and network access to the TTS service. Video merge tests require uploaded compatible clips and FFmpeg.

## 13. Source layout

The Python file is arranged in three labeled sections:

1. **Part 1 — Base setup, database, project persistence, agent definitions, privacy notes, and voice engine.**
2. **Part 2 — Scene/project generation, creator tools, agent APIs, uploads, FFmpeg merge, downloads, backups, and status APIs.**
3. **Part 3 — Embedded dashboard HTML/CSS/JavaScript and the home/startup routes.**

The source is intentionally kept as one deployable Python file. The companion documentation is separate so it can be read without affecting application execution.
