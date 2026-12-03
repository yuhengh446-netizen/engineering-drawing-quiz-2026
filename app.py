import base64
import binascii
import csv
import io
import os
import secrets
import threading
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory, session
from flask_cors import CORS
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from drawing_engine.numbering import question_identity, sync_question_numbers
from learning import ensure_learning_schema, register_learning, assignment_access, question_access
from chapter_quiz import ensure_quiz_schema, register_chapter_quiz
from question_editor import question_revision, register_question_editor
from spatial_assessment import register_spatial_assessment
from chapter_challenge import snapshot as challenge_snapshot, validate_main, record_main, register_challenge


load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 9 * 1024 * 1024
CORS(app, supports_credentials=True)

BASE_DIR = Path(__file__).resolve().parent
from drawing_engine.engine import (
    ALGORITHM_ROOT as DRAWING_ALGORITHM_ROOT, ENGINE_EXE as DRAWING_ENGINE_EXE,
    TEMPLATE_ROOT as DRAWING_TEMPLATE_ROOT, mapping_for as drawing_mapping,
    probe_runtime, run as run_drawing_algorithm, valid_image,
)

DRAWING_SCORE_THRESHOLD = int(os.getenv("DRAWING_SCORE_THRESHOLD", "75"))
DRAWING_POINTS = {95: 10, 85: 8, 75: 6, 65: 0}
DRAWING_SAMPLE_ROOT = Path(os.getenv("DRAWING_SAMPLE_ROOT", BASE_DIR / "学生作业")).resolve()
_schema_lock = threading.Lock()
_schema_ready = False

DATABASE_URL = os.environ["DATABASE_URL"]


def get_db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def ensure_schema():
    """Add the drawing-review fields without changing the existing question/answer model."""
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        with get_db() as conn:
            conn.execute("ALTER TABLE questions ADD COLUMN IF NOT EXISTS retired BOOLEAN NOT NULL DEFAULT FALSE")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_result_data BYTEA")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_result_mime TEXT")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_score INTEGER")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_status TEXT")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_error TEXT")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_elapsed_ms INTEGER")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_algorithm_version TEXT")
            conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_original_filename TEXT")
            sync_question_numbers(conn)
            ensure_learning_schema(conn)
            ensure_quiz_schema(conn)
        _schema_ready = True


ensure_schema()


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    with get_db() as conn:
        return conn.execute("SELECT * FROM users WHERE id=%s", (user_id,)).fetchone()


def require_login():
    user = get_current_user()
    if not user:
        return None, jsonify({"success": False, "message": "请先登录"}), 401
    return user, None, None


def require_teacher():
    user, response, status = require_login()
    if response:
        return None, response, status
    if user["role"] not in ("teacher", "admin"):
        return None, jsonify({"success": False, "message": "仅老师或管理员可操作"}), 403
    return user, None, None


def require_admin():
    user, response, status = require_login()
    if response:
        return None, response, status
    if user["role"] != "admin":
        return None, jsonify({"success": False, "message": "仅管理员可操作"}), 403
    return user, None, None


def get_sorted_chapters(conn=None):
    own_conn = conn is None
    if own_conn:
        conn = get_db()
    rows = conn.execute("SELECT id FROM chapters ORDER BY sort_order, id").fetchall()
    if own_conn:
        conn.close()
    return [row["id"] for row in rows]


def ensure_user_progress(user_id):
    with get_db() as conn:
        account = conn.execute("SELECT role FROM users WHERE id=%s", (user_id,)).fetchone()
        unrestricted = bool(account and account["role"] in ("teacher", "admin"))
        chapters = get_sorted_chapters(conn)
        for index, chapter in enumerate(chapters):
            conn.execute(
                """
                INSERT INTO user_chapter_progress(user_id, chapter_id, is_unlocked, is_completed)
                VALUES(%s, %s, %s, FALSE)
                ON CONFLICT(user_id, chapter_id) DO NOTHING
                """,
                (user_id, chapter, unrestricted or index == 0),
            )
        if chapters:
            conn.execute(
                "UPDATE user_chapter_progress SET is_unlocked=TRUE WHERE user_id=%s AND chapter_id=%s",
                (user_id, chapters[0]),
            )
        if unrestricted:
            conn.execute("UPDATE user_chapter_progress SET is_unlocked=TRUE WHERE user_id=%s", (user_id,))


def refresh_user_progress(user_id):
    ensure_user_progress(user_id)
    with get_db() as conn:
        account = conn.execute("SELECT role FROM users WHERE id=%s", (user_id,)).fetchone()
        unrestricted = bool(account and account["role"] in ("teacher", "admin"))
        chapters = get_sorted_chapters(conn)
        existing_rows = conn.execute(
            "SELECT chapter_id, is_unlocked, is_completed FROM user_chapter_progress WHERE user_id=%s",
            (user_id,),
        ).fetchall()
        existing = {row["chapter_id"]: row for row in existing_rows}
        refreshed = {}

        for index, chapter in enumerate(chapters):
            total = conn.execute(
                "SELECT COUNT(*) AS count FROM questions WHERE chapter_id=%s AND NOT retired", (chapter,)
            ).fetchone()["count"]
            answered = conn.execute(
                """
                SELECT COUNT(*) AS count
                FROM chapter_challenge_progress p JOIN questions q ON q.id=p.question_id
                WHERE p.user_id=%s AND q.chapter_id=%s AND NOT q.retired AND p.passed
                """,
                (user_id, chapter),
            ).fetchone()["count"]
            current = existing.get(chapter, {"is_unlocked": False, "is_completed": False})
            completed = bool(total > 0 and answered >= total)
            if unrestricted or index == 0:
                unlocked = True
            else:
                previous_completed = refreshed[chapters[index - 1]]["is_completed"]
                unlocked = bool(previous_completed or current["is_unlocked"])
            refreshed[chapter] = {"is_unlocked": unlocked, "is_completed": completed}
            conn.execute(
                """
                UPDATE user_chapter_progress SET is_unlocked=%s, is_completed=%s
                WHERE user_id=%s AND chapter_id=%s
                """,
                (unlocked, completed, user_id, chapter),
            )
        return refreshed


