import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from flask import Flask, jsonify, session

from spatial_assessment import register_spatial_assessment
from spatial_assessment.mct_results import MctSourceError, mean_item_seconds, read_mct_results


class MctAccessTest(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test-signing-key"
        self.client = self.app.test_client()

        def require_teacher():
            if not session.get("user_id"):
                return None, jsonify(error="login_required"), 401
            if session.get("role") not in ("teacher", "admin"):
                return None, jsonify(error="forbidden"), 403
            return {"role": session["role"]}, None, 200

        register_spatial_assessment(self.app, require_teacher, require_teacher)
        environment = patch.dict(os.environ, {
            "MCT_BOARD_PASSCODE": "a-test-only-mct-passcode",
            "SPATIAL_BOARD_ENDPOINT": "https://test-source.example",
            "SPATIAL_BOARD_PUBLISHABLE_KEY": "wbpk_test",
        })
        environment.start()
        self.addCleanup(environment.stop)

    def sign_in_as(self, role, user_id=10):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = user_id
            browser_session["role"] = role

    def get_results(self):
        return self.client.get("/spatial-assessment/mct/results")

    def unlock(self, passcode="a-test-only-mct-passcode"):
        return self.client.post("/spatial-assessment/mct/unlock", json={"passcode": passcode})

    def test_final_analysis_assets_are_limited_to_teaching_roles(self):
        modules = ("final-analysis.js", "final-board.js", "final-charts.js", "final-import.js")
        for role, expected in ((None, 401), ("student", 403), ("teacher", 200), ("admin", 200)):
            if role:
                self.sign_in_as(role)
            for module in modules:
                with self.subTest(role=role, module=module):
                    with self.client.get("/spatial-assessment/" + module) as response:
                        self.assertEqual(response.status_code, expected)
                        self.assertIn("no-store", response.headers.get("Cache-Control", ""))

    def test_anonymous_and_student_cannot_unlock_or_read(self):
        self.assertEqual(self.unlock().status_code, 401)
        self.assertEqual(self.get_results().status_code, 401)
        self.sign_in_as("student")
        self.assertEqual(self.unlock().status_code, 403)
        self.assertEqual(self.get_results().status_code, 403)

    @patch("spatial_assessment.read_mct_results", return_value=[{"part": "mct", "name": "测试学生"}])
    def test_teacher_needs_passcode_and_can_lock_again(self, read_results):
        self.sign_in_as("teacher")
        locked = self.get_results()
        self.assertEqual(locked.status_code, 423)
        self.assertEqual(locked.json["code"], "passcode_required")
        self.assertEqual(self.unlock("incorrect").status_code, 403)
        read_results.assert_not_called()
        self.assertEqual(self.unlock().status_code, 200)
        response = self.get_results()
        self.assertEqual(response.json, {"rows": [{"part": "mct", "name": "测试学生"}]})
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(self.client.post("/spatial-assessment/mct/lock", json={}).status_code, 200)
        self.assertEqual(self.get_results().status_code, 423)
        read_results.assert_called_once()

    def test_admin_grant_expires_and_is_bound_to_account_and_passcode(self):
        self.sign_in_as("admin")
        with patch("spatial_assessment.time", return_value=1000):
            self.assertEqual(self.unlock().status_code, 200)
        with patch("spatial_assessment.time", return_value=1000 + 8 * 60 * 60):
            self.assertEqual(self.get_results().status_code, 423)
        self.assertEqual(self.unlock().status_code, 200)
        self.sign_in_as("admin", user_id=11)
        self.assertEqual(self.get_results().status_code, 423)
        self.assertEqual(self.unlock().status_code, 200)
        with patch.dict(os.environ, {"MCT_BOARD_PASSCODE": "replacement-test-passcode"}):
            self.assertEqual(self.get_results().status_code, 423)

    def test_missing_passcode_fails_closed(self):
        self.sign_in_as("teacher")
        with patch.dict(os.environ, {"MCT_BOARD_PASSCODE": ""}):
            self.assertEqual(self.unlock().status_code, 503)
            self.assertEqual(self.get_results().status_code, 503)

    @patch("spatial_assessment.read_mct_results", side_effect=MctSourceError("source_forbidden"))
    def test_cloud_permission_failure_does_not_return_grades(self, read_results):
        self.sign_in_as("teacher")
        self.assertEqual(self.unlock().status_code, 200)
        response = self.get_results()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json, {"code": "source_forbidden"})
        read_results.assert_called_once()


class MctResultsTest(unittest.TestCase):
    def test_incomplete_or_invalid_item_timings_do_not_produce_a_mean(self):
        trial = {"no": 1, "item_id": "a", "rt_ms": 1000}
        for total, trials in (
            (None, [trial]), (True, [trial]), (0, []), (2, None), (2, [trial]),
            (1, [trial, {"rt_ms": 123}]), (2, [trial, None]), (2, [trial, {}]),
            (2, [trial, {"no": "1", "item_id": "b", "rt_ms": 500}]),
            (2, [trial, {"no": 2, "item_id": "a", "rt_ms": 500}]),
        ):
            with self.subTest(total=total, trials=trials):
                self.assertIsNone(mean_item_seconds(total, trials))
        for invalid in (False, 0, -1, "", "NaN", float("inf"), "0x10", "1_000"):
            with self.subTest(rt=invalid):
                self.assertIsNone(mean_item_seconds(2, [trial, {"rt_ms": invalid}]))

    @patch("spatial_assessment.mct_results.PAGE_SIZE", 1)
    @patch("spatial_assessment.mct_results.HTTPSConnection")
    def test_request_pages_and_keeps_only_dashboard_fields(self, connection):
        def page(rows):
            response = io.StringIO(json.dumps(rows))
            response.status = 200
            return response

        source_row = {
            "id": 42, "part": "mct", "name": "测试学生", "exam_version": "mct-2.0",
            "total": 2, "duration_sec": 100, "trials": [
                {"no": 1, "correct": True, "rt_ms": 1200, "answer": "A"},
                {"no": 2, "correct": False, "rt_ms": " 2800 ", "response": "D"},
            ],
        }
        old_row = {"part": "mct", "correct": 0, "total": 2, "duration_sec": 60}
        conn = connection.return_value
        conn.getresponse.side_effect = [page([source_row]), page([old_row]), page([])]
        rows = read_mct_results("https://test-source.example", "wbpk_test")
        self.assertEqual(rows[0]["name"], "测试学生")
        self.assertEqual(rows[0]["summary"], {"exam_version": "mct-2.0"})
        self.assertEqual(rows[0]["mean_item_seconds"], 2)
        self.assertEqual(rows[1]["correct"], 0)
        self.assertIsNone(rows[1]["mean_item_seconds"])
        self.assertNotIn("trials", rows[0])
        self.assertNotIn("duration_sec", rows[0])
        self.assertEqual(conn.request.call_count, 3)
        for offset, call in enumerate(conn.request.call_args_list):
            method, target = call.args
            url = urlsplit(target)
            params = parse_qs(url.query)
            self.assertEqual(method, "GET")
            self.assertEqual(url.path, "/.cloud/database/rest/results")
            self.assertEqual(params["part"], ["eq.mct"])
            self.assertEqual(params["order"], ["created_at.desc,id.desc"])
            self.assertEqual(params["offset"], [str(offset)])
            self.assertIn("exam_version:summary->>exam_version", params["select"][0].split(","))
            self.assertIn("trials", params["select"][0].split(","))
        conn.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
