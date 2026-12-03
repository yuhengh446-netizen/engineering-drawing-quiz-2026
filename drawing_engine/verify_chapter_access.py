"""Check role-based chapter access using disposable accounts, optionally in a browser."""
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app


def main():
    accounts = []
    try:
        for role in ("admin", "teacher", "student"):
            account = {"role": role, "username": "access_test_" + uuid.uuid4().hex, "password": uuid.uuid4().hex}
            with app.get_db() as conn:
                account["id"] = conn.execute(
                    "INSERT INTO users(username,password,role) VALUES(%s,%s,%s) RETURNING id",
                    (account["username"], account["password"], role),
                ).fetchone()["id"]
            accounts.append(account)
            client = app.app.test_client()
            assert client.post("/api/login", json=account).json["success"]
            chapters = client.get("/api/chapters").json["chapters"]
            unrestricted = role != "student"
            assert sum(bool(chapter["is_unlocked"]) for chapter in chapters) == (len(chapters) if unrestricted else 1)
            assert not any(chapter["is_completed"] for chapter in chapters)
            last = chapters[-1]["chapter"]
            with app.get_db() as conn:
                question = conn.execute("SELECT * FROM questions WHERE chapter_id=%s AND question_type='single' ORDER BY id LIMIT 1", (last,)).fetchone()
                saved = conn.execute("SELECT is_unlocked FROM user_chapter_progress WHERE user_id=%s", (account["id"],)).fetchall()
            assert sum(r["is_unlocked"] for r in saved) == (len(chapters) if unrestricted else 1)
            assert client.get(f"/api/questions/{last}").status_code == (200 if unrestricted else 403)
            result = client.post("/api/submit", json={"question_id": question["id"], "answer": question["correct_answer"]})
            assert result.status_code == (200 if unrestricted else 403)
            if unrestricted:
                assert all(ch["is_unlocked"] for ch in result.json["chapter_statuses"])
                assert result.json["progress_message"] is None
                assert client.get("/api/profile/stats").json["stats"]["unlocked_chapters"] == len(chapters)
            assert sum(bool(ch["is_unlocked"]) for ch in client.get("/api/chapters").json["chapters"]) == (len(chapters) if unrestricted else 1)
            print(role + ": API access and persisted progress passed", flush=True)
        if "--browser" in sys.argv:
            result = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))],
                                    input=json.dumps(accounts[:2]), text=True, env=os.environ, timeout=120)
            assert result.returncode == 0
    finally:
        with app.get_db() as conn:
            for account in accounts:
                conn.execute("DELETE FROM answers WHERE user_id=%s", (account["id"],))
                conn.execute("DELETE FROM user_chapter_progress WHERE user_id=%s", (account["id"],))
                conn.execute("DELETE FROM users WHERE id=%s", (account["id"],))


if __name__ == "__main__":
    main()