def get_user_progress_map(user_id):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT chapter_id, is_unlocked, is_completed FROM user_chapter_progress WHERE user_id=%s",
            (user_id,),
        ).fetchall()
    return {
        row["chapter_id"]: {
            "is_unlocked": int(row["is_unlocked"]),
            "is_completed": int(row["is_completed"]),
        }
        for row in rows
    }


def normalize_multiple_answer(answer):
    if answer is None:
        return None
    letters = sorted(set(ch for ch in str(answer).upper() if ch in "ABCDE"))
    return "".join(letters) or None


def normalize_judge_answer(answer):
    if answer is None:
        return None
    mapping = {
        "T": "T", "TRUE": "T", "对": "T", "正确": "T", "Y": "T",
        "F": "F", "FALSE": "F", "错": "F", "错误": "F", "N": "F",
    }
    return mapping.get(str(answer).strip().upper())


def normalize_fill_answer(answer):
    if answer is None:
        return None
    return "".join(str(answer).strip().lower().split()) or None


def normalize_answer(answer, question_type):
    question_type = (question_type or "single").lower()
    if question_type == "multiple":
        return normalize_multiple_answer(answer)
    if question_type == "judge":
        return normalize_judge_answer(answer)
    if question_type == "fill":
        return normalize_fill_answer(answer)
    if answer is None:
        return None
    value = str(answer).strip().upper()
    return value if value in "ABCDE" and len(value) == 1 else None


def check_answer(question_type, user_answer, correct_answer):
    normalized_user = normalize_answer(user_answer, question_type)
    if normalized_user is None:
        return False, None
    if question_type == "fill":
        candidates = [normalize_fill_answer(item) for item in str(correct_answer or "").split("|")]
        return normalized_user in candidates, normalized_user
    return normalized_user == normalize_answer(correct_answer, question_type), normalized_user


def decode_drawing(data_url):
    if not isinstance(data_url, str) or not data_url.startswith("data:image/"):
        return None
    header, separator, encoded = data_url.partition(",")
    if not separator or ";base64" not in header:
        return None
    try:
        payload = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        return None
    allowed = {
        "data:image/png;base64": (b"\x89PNG\r\n\x1a\n", "image/png"),
        "data:image/jpeg;base64": (b"\xff\xd8\xff", "image/jpeg"),
        "data:image/jpg;base64": (b"\xff\xd8\xff", "image/jpeg"),
    }
    magic, _ = allowed.get(header.lower(), (None, None))
    if magic is None or not payload.startswith(magic) or len(payload) > 6 * 1024 * 1024:
        return None
    return payload if valid_image(payload) else None


def drawing_mime(payload):
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if payload.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return "application/octet-stream"


def image_url(image_id):
    return f"/api/question-images/{image_id}" if image_id else None


def public_question(row):
    return {
        'id': row['id'], 'chapter_id': row['chapter_id'], 'text': row['text'],
        'options': row['options'] or [], 'difficulty': row['difficulty'],
        'image_path': image_url(row['image_id']), 'question_type': row['question_type'] or 'single',
        'knowledge_point': row.get('knowledge_point'),
        'question_code': (question_identity(row) or {}).get('question_code'),
        'drawing_mapping': drawing_mapping(row) if row['question_type'] == 'drawing' else None,
    }


def user_payload(user):
    return {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "score": user["score"],
    }


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.errorhandler(413)
def upload_too_large(_):
    return jsonify({"success": False, "message": "图片过大，请选择不超过 6MB 的作业图片"}), 413


@app.route("/api/question-images/<int:image_id>")
def question_image(image_id):
    with get_db() as conn:
        row = conn.execute(
            "SELECT filename, mime_type, image_data FROM question_images WHERE id=%s", (image_id,)
        ).fetchone()
    if not row:
        return jsonify({"success": False, "message": "图片不存在"}), 404
    from io import BytesIO

    return send_file(
        BytesIO(bytes(row["image_data"])),
        mimetype=row["mime_type"],
        download_name=row["filename"],
        max_age=86400,
    )


@app.route("/api/answer-drawings/<int:answer_id>")
def answer_drawing_image(answer_id):
    user, response, status = require_login()
    if response:
        return response, status
    with get_db() as conn:
        row = conn.execute(
            "SELECT user_id, assignment_id, teacher_annotation, drawing_data, drawing_mime, drawing_result_data, drawing_result_mime "
            "FROM answers WHERE id=%s", (answer_id,)
        ).fetchone()
        if row and row['assignment_id'] and row['user_id'] != user['id'] and not assignment_access(conn, user, row['assignment_id']):
            return jsonify(success=False, message='无权访问此作业图片'), 403
    if not row or (row["user_id"] != user["id"] and user["role"] not in ("teacher", "admin")):
        return jsonify({"success": False, "message": "无权访问该作答图片"}), 403
    result = request.args.get("result") == "1"
    payload = row["drawing_result_data"] if result else row["drawing_data"]
    mime = row["drawing_result_mime"] if result else row["drawing_mime"]
    if not payload:
        return jsonify({"success": False, "message": "图片不存在"}), 404
    if request.args.get('annotated') == '1':
        from PIL import Image, ImageDraw, ImageOps
        canvas = ImageOps.exif_transpose(Image.open(io.BytesIO(bytes(row['drawing_data'])))).convert('RGB')
        draw = ImageDraw.Draw(canvas)
        width = max(2, round(min(canvas.size) / 180))
        for stroke in (row['teacher_annotation'] or {}).get('strokes', []):
            points = [(round(x * (canvas.width-1)), round(y * (canvas.height-1))) for x,y in stroke['points']]
            if stroke['kind'] == 'ellipse':
                x1,y1 = points[0]; x2,y2 = points[1]
                draw.ellipse((min(x1,x2),min(y1,y2),max(x1,x2),max(y1,y2)),outline='#dc2626',width=width)
            else:
                draw.line(points, fill='#dc2626', width=width)
        output = io.BytesIO(); canvas.save(output,format='PNG'); output.seek(0)
        return send_file(output,mimetype='image/png',max_age=0)
    return send_file(io.BytesIO(bytes(payload)), mimetype=mime or "image/png", max_age=300)


