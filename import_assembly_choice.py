"""将组合体试题选择 Word 题库导入现有 PostgreSQL 数据库。"""
import json

import app
from migrate_to_postgres import ASSEMBLY_CHOICE_QUESTIONS


def insert_image_dict(conn, path, source_path):
    import mimetypes
    return conn.execute(
        """
        INSERT INTO question_images(filename, mime_type, image_data, source_path)
        VALUES(%s, %s, %s, %s)
        ON CONFLICT(source_path) DO UPDATE SET
            filename=EXCLUDED.filename, mime_type=EXCLUDED.mime_type,
            image_data=EXCLUDED.image_data
        RETURNING id
        """,
        (path.name, mimetypes.guess_type(path.name)[0] or 'application/octet-stream', path.read_bytes(), source_path),
    ).fetchone()['id']


def main():
    with app.get_db() as conn:
        conn.execute(
            """
            INSERT INTO chapters(id, title, sort_order) VALUES(10, '组合体试题选择', 10)
            ON CONFLICT(id) DO UPDATE SET title=EXCLUDED.title, sort_order=EXCLUDED.sort_order
            """
        )
        for display_order, question in enumerate(ASSEMBLY_CHOICE_QUESTIONS, 1):
            path = app.BASE_DIR / 'assets' / 'questions' / '组合体选择' / question['image']
            image_id = insert_image_dict(conn, path, path.relative_to(app.BASE_DIR).as_posix())
            conn.execute(
                """
                INSERT INTO questions(
                    chapter_id, text, options, correct_answer, difficulty, image_id,
                    question_type, knowledge_point, explanation, display_order, source_key
                ) VALUES(10, %s, %s::jsonb, %s, 2, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(source_key) DO UPDATE SET
                    chapter_id=EXCLUDED.chapter_id, text=EXCLUDED.text, options=EXCLUDED.options,
                    correct_answer=EXCLUDED.correct_answer, image_id=EXCLUDED.image_id,
                    question_type=EXCLUDED.question_type, knowledge_point=EXCLUDED.knowledge_point,
                    explanation=EXCLUDED.explanation, display_order=EXCLUDED.display_order
                """,
                (
                    question['text'], json.dumps(question['options'], ensure_ascii=False), question['correct'],
                    image_id, question['type'], question['knowledge'], question['explanation'],
                    display_order, question['source_key'],
                ),
            )
        users = conn.execute("SELECT id, role FROM users").fetchall()
        for user in users:
            conn.execute(
                """
                INSERT INTO user_chapter_progress(user_id, chapter_id, is_unlocked, is_completed)
                VALUES(%s, 10, %s, FALSE) ON CONFLICT(user_id, chapter_id) DO NOTHING
                """,
                (user['id'], user['role'] in ('teacher', 'admin')),
            )
        count = conn.execute("SELECT COUNT(*) AS n FROM questions WHERE chapter_id=10").fetchone()['n']
    print(f'已导入组合体试题选择章节：{count} 道')


if __name__ == '__main__':
    main()
