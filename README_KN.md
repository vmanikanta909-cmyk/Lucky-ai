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
- Add environment variables in Render dashboard (never in GitHub): `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `LUCKYAI_ADMIN_TOKEN`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `YOUTUBE_REDIRECT_URI`. Remove any old `GEMINI_MODEL=gemini-2.5-flash` override from Render Environment; this retired model is ignored by this build and the app reports the active model at `/api/health`.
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
- Self-repair: Gemini-generated, owner-reviewed patch proposal. Applying is protected by `LUCKYAI_ADMIN_TOKEN`, restricted to `main_gemini.py` and `integrations.py`, requires an explicit approval checkbox, creates a source backup, and performs a Python syntax check. It does not run shell commands, push to GitHub, or deploy automatically.

## Test commands
```bash
python -m py_compile main_gemini.py integrations.py
python -m unittest discover -s tests -v
node --check static/app.js
```

## Security and limitations
This package is integration-capable but needs your private API/OAuth configuration and consent. Public deployment should add authentication/rate limiting before exposing private memories, API usage, or upload controls. Do not commit `.env`, `youtube_token.json`, database files, or generated private media to GitHub. YouTube channel ID alone is not authorization; OAuth user consent is required. Video generation is a simple script-card draft; for full AI video/voice providers, add the provider API and billing credentials.

## App ಒಳಗಿನಿಂದ API / Google OAuth Setup
1. ಮೊದಲು Render Environment ನಲ್ಲಿ `LUCKYAI_ADMIN_TOKEN` ಎಂಬ ಹೆಸರಿನಲ್ಲಿ ಉದ್ದವಾದ random secret value ಸೇರಿಸಿ. ಈ secret ಅನ್ನು GitHub ಅಥವಾ ಯಾರಿಗೂ ಕಳುಹಿಸಬೇಡಿ.
2. Lucky AI ತೆರೆಯಿರಿ → **Settings** → **Owner security**; ಅದೇ owner token ನಮೂದಿಸಿ.
3. Gemini API key ಅನ್ನು ಅಗತ್ಯವಿದ್ದರೆ password field ನಲ್ಲಿ ಹಾಕಿ. ಈಗಾಗಲೇ Render Environment ನಲ್ಲಿ `GEMINI_API_KEY` ಇದ್ದರೆ ಮತ್ತೆ ಹಾಕಬೇಕಾಗಿಲ್ಲ.
4. YouTube ಬಳಸಬೇಕಾದರೆ Google Cloud Console ನ OAuth client JSON file upload ಮಾಡಿ (Web client JSON preferred), ಮತ್ತು Redirect URI `https://YOUR-HOST/api/youtube/callback` ಅನ್ನು Google Cloud Console ನಲ್ಲಿ ನಿಖರವಾಗಿ ಸೇರಿಸಿ.
5. **Save API / Google access** ಒತ್ತಿ. Owner token ಇಲ್ಲದೆ ಈ secret configuration endpoint ಕಾರ್ಯನಿರ್ವಹಿಸುವುದಿಲ್ಲ.
6. OAuth config ಬದಲಿಸಿದರೆ service restart ಮಾಡಿ. ನಂತರ **Connect YouTube / Google** ಒತ್ತಿ Google login ಮತ್ತು consent complete ಮಾಡಿ.
7. **Check integrations** ನಲ್ಲಿ Gemini, OAuth client, YouTube authorization, FFmpeg status ಪರಿಶೀಲಿಸಿ.

**Security:** Owner token protects credential configuration and self-repair endpoints. The rest of this app does not provide user accounts or full access control; deploy privately or add authentication/rate limiting before public use. API key, OAuth client secret, owner token, `.env`, `youtube_token.json`, and database files must never be committed to GitHub or put in a public ZIP.

## Self-Repair (owner approval required)
1. Render Environment ನಲ್ಲಿ `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`, ಮತ್ತು `LUCKYAI_ADMIN_TOKEN` ಇಡಿ.
2. Settings ನಲ್ಲಿ Owner security token ಹಾಕಿ.
3. Error log paste ಮಾಡಿ **Analyze error & prepare patch** ಒತ್ತಿ. Gemini `main_gemini.py` ಅಥವಾ `integrations.py` ಗಾಗಿ candidate diff ನೀಡಲು ಪ್ರಯತ್ನಿಸುತ್ತದೆ.
4. Diff ಅನ್ನು ಜಾಗರೂಕತೆಯಿಂದ ಪರಿಶೀಲಿಸಿ. ಸರಿಯೆಂದು ಖಚಿತವಾದಾಗ checkbox ಆಯ್ಕೆ ಮಾಡಿ **Apply approved patch** ಒತ್ತಿ.
5. Apply ಮೊದಲು source backup `repair_backups/` ನಲ್ಲಿ ಸೃಷ್ಟಿಸುತ್ತದೆ ಮತ್ತು Python syntax check ಮಾಡುತ್ತದೆ. ಇದು full test suite ಅನ್ನು production ನಲ್ಲಿ ಚಲಾಯಿಸುವುದಿಲ್ಲ; GitHub ಗೆ push ಅಥವಾ Render deploy ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಮಾಡುವುದಿಲ್ಲ.
6. Render filesystem ಬದಲಾವಣೆಗಳು redeploy/restart ನಂತರ ಉಳಿಯದೇ ಇರಬಹುದು. ಶಾಶ್ವತ fix ಮಾಡಲು reviewed patch ಅನ್ನು source control/GitHub ನಲ್ಲಿ commit ಮಾಡಿ ನಂತರ deploy ಮಾಡಿ.

**Model:** Default is `gemini-3.5-flash-lite`. If Render Environment still defines old `GEMINI_MODEL=gemini-2.5-flash` or `gemini-2.5-flash-lite`, this build falls back to `gemini-3.5-flash-lite`. Confirm active model in `/api/health` or Settings → Self-Repair status.
