"""Quick local API smoke tests; run with: python -m unittest discover -s tests -v"""
import os
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
import main_gemini as main

class LuckyAITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        main.DB = Path(self.tmp.name) / "test.db"
        self.client = TestClient(main.app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_health_and_home(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_memory_create_list_delete(self):
        self.assertEqual(self.client.post("/api/memory", json={"content":"Test memory"}).status_code, 200)
        rows = self.client.get("/api/memory").json()
        self.assertEqual(rows[0]["content"], "Test memory")
        self.assertEqual(self.client.delete(f"/api/memory/{rows[0]['id']}").status_code, 200)
        self.assertEqual(self.client.get("/api/memory").json(), [])

    def test_task_create_and_toggle(self):
        self.assertEqual(self.client.post("/api/tasks", json={"title":"Test task"}).status_code, 200)
        task = self.client.get("/api/tasks").json()[0]
        self.assertEqual(task["done"], 0)
        self.assertEqual(self.client.patch(f"/api/tasks/{task['id']}").status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").json()[0]["done"], 1)

    def test_bot_plan_without_key_is_honest_fallback(self):
        old = os.environ.pop("GEMINI_API_KEY", None)
        try:
            r = self.client.post("/api/bots/plan", json={"request":"Prepare a short video","platform":"YouTube","bot":"script"})
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.json()["published"])
            self.assertIn("API key", r.json()["answer"])
        finally:
            if old is not None: os.environ["GEMINI_API_KEY"] = old

    def test_backup_can_be_downloaded(self):
        r = self.client.post("/api/backup")
        self.assertEqual(r.status_code, 200)
        name = r.json()["file"]
        downloaded = self.client.get(r.json()["download_url"])
        self.assertEqual(downloaded.status_code, 200)
        self.assertTrue(downloaded.content.startswith(b"SQLite format 3"))

    def test_integrations_status_endpoint(self):
        r = self.client.get("/api/integrations/status")
        self.assertEqual(r.status_code, 200)
        self.assertIn("google_oauth", r.json())
        self.assertIn("ffmpeg", r.json())

    def test_integration_config_rejects_invalid_oauth_json(self):
        old = os.environ.get("LUCKYAI_ADMIN_TOKEN")
        os.environ["LUCKYAI_ADMIN_TOKEN"] = "test-owner-token"
        try:
            r = self.client.post("/api/integrations/configure", headers={"X-Admin-Token":"test-owner-token"}, json={"google_oauth_json":"not-json"})
            self.assertEqual(r.status_code, 400)
        finally:
            if old is None:
                os.environ.pop("LUCKYAI_ADMIN_TOKEN", None)
            else:
                os.environ["LUCKYAI_ADMIN_TOKEN"] = old

    def test_invalid_backup_name_rejected(self):
        self.assertEqual(self.client.get("/api/backup/download/badname.db").status_code, 400)


    def test_static_assets_are_served(self):
        self.assertEqual(self.client.get("/static/app.js").status_code, 200)
        self.assertEqual(self.client.get("/static/style.css").status_code, 200)

    def test_health_reports_flash_lite_default_and_ignores_retired_25_override(self):
        old = os.environ.get("GEMINI_MODEL")
        try:
            os.environ["GEMINI_MODEL"] = "gemini-2.5-flash"
            self.assertEqual(self.client.get("/api/health").json()["gemini_model"], "gemini-3.5-flash-lite")
        finally:
            if old is None:
                os.environ.pop("GEMINI_MODEL", None)
            else:
                os.environ["GEMINI_MODEL"] = old

    def test_repair_endpoints_require_owner_token(self):
        old = os.environ.get("LUCKYAI_ADMIN_TOKEN")
        os.environ["LUCKYAI_ADMIN_TOKEN"] = "test-owner-token"
        try:
            r = self.client.post("/api/repair/propose", json={"error_log": "sample traceback"})
            self.assertEqual(r.status_code, 401)
            r = self.client.post("/api/repair/propose", headers={"X-Admin-Token": "wrong"}, json={"error_log": "sample traceback"})
            self.assertEqual(r.status_code, 401)
            r = self.client.post("/api/repair/apply", headers={"X-Admin-Token": "test-owner-token"}, json={"repair_id": "missing", "owner_approved": True})
            self.assertEqual(r.status_code, 404)
        finally:
            if old is None:
                os.environ.pop("LUCKYAI_ADMIN_TOKEN", None)
            else:
                os.environ["LUCKYAI_ADMIN_TOKEN"] = old

    def test_integration_secret_configuration_requires_owner_token(self):
        old = os.environ.get("LUCKYAI_ADMIN_TOKEN")
        os.environ["LUCKYAI_ADMIN_TOKEN"] = "test-owner-token"
        try:
            r = self.client.post("/api/integrations/configure", json={"google_oauth_json": "not-json"})
            self.assertEqual(r.status_code, 401)
            r = self.client.post("/api/integrations/configure", headers={"X-Admin-Token": "test-owner-token"}, json={"google_oauth_json": "not-json"})
            self.assertEqual(r.status_code, 400)
        finally:
            if old is None:
                os.environ.pop("LUCKYAI_ADMIN_TOKEN", None)
            else:
                os.environ["LUCKYAI_ADMIN_TOKEN"] = old

    def test_repair_status_explains_configuration(self):
        r = self.client.get("/api/repair/status")
        self.assertEqual(r.status_code, 200)
        self.assertIn("owner_token_configured", r.json())
        self.assertIn("gemini_model", r.json())


    def test_unified_diff_applies_only_matching_context(self):
        original = 'def hello():\n    return "old"\n'
        patch = '--- a/main_gemini.py\n+++ b/main_gemini.py\n@@ -1,2 +1,2 @@\n def hello():\n-    return "old"\n+    return "new"\n'
        self.assertEqual(main.apply_unified_diff(original, patch), 'def hello():\n    return "new"\n')

if __name__ == "__main__":
    unittest.main()
