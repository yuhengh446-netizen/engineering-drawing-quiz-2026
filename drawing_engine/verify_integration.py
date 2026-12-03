"""Run real grading and persistence checks with a disposable local test account."""
import base64
import hashlib
import io
import json
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
from PIL import Image


SAMPLE_CODE = "6-1-1"


def drawing_samples():
    """Return a correct black-ink submission and a version with solution strokes erased."""
    source = app.BASE_DIR / "template" / "template" / "6答案" / "template" / "6-1" / f"{SAMPLE_CODE}.jpg"
    with Image.open(source) as original:
        image = original.convert("RGB")
    pixels = image.get_flattened_data()
    solution_mask = [blue >= red + 20 and blue >= green + 12 for red, green, blue in pixels]
    assert any(solution_mask), "The source drawing has no blue solution strokes"
    samples = []
    for ink in ((0, 0, 0), (255, 255, 255)):
        image.putdata([ink if solution else pixel for pixel, solution in zip(pixels, solution_mask)])
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        samples.append(buffer.getvalue())
    return tuple(samples)


def drawing_data(payload):
    return "data:image/png;base64," + base64.b64encode(payload).decode()


def main():
    root = Path(__file__).resolve().parent
    hashes = json.loads((root / "source-hashes.json").read_text(encoding="utf-8-sig"))
    for name, digest in hashes.items():
        assert hashlib.sha256((app.DRAWING_ALGORITHM_ROOT / name).read_bytes()).hexdigest().upper() == digest
    assert app.probe_runtime()["runtime_ready"]
    sample, incomplete = drawing_samples()
    with app.get_db() as conn:
        user_id = conn.execute(
            "INSERT INTO users(username,password,role) VALUES(%s,%s,'student') RETURNING id",
            ("integration_" + uuid.uuid4().hex, uuid.uuid4().hex),
        ).fetchone()["id"]
    try:
        app.ensure_user_progress(user_id)
        with app.get_db() as conn:
            conn.execute("UPDATE user_chapter_progress SET is_unlocked=TRUE WHERE user_id=%s", (user_id,))
            question = conn.execute("""
                SELECT * FROM questions
                WHERE chapter_id=8 AND question_type='drawing'
                  AND algorithm_topic_id='6-1' AND algorithm_sub_id=1
            """).fetchone()
            assert question is not None, f"Drawing question {SAMPLE_CODE} has not been imported"
        client = app.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = user_id
        data = {"question_id": question["id"], "filename": "中文作业.PNG",
                "question_code": SAMPLE_CODE, "drawing": drawing_data(sample)}
        incomplete_data = dict(data, filename="未补画作业.PNG", drawing=drawing_data(incomplete))
        result = client.post("/api/submit", json=data)
        assert result.status_code == 200, result.json
        result = result.json
        assert result["drawing_score"] == 95, result
        assert result["drawing_status"] == "completed"
        assert result["question_code"] == SAMPLE_CODE
        assert client.post("/api/submit", json=dict(data, question_code="6-1-2")).status_code == 409
        assert app.drawing_mapping({"source_key": "test/6-1/6-1-3.png"}) is None
        assert app.drawing_mapping(dict(question, algorithm_sub_id=2)) is None
        answer_id = result["answer_id"]
        assert client.get(f"/api/answer-drawings/{answer_id}").data == sample
        marked = client.get(result["drawing_result_path"])
        assert marked.status_code == 200 and marked.content_type.startswith("image/jpeg")
        Image.open(io.BytesIO(marked.data)).verify()
        retry = client.post("/api/submit", json=data).json
        assert retry["points_earned"] == 0
        with app.get_db() as conn:
            rows = conn.execute("SELECT drawing_status FROM answers WHERE user_id=%s", (user_id,)).fetchall()
            assert all(r["drawing_status"] == "completed" for r in rows)
            count = len(rows)
        bad = dict(data, drawing=drawing_data(b"\x89PNG\r\n\x1a\ninvalid"))
        assert client.post("/api/submit", json=bad).status_code == 400
        white = io.BytesIO()
        Image.new("RGB", (640, 640), "white").save(white, format="PNG")
        bad["drawing"] = drawing_data(white.getvalue())
        assert client.post("/api/submit", json=bad).status_code == 422
        with patch.object(app, "run_drawing_algorithm", return_value={"status": "timeout", "error": "timeout"}):
            assert client.post("/api/submit", json=data).status_code == 422
        with app.get_db() as conn:
            assert conn.execute("SELECT COUNT(*) AS n FROM answers WHERE user_id=%s", (user_id,)).fetchone()["n"] == count
        wrong = client.post("/api/submit", json=incomplete_data).json
        assert wrong["drawing_score"] == 65, wrong
        assert wrong["correct"] is False and wrong["points_earned"] == 0
        wrongs = client.get("/api/wrong_questions").json["wrong_questions"]
        assert len(wrongs) == 1 and wrongs[0]["question_id"] == question["id"]
        assert wrongs[0]["drawing_result_path"]
        assert client.post("/api/submit", json=data).json["success"]
        assert not client.get("/api/wrong_questions").json["wrong_questions"]
        anonymous = app.app.test_client()
        assert anonymous.get(f"/api/answer-drawings/{answer_id}").status_code == 401
        assert client.get("/api/admin/drawing-engine").status_code == 403
        assert client.get("/api/profile/stats").status_code == 200
        with app.get_db() as conn:
            ordinary = conn.execute("SELECT * FROM questions WHERE question_type='single' ORDER BY id LIMIT 1").fetchone()
        answer = client.post("/api/submit", json={"question_id": ordinary["id"], "answer": ordinary["correct_answer"]})
        assert answer.json["correct"] and answer.json["points_earned"] == 10
        assert client.post("/api/submit", json={"question_id": ordinary["id"], "answer": ordinary["correct_answer"]}).json["points_earned"] == 0
        assert client.get(f"/api/admin/drawing-attempts/{question['id']}").status_code == 403
        assert client.get(f"/api/admin/drawing-template/{question['id']}").status_code == 403
        # Reuse only our disposable account to exercise administrator repeat testing.
        with app.get_db() as conn:
            conn.execute("UPDATE users SET role='admin',score=0 WHERE id=%s", (user_id,))
        first = client.post("/api/submit", json=data).json
        second = client.post("/api/submit", json=data).json
        third = client.post("/api/submit", json=incomplete_data).json
        assert first["drawing_score"] == second["drawing_score"] == 95
        assert third["drawing_score"] == 65
        assert len({r["answer_id"] for r in (first, second, third)}) == 3
        assert all(r["points_earned"] == 0 and r["new_score"] == 0 for r in (first, second, third))
        for attempt in (first, second, third):
            assert client.get(attempt["drawing_result_path"]).status_code == 200
        assert client.get(f"/api/answer-drawings/{third['answer_id']}").data == incomplete
        for _ in range(7):
            with patch.object(app, "run_drawing_algorithm", return_value={"status": "timeout", "error": "timeout"}):
                failed = client.post("/api/submit", json=data)
                assert failed.status_code == 422 and failed.json["answer_id"]
        page = client.get(f"/api/admin/drawing-attempts/{question['id']}").json
        assert page["success"] and len(page["attempts"]) == 10 and page["has_more"]
        assert page["attempts"][0]["drawing_status"] == "timeout"
        assert all(item["drawing_question_code"] == SAMPLE_CODE for item in page["attempts"])
        assert page["attempts"][0]["result_path"] is None
        assert page["attempts"][0]["original_path"]
        older = client.get(f"/api/admin/drawing-attempts/{question['id']}?before={page['next_before']}").json
        assert older["attempts"]
        assert not {a["id"] for a in older["attempts"]} & {a["id"] for a in page["attempts"]}
        assert client.get(f"/api/admin/drawing-template/{question['id']}").data == Path(app.drawing_mapping(question)["template_path"]).read_bytes()
        assert client.get(f"/api/admin/drawing-attempts/{ordinary['id']}").status_code == 404
        print(json.dumps({"passed": True, "real_score": result["drawing_score"],
                          "result_bytes": len(marked.data), "original_bytes_preserved": True,
                          "checks": ["source hashes", "runtime", "real grading", "incomplete drawing", "result persistence",
                                     "duplicate points", "invalid image", "blank image", "timeout",
                                     "wrong-book correction", "permissions", "ordinary answer",
                                     "admin repeat and replace", "admin no points", "admin failure history",
                                     "history pagination", "template preview"]}, ensure_ascii=False))
    finally:
        with app.get_db() as conn:
            conn.execute("DELETE FROM answers WHERE user_id=%s", (user_id,))
            conn.execute("DELETE FROM user_chapter_progress WHERE user_id=%s", (user_id,))
            conn.execute("DELETE FROM users WHERE id=%s", (user_id,))


if __name__ == "__main__":
    main()
