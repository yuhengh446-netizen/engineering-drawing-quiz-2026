"""Administrator question maintenance without changing question identity."""
import hashlib
import json
import uuid
import base64
import binascii
import io

from flask import jsonify, request
from psycopg.types.json import Jsonb
from PIL import Image, UnidentifiedImageError


QUESTION_EDIT_FIELDS = ("text", "options", "correct_answer", "difficulty", "knowledge_point", "explanation")


def question_revision(row):
    """A content token prevents an older editor from silently replacing a newer save."""
    snapshot = {key: row.get(key) for key in (*QUESTION_EDIT_FIELDS, "image_id")}
    return hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def validate_question_edit(data, existing):
    if not isinstance(data, dict):
        raise ValueError("请提交有效的题目内容")
    if set(data) - set(QUESTION_EDIT_FIELDS) - {"revision", "image_data"}:
        raise ValueError("仅可修改题干、选项、答案、难度、知识点和解析")
    if any(key not in data for key in QUESTION_EDIT_FIELDS):
        raise ValueError("题目编辑内容不完整，请重新打开编辑窗口")
    values = {}
    for key, label, limit in (("text", "题干", 10000), ("knowledge_point", "知识点", 500),
                              ("explanation", "解析", 20000), ("correct_answer", "答案", 2000)):
        value = data[key]
        if value is None and key != "text":
            value = ""
        if not isinstance(value, str):
            raise ValueError(f"{label}须为文本")
        values[key] = value.strip()
        if len(values[key]) > limit:
            raise ValueError(f"{label}不能超过 {limit} 个字符")
    if not values["text"]:
        raise ValueError("请填写题干")
    difficulty = data["difficulty"]
    if type(difficulty) is not int or not 1 <= difficulty <= 3:
        raise ValueError("难度须为 1、2 或 3")
    values["difficulty"] = difficulty
    options = data["options"]
    if not isinstance(options, list) or len(options) > 5 or any(not isinstance(item, str) for item in options):
        raise ValueError("选项须为最多 5 项的文本列表")
    options = [item.strip() for item in options]
    if any(len(item) > 5000 for item in options):
        raise ValueError("每个选项不能超过 5000 个字符")
    question_type = existing["question_type"]
    if question_type in ("single", "multiple"):
        if len(options) < 2 or any(not item for item in options):
            raise ValueError("选择题须填写 2 至 5 个非空选项")
        answer = values["correct_answer"].upper()
        allowed = "ABCDE"[:len(options)]
        if not answer or any(letter not in allowed for letter in answer):
            raise ValueError("答案只能包含已有选项的字母编号")
        if question_type == "single" and len(answer) != 1:
            raise ValueError("单选题只能设置一个正确答案")
        values["correct_answer"] = "".join(sorted(set(answer)))
    elif question_type == "judge":
        answer = {"T": "T", "TRUE": "T", "正确": "T", "对": "T", "F": "F", "FALSE": "F", "错误": "F", "错": "F"}.get(values["correct_answer"].upper())
        if answer is None:
            raise ValueError("判断题答案请选择正确或错误")
        values["correct_answer"] = answer
        options = []
    elif question_type == "fill":
        if not values["correct_answer"] or any(not value.strip() for value in values["correct_answer"].split("|")):
            raise ValueError("请填写填空题答案，多个等价答案用 | 分隔且不能为空")
        options = []
    elif question_type == "drawing":
        values["correct_answer"] = existing["correct_answer"]
        options = existing["options"] or []
    values["options"] = options
    return values


