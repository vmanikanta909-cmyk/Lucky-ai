# Single Lucky AI project — combined modules

This is the single main app and ZIP for ongoing development. The main dashboard combines Lucky AI's 13-feature roadmap with the JARVIS-style assistant and social/market bot workflow, plus Gemini/Google OAuth/YouTube integration setup.

## One app entry point
- `main_gemini.py` + `index.html` + `static/app.js` + `static/style.css` are the unified app.
- Assistant, memory/history/tasks, future core/capability status, master coordinator and specialist bots, trends, video draft workflow, YouTube OAuth/upload/analytics/scheduler, backup, safe repair proposal, app builder planning, voice and Settings are available through the same dashboard.
- The earlier source ZIPs are included under `source_reference/` only for reference/history. They are not separate apps to launch; do not start their duplicate servers. Future feature work should be made in the unified main project and repacked into this same ZIP filename.

## Feature truth/status
See `FEATURE_STATUS.json` for implementation status and required external credentials. Several advanced functions are integration scaffolds or basic workflows, not fully autonomous production features. YouTube requires Google OAuth approval and enabled APIs; video rendering requires FFmpeg; browser speech support varies by device.