@app.route('/api/teacher/assignments/<int:assignment_id>/reference/<int:question_id>')
def assignment_reference(assignment_id, question_id):
    user, response, status = require_teacher()
    if response:
        return response, status
    with get_db() as conn:
        if not assignment_access(conn, user, assignment_id, question_id):
            return jsonify(success=False,message='无权查看此作业参考图'),403
        question = conn.execute('SELECT * FROM questions WHERE id=%s',(question_id,)).fetchone()
    mapping = drawing_mapping(question)
    if not mapping or not Path(mapping['template_path']).is_file():
        return jsonify(success=False,message='该题暂无参考模板'),404
    return send_file(mapping['template_path'],mimetype='image/jpeg')


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    role = data.get("role") or "student"
    if not username or not password:
        return jsonify({"success": False, "message": "用户名和密码不能为空"}), 400
    if len(password) < 6:
        return jsonify({"success": False, "message": "密码至少需要 6 位"}), 400
    if role not in ("student", "teacher"):
        return jsonify({"success": False, "message": "角色无效"}), 400
    try:
        with get_db() as conn:
            new_user = conn.execute(
                "INSERT INTO users(username, password, role) VALUES(%s, %s, %s) RETURNING id",
                (username, password, role),
            ).fetchone()
        ensure_user_progress(new_user["id"])
        return jsonify({"success": True})
    except UniqueViolation:
        return jsonify({"success": False, "message": "用户名已存在"}), 409


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    with get_db() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE username=%s AND password=%s", (username, password)
        ).fetchone()
    if not user:
        return jsonify({"success": False, "message": "用户名或密码错误"})
    ensure_user_progress(user["id"])
    refresh_user_progress(user["id"])
    session.clear()
    session["user_id"] = user["id"]
    return jsonify({"success": True, "user": user_payload(user)})


@app.route("/api/current_user")
def current_user():
    user = get_current_user()
    if not user:
        session.clear()
        return jsonify({"success": False}), 401
    ensure_user_progress(user["id"])
    refresh_user_progress(user["id"])
    return jsonify({"success": True, "user": user_payload(user)})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"success": True})


@app.route("/api/questions/<int:chapter>")
def get_questions(chapter):
    user, response, status = require_login()
    if response:
        return response, status
    if user["role"] == "student":
        refresh_user_progress(user["id"])
        if not get_user_progress_map(user["id"]).get(chapter, {}).get("is_unlocked"):
            return jsonify({"success": False, "message": "该章节尚未解锁，请先完成前置章节"}), 403
    with get_db() as conn:
        chapter_row = conn.execute("SELECT title FROM chapters WHERE id=%s", (chapter,)).fetchone()
        rows = conn.execute(
            """
            SELECT id, text, options, difficulty, image_id, question_type, source_key,
                   algorithm_topic_id, algorithm_sub_id
            FROM questions WHERE chapter_id=%s AND NOT retired ORDER BY display_order, id
            """,
            (chapter,),
        ).fetchall()
        challenge = challenge_snapshot(conn, user['id'], chapter)
    if not chapter_row:
        return jsonify({"success": False, "message": "章节不存在"}), 404
    questions = [
        {
            "id": row["id"], "text": row["text"], "options": row["options"] or [],
            "difficulty": row["difficulty"], "image_path": image_url(row["image_id"]),
            "question_type": row["question_type"] or "single",
            "source_key": row.get("source_key"),
            "drawing_mapping": drawing_mapping(row) if (row["question_type"] or "").lower() == "drawing" else None,
            "question_code": (question_identity(row) or {}).get("question_code"),
        }
        for row in rows
    ]
    return jsonify({"success": True, "chapter": chapter, "chapter_title": chapter_row["title"], "questions": questions, "challenge": challenge})