def register_question_editor(app, get_db, require_admin, decode_drawing, drawing_mime, image_url):
    def image_bytes(data, question_type):
        if "image_data" not in data:
            return None
        if question_type == "drawing":
            raise ValueError("绘图题的题图与批改模板绑定，不能在这里替换")
        encoded = data["image_data"]
        try:
            if not isinstance(encoded, str):
                raise ValueError()
            header, _, content = encoded.partition(",")
            if header not in ("data:image/png;base64", "data:image/jpeg;base64", "data:image/jpg;base64"):
                raise ValueError()
            payload = base64.b64decode(content, validate=True)
            if not payload or len(payload) > 6 * 1024 * 1024:
                raise ValueError()
            with Image.open(io.BytesIO(payload)) as img:
                if img.format not in ("PNG", "JPEG") or img.width > 12000 or img.height > 12000 or img.width * img.height > 40_000_000:
                    raise ValueError()
                img.verify()
            with Image.open(io.BytesIO(payload)) as img:
                img.load()
            return payload
        except (ValueError, binascii.Error, OSError, UnidentifiedImageError, Image.DecompressionBombError):
            raise ValueError("题图须为不超过 6MB 的有效 PNG 或 JPG 图片，单边不超过 12000 像素") from None

    def save_image(conn, payload):
        mime = drawing_mime(payload)
        filename = "question-" + uuid.uuid4().hex + (".png" if mime == "image/png" else ".jpg")
        return conn.execute("INSERT INTO question_images(filename,mime_type,image_data) VALUES(%s,%s,%s) RETURNING id",
                            (filename, mime, payload)).fetchone()["id"]

    def serialize(row):
        return {**{key: row[key] for key in QUESTION_EDIT_FIELDS}, "id": row["id"],
                "revision": question_revision(row), "image_path": image_url(row["image_id"])}

    @app.route("/api/admin/questions/<int:question_id>", methods=["PUT"])
    def update_admin_question(question_id):
        _, response, status = require_admin()
        if response:
            return response, status
        data = request.get_json(silent=True)
        with get_db() as conn:
            existing = conn.execute("SELECT * FROM questions WHERE id=%s AND NOT retired FOR UPDATE", (question_id,)).fetchone()
            if not existing:
                return jsonify({"success": False, "message": "题目不存在"}), 404
            try:
                values = validate_question_edit(data, existing)
                payload = image_bytes(data, existing["question_type"])
            except ValueError as exc:
                return jsonify({"success": False, "message": str(exc)}), 400
            if data.get("revision") != question_revision(existing):
                return jsonify({"success": False, "message": "这道题已被更新，请关闭编辑窗口并刷新题库后重试"}), 409
            image_id = save_image(conn, payload) if payload else existing["image_id"]
            row = conn.execute("""
                UPDATE questions SET text=%s, options=%s, correct_answer=%s, difficulty=%s,
                    knowledge_point=%s, explanation=%s, image_id=%s WHERE id=%s RETURNING *
            """, (values["text"], Jsonb(values["options"]), values["correct_answer"], values["difficulty"],
                  values["knowledge_point"], values["explanation"], image_id, question_id)).fetchone()
        return jsonify({"success": True, "message": "题目已保存", "question": serialize(row)})

    def validate_new(data, chapter_ids):
        if not isinstance(data, dict):
            raise ValueError("题目须为 JSON 对象")
        chapter_id = data.get("chapter_id")
        if type(chapter_id) is not int or chapter_id not in chapter_ids:
            raise ValueError("请选择有效章节编号")
        question_type = data.get("question_type")
        if question_type not in ("single", "multiple", "judge", "fill"):
            raise ValueError("新题题型须为 single、multiple、judge 或 fill")
        edit_data = {key: value for key, value in data.items() if key not in ("chapter_id", "question_type")}
        for key, default in (("options", []), ("difficulty", 1), ("knowledge_point", ""), ("explanation", "")):
            edit_data.setdefault(key, default)
        values = validate_question_edit(edit_data, {"question_type": question_type})
        payload = image_bytes(data, question_type)
        return {**values, "chapter_id": chapter_id, "question_type": question_type, "image_bytes": payload}

    def insert_question(conn, values):
        image_id = save_image(conn, values["image_bytes"]) if values["image_bytes"] else None
        return conn.execute("""
            INSERT INTO questions(chapter_id,text,options,correct_answer,difficulty,knowledge_point,
                explanation,question_type,image_id,source_key,display_order)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                (SELECT COALESCE(MAX(display_order),0)+1 FROM questions WHERE chapter_id=%s)) RETURNING *
        """, (values["chapter_id"], values["text"], Jsonb(values["options"]), values["correct_answer"],
              values["difficulty"], values["knowledge_point"], values["explanation"], values["question_type"],
              image_id, "admin:" + uuid.uuid4().hex, values["chapter_id"])).fetchone()

    @app.route("/api/admin/questions", methods=["POST"])
    def create_admin_question():
        _, response, status = require_admin()
        if response:
            return response, status
        with get_db() as conn:
            chapter_ids = {row["id"] for row in conn.execute("SELECT id FROM chapters").fetchall()}
            try:
                values = validate_new(request.get_json(silent=True), chapter_ids)
            except ValueError as exc:
                return jsonify({"success": False, "message": str(exc)}), 400
            row = insert_question(conn, values)
        return jsonify({"success": True, "message": "题目已新增", "question": serialize(row)}), 201

    @app.route("/api/admin/questions/import", methods=["POST"])
    def import_admin_questions():
        _, response, status = require_admin()
        if response:
            return response, status
        data = request.get_json(silent=True)
        items = data.get("questions") if isinstance(data, dict) else None
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            return jsonify({"success": False, "message": "导入文件须包含 questions 列表，每批 1 至 100 道题"}), 400
        with get_db() as conn:
            chapter_ids = {row["id"] for row in conn.execute("SELECT id FROM chapters").fetchall()}
            validated, errors = [], []
            for index, item in enumerate(items, 1):
                try:
                    validated.append(validate_new(item, chapter_ids))
                except ValueError as exc:
                    errors.append(f"第 {index} 题：{exc}")
            if errors:
                return jsonify({"success": False, "message": "导入未保存，请修正以下内容", "errors": errors}), 400
            inserted = [insert_question(conn, item)["id"] for item in validated]
        return jsonify({"success": True, "message": f"已导入 {len(inserted)} 道题", "count": len(inserted), "ids": inserted}), 201


