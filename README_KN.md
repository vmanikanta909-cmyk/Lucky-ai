# Lucky AI — Integrations-Ready Final Package

FastAPI + web UI personal assistant. Includes Gemini chat, SQLite memory/tasks/history/backup, specialist bot planner, Google Trends RSS fetch, simple text-card MP4 draft rendering (FFmpeg required), YouTube OAuth connect, YouTube upload/Analytics API, and SQLite-backed scheduled upload queue.

## Windows local setup
1. Extract ZIP; install Python 3.10+ and FFmpeg (for video rendering).
2. In project folder, open Command Prompt and run:
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
3. Edit `.env`; add Gemini key and Google OAuth values only if you use these services. Do not publish `.env` or API keys.
4. Start: `uvicorn main_gemini:app --host 127.0.0.1 --port 8000`
5. Open `http://127.0.0.1:8000`; health check `/api/health`.

## Render deployment
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn main_gemini:app --host 0.0.0.0 --port $PORT`
- If project files are in a subfolder, set Render Root Directory to that folder. If they are at repo root, leave Root Directory empty.
- Add environment variables in Render dashboard (never in GitHub): `GEMINI_API_KEY`, `GEMINI_MODEL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `YOUTUBE_REDIRECT_URI`.
- Add a persistent disk and set `LUCKYAI_DB_PATH` to its mount path to retain SQLite DB and OAuth token across deploys. The OAuth token is stored locally in `youtube_token.json`; treat it as a secret.
- YouTube redirect URI must exactly match Render URL plus `/api/youtube/callback` and must be registered in Google Cloud OAuth client.

## Google / YouTube OAuth setup (owner must do once)
1. Google Cloud Console: create/select project; enable YouTube Data API v3 and YouTube Analytics API.
2. Configure OAuth consent screen and add your Google account as test user if app remains in Testing.
3. Create OAuth Client ID → Web application. Add exact Authorized redirect URI from `YOUTUBE_REDIRECT_URI`.
4. Copy Client ID and Client Secret into Render Environment Variables or local `.env`.
5. Restart service; Lucky AI Settings → Connect YouTube / Google; sign in and grant requested upload/read/analytics scopes.
6. Test `/api/youtube/status`; analytics button/refresh should show connected status.

## Features / how they work
- Gemini AI: live model response if key configured.
- Trends: `/api/trends?query=YouTube&region=US` retrieves Google Trends RSS, not a guaranteed niche-specific ranking.
- Video draft: UI sends title/script to `/api/video/render`; creates text-card MP4 in `media/` using Pillow and FFmpeg. It is a basic visual draft, not AI-generated footage, narration, or music.
- YouTube upload: `/api/youtube/upload` uses OAuth and uploads private by default; file must be inside project `media/` directory.
- Analytics: `/api/youtube/analytics?days=28` uses YouTube Analytics API and authorized channel.
- Schedule: UI/API queues SQLite schedule; a server polling worker uploads at target time and requests YouTube scheduled publication. Server must remain running and OAuth token valid. A free/inactive host may sleep, so punctual scheduling is not guaranteed there. Check schedule status endpoint `/api/youtube/schedules`.
- Bot chain: current specialist planner returns AI-generated content plan. It does not independently run trend→script→video→publish without owner action; the UI provides the integrations as separate steps.
- Backup: database backup/download endpoints. Back up OAuth token separately securely; never include it in a public ZIP.
- Self-repair: safe proposal only; no arbitrary code mutation/deployment.

## Test commands
```bash
python -m py_compile main_gemini.py integrations.py
python -m unittest discover -s tests -v
node --check static/app.js
```

## Security and limitations
This package is integration-capable but needs your private API/OAuth configuration and consent. Public deployment should add authentication/rate limiting before exposing private memories, API usage, or upload controls. Do not commit `.env`, `youtube_token.json`, database files, or generated private media to GitHub. YouTube channel ID alone is not authorization; OAuth user consent is required. Video generation is a simple script-card draft; for full AI video/voice providers, add the provider API and billing credentials.

## App ಒಳಗಿನಿಂದ API / Google OAuth Setup
1. Lucky AI ತೆರೆಯಿರಿ → **Settings** → **Upload / Integration Setup**.
2. Gemini API key ಅನ್ನು password field ನಲ್ಲಿ ಹಾಕಿ.
3. Google Cloud Console ನ OAuth client JSON file upload ಮಾಡಿ (Web client JSON preferred).
4. Redirect URI ಹಾಕಿ: `https://YOUR-HOST/api/youtube/callback` (local testing ಗೆ `http://127.0.0.1:8000/api/youtube/callback`). Google Cloud Console ನಲ್ಲಿ ಇದೇ URI ಸೇರಿಸಿರಬೇಕು.
5. **Save API / Google access** ಒತ್ತಿ. Secrets backend `.env` file ನಲ್ಲಿ ಮಾತ್ರ save ಆಗುತ್ತವೆ; UI ಗೆ ಮರಳಿ key/secret ತೋರಿಸುವುದಿಲ್ಲ.
6. OAuth config ಬದಲಿಸಿದರೆ server restart ಮಾಡಿ. ನಂತರ **Connect YouTube / Google** ಒತ್ತಿ Google login ಮತ್ತು consent complete ಮಾಡಿ.
7. **Check integrations** ನಲ್ಲಿ Gemini, OAuth client, YouTube authorization, FFmpeg status ಪರಿಶೀಲಿಸಿ.

**Security:** ಇದು owner-operated/private app setup. Public hosting ನಲ್ಲಿ login/authentication ಇಲ್ಲದೆ ಈ secret-upload settings ಅನ್ನು expose ಮಾಡಬೇಡಿ. API key ಅಥವಾ OAuth client secret ಅನ್ನು chat, public GitHub, ಅಥವಾ public ZIP ನಲ್ಲಿ ಹಾಕಬೇಡಿ. `.env` ಅನ್ನು `.gitignore` ಮೂಲಕ private ಆಗಿ ಇಡಲಾಗಿದೆ.