@app.route("/api/chapters")
def chapters():
    user, response, status = require_login()
    if response:
        return response, status
    refresh_user_progress(user["id"])
    progress_map = get_user_progress_map(user["id"])
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT c.id AS chapter, c.title, COUNT(q.id) AS question_count
            FROM chapters c LEFT JOIN questions q ON q.chapter_id=c.id AND NOT q.retired
            GROUP BY c.id, c.title, c.sort_order ORDER BY c.sort_order, c.id
            """
        ).fetchall()
    result = []
    for row in rows:
        progress = progress_map.get(row["chapter"], {})
        result.append({
            "chapter": row["chapter"], "title": row["title"],
            "question_count": row["question_count"],
            "is_unlocked": 1 if user["role"] in ("teacher", "admin") else int(progress.get("is_unlocked", 0)),
            "is_completed": int(progress.get("is_completed", 0)),
        })
    return jsonify({"success": True, "chapters": result})


@app.route("/api/submit", methods=["POST"])
def submit():
    user, response, status = require_login()
    if response:
        return response, status
    data = request.get_json(silent=True) or {}
    question_id = data.get("question_id")
    assignment_id = data.get('assignment_id')
    chapter_mode = assignment_id is None and data.get('practice_mode') == 'chapter'
    if type(question_id) is not int or question_id <= 0 or (assignment_id is not None and (type(assignment_id) is not int or assignment_id <= 0)):
        return jsonify({"success": False, "message": "提交参数无效"}), 400
    with get_db() as conn:
        question = conn.execute("SELECT * FROM questions WHERE id=%s", (question_id,)).fetchone()
        if assignment_id is not None and not assignment_access(conn, user, assignment_id, question_id):
            return jsonify(success=False, message='无权提交此作业或题目不属于此作业'), 403
    if not question or (question["retired"] and assignment_id is None):
        return jsonify({"success": False, "message": "题目不存在"}), 404
    if chapter_mode:
        with get_db() as conn:
            message, challenge = validate_main(conn, user, question)
            if message:
                return jsonify(success=False,message=message,challenge=challenge),409
    chapter = question["chapter_id"]
    question_type = (question["question_type"] or "single").lower()
    if user["role"] == "student":
        refresh_user_progress(user["id"])
        with get_db() as conn:
            if not question_access(conn, user, question_id):
                return jsonify({"success": False, "message": "该题尚未开放，请从老师布置的作业进入或先完成前置章节"}), 403

    drawing_data = None
    drawing_result = None
    if question_type == "drawing":
        mapping = drawing_mapping(question)
        if not mapping:
            return jsonify({"success": False, "message": "本题的题库编号与算法编号不一致，请联系管理员核对"}), 409
        if data.get("question_code") is not None and data["question_code"] != mapping["question_code"]:
            return jsonify({"success": False, "message": "提交题号与当前题目不一致，请重新选择题目后上传"}), 409
        drawing_data = decode_drawing(data.get("drawing"))
        if drawing_data is None:
            return jsonify({"success": False, "message": "请上传有效的 PNG/JPG 图片（64–12000 像素、最多 4000 万像素且不超过 6MB）"}), 400
        normalized_answer = "drawing-submitted"
        drawing_result = run_drawing_algorithm(question, drawing_data, data.get("filename") or "drawing.png")
        if drawing_result.get("status") != "completed" and user["role"] != "admin":
            return jsonify({"success": False, "message": drawing_result.get("error"),
                            "question_code": mapping["question_code"],
                            "drawing_status": drawing_result.get("status")}), 422
        score_value = drawing_result.get("score")
        is_correct = bool(score_value is not None and score_value >= DRAWING_SCORE_THRESHOLD)
        correct_answer = f"算法评分 {score_value} 分" if score_value is not None else "本次未生成有效评分"
        points = DRAWING_POINTS.get(score_value, 0) if is_correct and user["role"] != "admin" else 0
    else:
        correct_answer = question["correct_answer"]
        is_correct, normalized_answer = check_answer(question_type, data.get("answer"), correct_answer)
        if normalized_answer is None:
            return jsonify({"success": False, "message": "答案格式不正确，请检查后重试"}), 400
        points = 10 if is_correct else 0

    with get_db() as conn:
        # Serialize awards for a user so simultaneous retries cannot duplicate points.
        conn.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (user["id"],))
        if chapter_mode:
            message, challenge = validate_main(conn, user, question)
            if message:
                return jsonify(success=False,message=message,challenge=challenge),409
        previous = conn.execute(
            "SELECT COALESCE(bool_or(is_correct), FALSE) AS value FROM answers WHERE user_id=%s AND question_id=%s",
            (user["id"], question_id),
        ).fetchone()
        if previous["value"]:
            points = 0
        inserted = conn.execute(
            """
            INSERT INTO answers(
                user_id, question_id, answer_text, drawing_data, drawing_mime, is_correct,
                drawing_result_data, drawing_result_mime, drawing_score, drawing_status,
                drawing_error, drawing_elapsed_ms, drawing_algorithm_version, drawing_original_filename,
                drawing_question_code, assignment_id, feedback_text, reference_answer
            ) VALUES(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                user["id"], question_id, normalized_answer, drawing_data,
                drawing_mime(drawing_data) if drawing_data else None, is_correct,
                drawing_result.get("result_data") if drawing_result else None,
                "image/jpeg" if drawing_result and drawing_result.get("result_data") else None,
                drawing_result.get("score") if drawing_result else None,
                drawing_result.get("status") if drawing_result else None,
                drawing_result.get("error") if drawing_result else None,
                drawing_result.get("elapsed_ms") if drawing_result else None,
                drawing_result.get("algorithm_version") if drawing_result else None,
                str(data.get("filename") or "drawing.png")[:255] if drawing_data else None,
                mapping["question_code"] if drawing_data else None,
                assignment_id,
                (f"自动评分 {drawing_result.get('score')} 分；通过线 {DRAWING_SCORE_THRESHOLD} 分，请结合批改图订正。"
                 if drawing_result and drawing_result.get('score') is not None else
                 (drawing_result.get('error') if drawing_result else question['explanation'])) or '暂无详细解析，可向老师提问。',
                correct_answer,
            ),
        ).fetchone()
        if points:
            conn.execute("UPDATE users SET score=score+%s WHERE id=%s", (points, user["id"]))
        new_score = conn.execute("SELECT score FROM users WHERE id=%s", (user["id"],)).fetchone()["score"]
        challenge = record_main(conn, user, question, is_correct) if chapter_mode and (not drawing_result or drawing_result.get('status') == 'completed') else None

    if drawing_result and drawing_result.get("status") != "completed":
        return jsonify({
            "success": False, "message": drawing_result.get("error"),
            "drawing_status": drawing_result.get("status"), "answer_id": inserted["id"],
            "drawing_elapsed_ms": drawing_result.get("elapsed_ms"),
            "question_code": mapping["question_code"],
        }), 422

    refreshed = refresh_user_progress(user["id"])
    assignment_completed = False
    if assignment_id is not None and user['role'] == 'student':
        with get_db() as conn:
            assignment_completed = bool(conn.execute('''
                SELECT COUNT(*) = COUNT(*) FILTER (WHERE ans.id IS NOT NULL AND
                    (ans.is_correct OR ans.teacher_review_status='accepted')) AS done
                FROM assignment_questions aq
                LEFT JOIN LATERAL (SELECT * FROM answers av WHERE av.assignment_id=%s AND av.user_id=%s AND av.question_id=aq.question_id ORDER BY av.id DESC LIMIT 1) ans ON TRUE
                WHERE aq.assignment_id=%s
            ''', (assignment_id, user['id'], assignment_id)).fetchone()['done'])
            if assignment_completed:
                conn.execute('''
                    INSERT INTO student_notifications(student_id,kind,title,body,link)
                    SELECT %s,'assignment_complete','作业完成徽章已点亮','你已完成并通过这份作业，继续保持！','assignmentsPage:%s'
                    WHERE NOT EXISTS (SELECT 1 FROM student_notifications WHERE student_id=%s AND kind='assignment_complete' AND link=%s)
                ''', (user['id'], assignment_id, user['id'], f'assignmentsPage:{assignment_id}'))
    statuses = [
        {"chapter": number, "is_unlocked": int(item["is_unlocked"]), "is_completed": int(item["is_completed"])}
        for number, item in sorted(refreshed.items())
    ]
    progress_message = None
    if user["role"] == "student" and refreshed.get(chapter, {}).get("is_completed"):
        chapter_numbers = sorted(refreshed)
        index = chapter_numbers.index(chapter)
        progress_message = (
            f"第{chapter}章已完成，第{chapter_numbers[index + 1]}章已解锁"
            if index < len(chapter_numbers) - 1 else "全部章节已完成，继续巩固练习吧"
        )
    return jsonify({
        "success": True, "correct": is_correct, "points_earned": points, "new_score": new_score,
        "challenge": challenge,
        "correct_answer": correct_answer, "question_type": question_type,
        "knowledge_point": question["knowledge_point"] or f"第{chapter}章核心概念",
        "explanation": (
            f"算法批改结果已生成，评分为 {drawing_result.get('score')} 分。"
            if question_type == "drawing" and drawing_result and drawing_result.get("score") is not None
            else (drawing_result.get("error") if question_type == "drawing" and drawing_result else question["explanation"])
            or "本题绘图已保存，请结合课堂要求检查视图与线型。"
        ),
        "drawing_score": drawing_result.get("score") if drawing_result else None,
        "drawing_status": drawing_result.get("status") if drawing_result else None,
        "drawing_error": drawing_result.get("error") if drawing_result else None,
        "drawing_elapsed_ms": drawing_result.get("elapsed_ms") if drawing_result else None,
        "question_code": mapping["question_code"] if drawing_result else None,
        "answer_id": inserted["id"],
        "drawing_result_path": f"/api/answer-drawings/{inserted['id']}?result=1" if drawing_result and drawing_result.get("result_data") else None,
        "chapter": chapter, "chapter_statuses": statuses, "progress_message": progress_message,
        "assignment_completed": assignment_completed,
    })


