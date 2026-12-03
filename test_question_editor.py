"""Question maintenance integration checks using a disposable PostgreSQL schema."""
import base64
import io
import unittest
import uuid

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from PIL import Image

import app as system
from migrate_to_postgres import SCHEMA_SQL


class QuestionEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_url = system.DATABASE_URL
        cls.schema = "question_editor_test_" + uuid.uuid4().hex
        with psycopg.connect(cls.original_url) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema)))
        system.DATABASE_URL = make_conninfo(cls.original_url, options=f"-csearch_path={cls.schema}")
        system.app.config["TESTING"] = True
        with system.get_db() as conn:
            conn.execute(SCHEMA_SQL)
            conn.execute("ALTER TABLE questions ADD COLUMN algorithm_topic_id TEXT, ADD COLUMN algorithm_sub_id INTEGER")

    @classmethod
    def tearDownClass(cls):
        system.DATABASE_URL = cls.original_url
        with psycopg.connect(cls.original_url) as conn:
            assert cls.schema.startswith("question_editor_test_")
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(cls.schema)))

    def setUp(self):
        with system.get_db() as conn:
            conn.execute("TRUNCATE chapters, users, questions, question_images CASCADE")
            conn.execute("INSERT INTO chapters VALUES (1,'制图基础',1)")
            self.clients = {}
            for role in ("admin", "teacher", "student"):
                uid = conn.execute("INSERT INTO users(username,password,role) VALUES(%s,'123456',%s) RETURNING id", (role, role)).fetchone()["id"]
                client = system.app.test_client()
                with client.session_transaction() as session:
                    session["user_id"] = uid
                self.clients[role] = client
        self.admin = self.clients["admin"]

    def payload(self, **overrides):
        return {"chapter_id": 1, "question_type": "single", "text": "主俯视图应满足什么关系？",
                "options": ["长对正", "高平齐"], "correct_answer": "A", "difficulty": 1,
                "knowledge_point": "三视图", "explanation": "主俯视图均表达长度。", **overrides}

    def create(self, **overrides):
        response = self.admin.post("/api/admin/questions", json=self.payload(**overrides))
        self.assertEqual(response.status_code, 201, response.json)
        return response.json["question"]

    def edit_payload(self, question, **overrides):
        return {key: value for key, value in {**question, **overrides}.items() if key not in ("id", "image_path")}

    def png(self):
        out = io.BytesIO()
        Image.new("RGB", (12, 12), "white").save(out, "PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()

    def test_permissions(self):
        routes = [("post", "/api/admin/questions"), ("put", "/api/admin/questions/1"), ("post", "/api/admin/questions/import")]
        for method, path in routes:
            self.assertEqual(getattr(system.app.test_client(), method)(path, json={}).status_code, 401)
            for role in ("student", "teacher"):
                self.assertEqual(getattr(self.clients[role], method)(path, json={}).status_code, 403)

    def test_edit_and_concurrent_save(self):
        question = self.create()
        listed = self.admin.get("/api/admin/questions").json["questions"][0]
        self.assertEqual(question["revision"], listed["revision"])
        data = self.edit_payload(question, text="更新后的题干", correct_answer="B", explanation="更新后的解析", difficulty=3)
        response = self.admin.put(f"/api/admin/questions/{question['id']}", json=data)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertNotEqual(response.json["question"]["revision"], question["revision"])
        self.assertEqual(self.admin.put(f"/api/admin/questions/{question['id']}", json=data).status_code, 409)
        with system.get_db() as conn:
            row = conn.execute("SELECT * FROM questions WHERE id=%s", (question["id"],)).fetchone()
            self.assertEqual((row["text"], row["correct_answer"], row["difficulty"]), ("更新后的题干", "B", 3))
        self.assertEqual(self.admin.put(f"/api/admin/questions/{question['id']}", json={**data, "source_key": "other"}).status_code, 400)

    def test_answer_validation(self):
        for overrides in ({"correct_answer": "C"}, {"options": ["A", "B", "C", "D", "E", "F"]},
                          {"text": " "}, {"difficulty": True}, {"question_type": "drawing"},
                          {"question_type": "judge", "correct_answer": "unknown"},
                          {"question_type": "fill", "correct_answer": "平行|"}, {"chapter_id": 999}):
            response = self.admin.post("/api/admin/questions", json=self.payload(**overrides))
            self.assertEqual(response.status_code, 400, response.json)
        for overrides, expected in (({"question_type": "multiple", "correct_answer": "ba"}, "AB"),
                                    ({"question_type": "judge", "correct_answer": "正确"}, "T"),
                                    ({"question_type": "fill", "correct_answer": "平行|互相平行"}, "平行|互相平行")):
            self.assertEqual(self.create(**overrides)["correct_answer"], expected)

    def test_atomic_import(self):
        response = self.admin.post("/api/admin/questions/import", json={"questions": [self.payload(image_data=self.png()), self.payload(correct_answer="E")]})
        self.assertEqual(response.status_code, 400, response.json)
        self.assertIn("第 2 题", response.json["errors"][0])
        with system.get_db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS count FROM questions").fetchone()["count"], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS count FROM question_images").fetchone()["count"], 0)
        response = self.admin.post("/api/admin/questions/import", json={"questions": [self.payload(), self.payload(text="第二题")]})
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json["count"], 2)

    def test_image_upload_and_replacement(self):
        question = self.create(image_data=self.png())
        original = question["image_path"]
        self.assertEqual(self.admin.get(original).status_code, 200)
        response = self.admin.put(f"/api/admin/questions/{question['id']}", json=self.edit_payload(question, image_data=self.png()))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertNotEqual(response.json["question"]["image_path"], original)
        self.assertEqual(self.admin.get(original).status_code, 200)
        self.assertEqual(self.admin.post("/api/admin/questions", json=self.payload(image_data="data:image/png;base64,aGVsbG8=")).status_code, 400)

    def test_drawing_identity_preserved(self):
        with system.get_db() as conn:
            qid = conn.execute("INSERT INTO questions(chapter_id,text,question_type,source_key,algorithm_topic_id,algorithm_sub_id) VALUES(1,'习题 3-6-1','drawing','template/template/3-6/3-6-1.jpg','3-6',1) RETURNING id").fetchone()["id"]
        question = self.admin.get("/api/admin/questions").json["questions"][0]
        fields = ("text", "options", "correct_answer", "difficulty", "knowledge_point", "explanation", "revision")
        data = {key: question[key] for key in fields}
        data["explanation"] = "补充绘图要点"
        response = self.admin.put(f"/api/admin/questions/{qid}", json=data)
        self.assertEqual(response.status_code, 200, response.json)
        with system.get_db() as conn:
            row = conn.execute("SELECT * FROM questions WHERE id=%s", (qid,)).fetchone()
            self.assertEqual((row["source_key"], row["algorithm_topic_id"], row["algorithm_sub_id"]), ("template/template/3-6/3-6-1.jpg", "3-6", 1))
        data["revision"] = response.json["question"]["revision"]
        self.assertEqual(self.admin.put(f"/api/admin/questions/{qid}", json={**data, "image_data": self.png()}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
