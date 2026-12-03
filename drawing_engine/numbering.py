"""Shared question identity and database backfill; no grading logic."""
import re


def source_identity(source):
    match = re.search(r"(?:^|/)(\d+-\d+)/\1-(\d+)\.(?:jpg|jpeg|png)$",
                      str(source or "").replace("\\", "/"), re.I)
    if not match:
        return None
    topic, sub = match.group(1), int(match.group(2))
    if sub < 1:
        return None
    return {"topic_id": topic, "sub_id": sub, "question_code": f"{topic}-{sub}"}


def question_identity(question):
    identity = source_identity(question.get("source_key"))
    if not identity:
        return None
    # A partially configured or conflicting identity must never silently grade another question.
    topic, sub = question.get("algorithm_topic_id"), question.get("algorithm_sub_id")
    if topic is not None or sub is not None:
        if topic != identity["topic_id"] or sub != identity["sub_id"]:
            return None
    return identity


def sync_question_numbers(conn):
    conn.execute("ALTER TABLE questions ADD COLUMN IF NOT EXISTS algorithm_topic_id TEXT")
    conn.execute("ALTER TABLE questions ADD COLUMN IF NOT EXISTS algorithm_sub_id INTEGER")
    conn.execute("ALTER TABLE answers ADD COLUMN IF NOT EXISTS drawing_question_code TEXT")
    cur = conn.execute("SELECT id, source_key, algorithm_topic_id, algorithm_sub_id, text FROM questions WHERE question_type='drawing'")
    seen = set()
    for row in cur.fetchall():
        question_id, source, topic, sub, title = tuple(row.values()) if isinstance(row, dict) else row
        identity = question_identity({"source_key": source, "algorithm_topic_id": topic, "algorithm_sub_id": sub})
        if not identity:
            raise ValueError(f"绘图题 {question_id} 的题号来源无效或与已绑定的算法题号冲突")
        code = identity["question_code"]
        if code in seen:
            raise ValueError(f"绘图题号重复：{code}")
        seen.add(code)
        title = re.sub(r"^习题\s*\d+-\d+(?:[（(]\d+[）)]|-\d+)\s*[：:]",
                       f"习题 {code}：", title or "")
        conn.execute(
            "UPDATE questions SET algorithm_topic_id=%s,algorithm_sub_id=%s,text=%s WHERE id=%s",
            (identity["topic_id"], identity["sub_id"], title, question_id),
        )
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS questions_drawing_number_unique
        ON questions(algorithm_topic_id, algorithm_sub_id) WHERE question_type='drawing'
    """)
    conn.execute("""
        UPDATE answers a SET drawing_question_code=q.algorithm_topic_id || '-' || q.algorithm_sub_id::text
        FROM questions q WHERE q.id=a.question_id AND q.question_type='drawing'
          AND a.drawing_question_code IS NULL
    """)