@app.route("/api/ranking")
def ranking():
    user, response, status = require_login()
    if response:
        return response, status
    board = (request.args.get("board") or "score").strip().lower()
    if board not in ("score", "progress", "revision"):
        board = "score"
    with get_db() as conn:
        if board == "score":
            rows = conn.execute("SELECT id, username, score AS value FROM users WHERE role='student' ORDER BY score DESC, id LIMIT 20").fetchall()
            label = "积分"
        elif board == "progress":
            rows = conn.execute("""
                SELECT u.id,u.username,COALESCE(SUM(CASE WHEN a.due_at >= NOW() - INTERVAL '7 days' THEN
                    CASE WHEN s.submitted = s.total AND s.passed = s.total THEN 100.0 * s.passed / NULLIF(s.total,0) ELSE 100.0 * s.passed / NULLIF(s.total,0) END ELSE 0 END),0) AS value
                FROM users u LEFT JOIN assignments a ON TRUE LEFT JOIN LATERAL (
                    SELECT COUNT(aq.question_id) AS total, COUNT(ans.id) AS submitted,
                           COUNT(ans.id) FILTER (WHERE ans.is_correct OR ans.teacher_review_status='accepted') AS passed
                    FROM assignment_questions aq LEFT JOIN LATERAL (SELECT * FROM answers av WHERE av.assignment_id=a.id AND av.user_id=u.id AND av.question_id=aq.question_id ORDER BY av.id DESC LIMIT 1) ans ON TRUE
                    WHERE aq.assignment_id=a.id
                ) s ON TRUE WHERE u.role='student' GROUP BY u.id ORDER BY value DESC,u.id LIMIT 20
            """).fetchall()
            label = "本周进步"
        else:
            rows = conn.execute("""
                SELECT u.id,u.username,COUNT(DISTINCT a.id) FILTER (WHERE a.created_at >= NOW() - INTERVAL '7 days' AND a.assignment_id IS NOT NULL) AS value
                FROM users u LEFT JOIN answers a ON a.user_id=u.id WHERE u.role='student' GROUP BY u.id ORDER BY value DESC,u.id LIMIT 20
            """).fetchall()
            label = "订正次数"
    return jsonify({"success": True, "board": board, "label": label, "ranking": [dict(row, score=row['value']) for row in rows]})


@app.route("/api/admin/drawing-attempts/<int:question_id>")
def admin_drawing_attempts(question_id):
    user, response, status = require_admin()
    if response:
        return response, status
    before = request.args.get("before", type=int)
    with get_db() as conn:
        question = conn.execute("SELECT * FROM questions WHERE id=%s AND question_type='drawing'", (question_id,)).fetchone()
        if not question:
            return jsonify({"success": False, "message": "绘图题不存在"}), 404
        rows = conn.execute(
            """
            SELECT id, drawing_score, drawing_status, drawing_error, drawing_elapsed_ms,
                   drawing_original_filename, drawing_algorithm_version, drawing_question_code, created_at,
                   drawing_result_data IS NOT NULL AS has_result,
                   drawing_data IS NOT NULL AS has_original
            FROM answers WHERE user_id=%s AND question_id=%s
              AND (%s::bigint IS NULL OR id < %s)
            ORDER BY id DESC LIMIT 11
            """, (user["id"], question_id, before, before),
        ).fetchall()
    has_more = len(rows) > 10
    attempts = [
        {**row, "created_at": row["created_at"].isoformat(),
         "original_path": f"/api/answer-drawings/{row['id']}" if row["has_original"] else None,
         "result_path": f"/api/answer-drawings/{row['id']}?result=1" if row["has_result"] else None}
        for row in rows[:10]
    ]
    return jsonify({"success": True, "attempts": attempts, "has_more": has_more,
                    "next_before": attempts[-1]["id"] if has_more else None})


@app.route("/api/admin/drawing-template/<int:question_id>")
def admin_drawing_template(question_id):
    _, response, status = require_admin()
    if response:
        return response, status
    with get_db() as conn:
        question = conn.execute("SELECT * FROM questions WHERE id=%s AND question_type='drawing'", (question_id,)).fetchone()
    mapping = drawing_mapping(question) if question else None
    if not mapping or not Path(mapping["template_path"]).is_file():
        return jsonify({"success": False, "message": "本题的答案模板不存在"}), 404
    return send_file(mapping["template_path"], mimetype="image/jpeg")


@app.route("/api/wrong_questions")
def wrong_questions():
    user, response, status = require_login()
    if response:
        return response, status
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT q.id AS question_id, q.chapter_id AS chapter, q.text, q.options, q.image_id,
                   q.question_type, q.knowledge_point, q.explanation, q.correct_answer AS correct,
                   q.source_key, q.algorithm_topic_id, q.algorithm_sub_id,
                   latest.id AS answer_id, latest.answer_text AS your_last_answer,
                   latest.drawing_score, latest.drawing_status, latest.drawing_error,
                   latest.has_result, stats.wrong_count
            FROM questions q
            JOIN LATERAL (
                SELECT id, answer_text, is_correct, drawing_score, drawing_status, drawing_error,
                       (drawing_result_data IS NOT NULL) AS has_result FROM answers
                WHERE user_id=%s AND question_id=q.id
                  AND (q.question_type <> 'drawing' OR drawing_score IN (65,75,85,95))
                ORDER BY id DESC LIMIT 1
            ) latest ON TRUE
            JOIN LATERAL (
                SELECT COUNT(*) AS wrong_count FROM answers
                WHERE user_id=%s AND question_id=q.id AND is_correct=FALSE
                  AND (q.question_type <> 'drawing' OR drawing_score IN (65,75,85,95))
            ) stats ON TRUE
            WHERE latest.is_correct=FALSE AND NOT q.retired
            ORDER BY q.chapter_id, q.display_order, q.id
            """,
            (user["id"], user["id"]),
        ).fetchall()
    result = [
        {**row, "image_path": image_url(row.pop("image_id")), "options": row["options"] or [],
         "question_code": (question_identity(row) or {}).get("question_code"),
         "drawing_result_path": f"/api/answer-drawings/{row['answer_id']}?result=1" if row.get("answer_id") and row.get("has_result") else None}
        for row in rows
    ]
    return jsonify({"success": True, "wrong_questions": result})


@app.route("/api/admin/questions")
def admin_questions():
    _, response, status = require_admin()
    if response:
        return response, status
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT q.id, q.chapter_id AS chapter, c.title AS chapter_title, q.text, q.options,
                   q.correct_answer, q.difficulty, q.question_type, q.knowledge_point,
                   q.explanation, q.image_id, q.source_key, q.algorithm_topic_id, q.algorithm_sub_id
            FROM questions q JOIN chapters c ON c.id=q.chapter_id
            WHERE NOT q.retired
            ORDER BY c.sort_order, q.display_order, q.id
            """
        ).fetchall()
    questions = [
        {**row, "revision": question_revision(row), "image_path": image_url(row["image_id"]), "options": row["options"] or [],
         "question_code": (question_identity(row) or {}).get("question_code")}
        for row in rows
    ]
    return jsonify({"success": True, "questions": questions, "total": len(questions)})


@app.route("/api/admin/drawing-engine")
def drawing_engine_status():
    _, response, status = require_admin()
    if response:
        return response, status
    with get_db() as conn:
        drawings = conn.execute("SELECT * FROM questions WHERE question_type='drawing' AND NOT retired").fetchall()
    templates = sorted({mapping['topic_id'] for q in drawings
                        if (mapping := drawing_mapping(q)) and Path(mapping['template_path']).is_file()})
    runtime = probe_runtime()
    return jsonify({
        "success": True,
        "engine_exists": DRAWING_ENGINE_EXE.exists(),
        **runtime,
        "engine_path": str(DRAWING_ENGINE_EXE),
        "algorithm_root": str(DRAWING_ALGORITHM_ROOT),
        "template_root": str(DRAWING_TEMPLATE_ROOT),
        "template_topics": templates,
        "score_threshold": DRAWING_SCORE_THRESHOLD,
        "score_points": DRAWING_POINTS,
        "sample_root": str(DRAWING_SAMPLE_ROOT),
        "sample_count": len(list(DRAWING_SAMPLE_ROOT.rglob("*.PNG"))) if DRAWING_SAMPLE_ROOT.exists() else 0,
    })


@app.route("/api/admin/drawing-samples")
def drawing_samples():
    _, response, status = require_admin()
    if response:
        return response, status
    if not DRAWING_SAMPLE_ROOT.exists():
        return jsonify({"success": True, "samples": [], "total": 0})
    samples = []
    for path in sorted(DRAWING_SAMPLE_ROOT.rglob("*")):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        samples.append({"name": path.name, "path": str(path), "size": path.stat().st_size})
    return jsonify({"success": True, "samples": samples, "total": len(samples)})


@app.route("/api/teacher/drawing-reviews")
def teacher_drawing_reviews():
    _, response, status = require_teacher()
    if response:
        return response, status
    username = (request.args.get("username") or "").strip().lower()
    review_status = (request.args.get("status") or "").strip().lower()
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT a.id AS answer_id, a.user_id, u.username, a.question_id, q.text,
                   q.source_key, a.drawing_question_code, a.drawing_score, a.drawing_status, a.drawing_error,
                   a.drawing_elapsed_ms, a.drawing_algorithm_version, a.created_at,
                   (a.drawing_result_data IS NOT NULL) AS has_result
            FROM answers a JOIN users u ON u.id=a.user_id JOIN questions q ON q.id=a.question_id
            WHERE q.question_type='drawing' AND a.drawing_data IS NOT NULL
            ORDER BY a.created_at DESC
            """
        ).fetchall()
    reviews = []
    for row in rows:
        if username and username not in row["username"].lower():
            continue
        if review_status and (row["drawing_status"] or "").lower() != review_status:
            continue
        item = dict(row)
        item["created_at"] = row["created_at"].isoformat() if row["created_at"] else None
        item["original_path"] = f"/api/answer-drawings/{row['answer_id']}"
        item["result_path"] = f"/api/answer-drawings/{row['answer_id']}?result=1" if row.get("has_result") else None
        reviews.append(item)
    return jsonify({"success": True, "reviews": reviews, "total": len(reviews)})


@app.route("/api/teacher/drawing-reviews.csv")
def export_drawing_reviews():
    _, response, status = require_teacher()
    if response:
        return response, status
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT a.id AS answer_id, u.username, q.source_key, a.drawing_question_code, a.drawing_score,
                   a.drawing_status, a.drawing_error, a.drawing_elapsed_ms, a.created_at
            FROM answers a JOIN users u ON u.id=a.user_id JOIN questions q ON q.id=a.question_id
            WHERE q.question_type='drawing' AND a.drawing_data IS NOT NULL
            ORDER BY a.created_at DESC
            """
        ).fetchall()
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["作答ID", "学生", "题目来源", "统一题号", "算法评分", "状态", "错误信息", "耗时(ms)", "提交时间"])
    for row in rows:
        writer.writerow([row["answer_id"], row["username"], row["source_key"], row["drawing_question_code"], row["drawing_score"], row["drawing_status"], row["drawing_error"], row["drawing_elapsed_ms"], row["created_at"].isoformat() if row["created_at"] else ""])
    return Response("\ufeff" + stream.getvalue(), mimetype="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=drawing-reviews.csv"})


@app.route("/api/teacher/students")
def teacher_students():
    teacher, response, status = require_teacher()
    if response:
        return response, status
    keyword = (request.args.get("keyword") or "").strip().lower()
    min_score = request.args.get("min_score", type=int)
    max_score = request.args.get("max_score", type=int)
    min_accuracy = request.args.get("min_accuracy", type=float)
    min_answers = request.args.get("min_answers", type=int)
    min_completed = request.args.get("min_completed_chapters", type=int)
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.username, u.score, COUNT(a.id) AS total_answers,
                   COUNT(a.id) FILTER (WHERE a.is_correct=TRUE) AS correct_answers,
                   COUNT(a.id) FILTER (WHERE a.is_correct=FALSE) AS wrong_answers
            FROM users u LEFT JOIN answers a ON a.user_id=u.id
              AND (a.drawing_data IS NULL OR a.drawing_score IN (65,75,85,95))
            WHERE u.role='student' GROUP BY u.id ORDER BY u.id
            """
        ).fetchall()
    for row in rows:
        refresh_user_progress(row["id"])
    with get_db() as conn:
        progress_rows = conn.execute(
            """
            SELECT user_id, COUNT(*) FILTER (WHERE is_completed) AS completed_chapters,
                   COUNT(*) FILTER (WHERE is_unlocked) AS unlocked_chapters
            FROM user_chapter_progress GROUP BY user_id
            """
        ).fetchall()
    progress_map = {row["user_id"]: row for row in progress_rows}
    students = []
    for row in rows:
        total = row["total_answers"] or 0
        correct = row["correct_answers"] or 0
        progress = progress_map.get(row["id"], {})
        item = {
            "id": row["id"], "username": row["username"], "score": row["score"],
            "total_answers": total, "correct_answers": correct,
            "wrong_answers": row["wrong_answers"] or 0,
            "accuracy": round(correct / total * 100, 2) if total else 0,
            "completed_chapters": progress.get("completed_chapters", 0),
            "unlocked_chapters": progress.get("unlocked_chapters", 0),
        }
        if keyword and keyword not in item["username"].lower():
            continue
        if min_score is not None and item["score"] < min_score:
            continue
        if max_score is not None and item["score"] > max_score:
            continue
        if min_accuracy is not None and item["accuracy"] < min_accuracy:
            continue
        if min_answers is not None and item["total_answers"] < min_answers:
            continue
        if min_completed is not None and item["completed_chapters"] < min_completed:
            continue
        students.append(item)
    students.sort(key=lambda item: (item["score"], item["accuracy"]), reverse=True)
    return jsonify({"success": True, "teacher": teacher["username"], "students": students})


def get_student(student_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT id, username FROM users WHERE id=%s AND role='student'", (student_id,)
        ).fetchone()


@app.route("/api/teacher/students/<int:student_id>/score", methods=["POST"])
def update_student_score(student_id):
    _, response, status = require_teacher()
    if response:
        return response, status
    try:
        score = int((request.get_json(silent=True) or {}).get("score"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "score 必须是整数"}), 400
    if score < 0:
        return jsonify({"success": False, "message": "score 不能小于 0"}), 400
    if not get_student(student_id):
        return jsonify({"success": False, "message": "学生不存在"}), 404
    with get_db() as conn:
        conn.execute("UPDATE users SET score=%s WHERE id=%s", (score, student_id))
    return jsonify({"success": True, "message": "积分更新成功", "student_id": student_id, "score": score})


@app.route("/api/teacher/students/<int:student_id>/reset_learning", methods=["POST"])
def reset_student_learning(student_id):
    _, response, status = require_teacher()
    if response:
        return response, status
    if not get_student(student_id):
        return jsonify({"success": False, "message": "学生不存在"}), 404
    with get_db() as conn:
        conn.execute("DELETE FROM answers WHERE user_id=%s", (student_id,))
        conn.execute("DELETE FROM chapter_challenge_progress WHERE user_id=%s", (student_id,))
        conn.execute("UPDATE users SET score=0 WHERE id=%s", (student_id,))
        conn.execute(
            "UPDATE user_chapter_progress SET is_unlocked=FALSE, is_completed=FALSE WHERE user_id=%s",
            (student_id,),
        )
    ensure_user_progress(student_id)
    refreshed = refresh_user_progress(student_id)
    return jsonify({"success": True, "message": "学习进度已重置（积分清零、闯关大冒险记录清空）", "chapter_statuses": refreshed})


@app.route("/api/teacher/students/<int:student_id>/unlock_chapter", methods=["POST"])
def unlock_student_chapter(student_id):
    _, response, status = require_teacher()
    if response:
        return response, status
    try:
        chapter = int((request.get_json(silent=True) or {}).get("chapter"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "chapter 参数无效"}), 400
    chapters = get_sorted_chapters()
    if chapter not in chapters:
        return jsonify({"success": False, "message": "章节不存在"}), 404
    if not get_student(student_id):
        return jsonify({"success": False, "message": "学生不存在"}), 404
    ensure_user_progress(student_id)
    with get_db() as conn:
        for item in chapters:
            if chapters.index(item) <= chapters.index(chapter):
                conn.execute(
                    "UPDATE user_chapter_progress SET is_unlocked=TRUE WHERE user_id=%s AND chapter_id=%s",
                    (student_id, item),
                )
    refresh_user_progress(student_id)
    return jsonify({"success": True, "message": f"已解锁到第{chapter}章"})


@app.route("/api/profile/stats")
def profile_stats():
    user, response, status = require_login()
    if response:
        return response, status
    refresh_user_progress(user["id"])
    with get_db() as conn:
        stats = conn.execute(
            """
            SELECT COUNT(*) AS total_answers,
                   COUNT(*) FILTER (WHERE is_correct=TRUE) AS correct_answers,
                   COUNT(*) FILTER (WHERE is_correct=FALSE) AS wrong_answers
            FROM answers a JOIN questions q ON q.id=a.question_id
            WHERE a.user_id=%s AND (q.question_type <> 'drawing' OR a.drawing_score IN (65,75,85,95))
            """,
            (user["id"],),
        ).fetchone()
        unresolved = conn.execute(
            """
            SELECT COUNT(*) AS count FROM (
                SELECT DISTINCT ON (question_id) question_id, is_correct
                FROM answers a JOIN questions q ON q.id=a.question_id
                WHERE a.user_id=%s AND (q.question_type <> 'drawing' OR a.drawing_score IN (65,75,85,95))
                ORDER BY question_id, a.id DESC
            ) latest WHERE is_correct=FALSE
            """,
            (user["id"],),
        ).fetchone()["count"]
        progress = conn.execute(
            """
            SELECT COUNT(*) FILTER (WHERE is_completed) AS completed_chapters,
                   COUNT(*) FILTER (WHERE is_unlocked) AS unlocked_chapters
            FROM user_chapter_progress WHERE user_id=%s
            """,
            (user["id"],),
        ).fetchone()
        assignment_rows = conn.execute("""
            SELECT a.id, COUNT(aq.question_id) AS total,
                   COUNT(ans.id) FILTER (WHERE ans.id IS NOT NULL) AS submitted,
                   COUNT(ans.id) FILTER (WHERE ans.is_correct OR ans.teacher_review_status='accepted') AS passed
            FROM assignments a JOIN assignment_students ass ON ass.assignment_id=a.id
            JOIN assignment_questions aq ON aq.assignment_id=a.id
            LEFT JOIN LATERAL (SELECT * FROM answers av WHERE av.assignment_id=a.id AND av.user_id=%s AND av.question_id=aq.question_id ORDER BY av.id DESC LIMIT 1) ans ON TRUE
            WHERE ass.student_id=%s GROUP BY a.id
        """, (user['id'], user['id'])).fetchall()
        praises = conn.execute("SELECT COUNT(*) AS count FROM student_praises WHERE student_id=%s", (user['id'],)).fetchone()['count'] if user['role'] == 'student' else 0
    total = stats["total_answers"] or 0
    correct = stats["correct_answers"] or 0
    return jsonify({"success": True, "stats": {
        "total_answers": total, "correct_answers": correct,
        "wrong_answers": stats["wrong_answers"] or 0,
        "accuracy": round(correct / total * 100, 2) if total else 0,
        "unresolved_wrong_count": unresolved, "score": user["score"],
        "completed_chapters": progress["completed_chapters"] or 0,
        "unlocked_chapters": progress["unlocked_chapters"] or 0,
        "praises_count": praises,
        "usual_score": round(sum((100 * row['passed'] / row['total']) if row['total'] else 0 for row in assignment_rows) / len(assignment_rows), 1) if assignment_rows else 0,
    }})


@app.route("/api/profile/password", methods=["POST"])
def change_password():
    user, response, status = require_login()
    if response:
        return response, status
    data = request.get_json(silent=True) or {}
    old_password = data.get("old_password") or ""
    new_password = data.get("new_password") or ""
    if old_password != user["password"]:
        return jsonify({"success": False, "message": "旧密码错误"}), 400
    if len(new_password) < 6:
        return jsonify({"success": False, "message": "新密码长度至少为 6 位"}), 400
    with get_db() as conn:
        conn.execute("UPDATE users SET password=%s WHERE id=%s", (new_password, user["id"]))
    return jsonify({"success": True, "message": "密码修改成功"})


@app.route("/api/teacher/students/<int:student_id>/reset_password", methods=["POST"])
def reset_student_password(student_id):
    _, response, status = require_teacher()
    if response:
        return response, status
    student = get_student(student_id)
    if not student:
        return jsonify({"success": False, "message": "学生不存在"}), 404
    new_password = (request.get_json(silent=True) or {}).get("new_password", "123456")
    if len(new_password) < 6:
        return jsonify({"success": False, "message": "新密码长度至少为 6 位"}), 400
    with get_db() as conn:
        conn.execute("UPDATE users SET password=%s WHERE id=%s", (new_password, student_id))
    return jsonify({"success": True, "message": "密码重置成功", "username": student["username"]})


register_learning(app, get_db, require_login, require_teacher, public_question)
register_chapter_quiz(app, get_db, require_login, check_answer,
                      refresh_user_progress, get_user_progress_map, public_question)
register_question_editor(app, get_db, require_admin, decode_drawing, drawing_mime, image_url)
register_challenge(app, get_db, require_login, check_answer, refresh_user_progress)
register_spatial_assessment(app, require_admin, require_teacher)


@app.route("/<path:path>")
def static_files(path):
    # Exercise answers and session/database configuration stay on the server.
    public_files = {'index.html','style.css','theme.css','readability.css','learning.js','script.js',
                    'chapter-videos.js','chapter-knowledge.js','chapter-knowledge.css',
                    'chapter-quiz.js','chapter-quiz.css','question-editor.js','question-editor.css',
                    'challenge.js','challenge.css'}
    if path in public_files:
        return send_from_directory(BASE_DIR, path)
    if path.startswith('assets/'):
        return send_from_directory(BASE_DIR / 'assets', path[len('assets/'):])
    abort(404)


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "0") == "1")
