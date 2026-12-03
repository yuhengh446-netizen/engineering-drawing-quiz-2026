"""Timed chapter quizzes with private, immutable question snapshots."""
from datetime import datetime, timedelta, timezone

from flask import jsonify, request
from psycopg.types.json import Jsonb


def ensure_quiz_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS chapter_quiz_attempts (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            chapter_id INTEGER NOT NULL REFERENCES chapters(id),
            chapter_title TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 120),
            started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at TIMESTAMPTZ NOT NULL,
            submitted_at TIMESTAMPTZ,
            status TEXT NOT NULL DEFAULT 'in_progress'
                CHECK (status IN ('in_progress', 'submitted')),
            questions JSONB NOT NULL,
            answers JSONB NOT NULL DEFAULT '{}'::jsonb,
            results JSONB,
            score INTEGER,
            correct_count INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_chapter_quiz_owner
            ON chapter_quiz_attempts(user_id, id DESC);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_chapter_quiz_one_active
            ON chapter_quiz_attempts(user_id) WHERE status='in_progress';
    """)


def register_chapter_quiz(app, get_db, require_login, check_answer,
                          refresh_user_progress, get_user_progress_map, public_question):
    def now():
        return datetime.now(timezone.utc)

    def finish(conn, attempt):
        if attempt['status'] == 'submitted':
            return attempt
        results = []
        for question in attempt['questions']:
            answer = attempt['answers'].get(str(question['id']), '')
            passed, _ = check_answer(question['question_type'], answer, question['correct_answer'])
            results.append({
                'question_id': question['id'], 'answer': answer,
                'is_correct': bool(answer.strip()) and passed,
                'correct_answer': question['correct_answer'],
                'explanation': question.get('explanation') or '本题暂未提供解析。',
                'knowledge_point': question.get('knowledge_point') or '',
            })
        correct = sum(result['is_correct'] for result in results)
        score = round(correct * 100 / len(results)) if results else 0
        return conn.execute("""
            UPDATE chapter_quiz_attempts SET status='submitted', submitted_at=%s,
                results=%s, score=%s, correct_count=%s WHERE id=%s RETURNING *
        """, (min(now(), attempt['expires_at']), Jsonb(results), score, correct, attempt['id'])).fetchone()

    def expire(conn, attempt):
        if attempt and attempt['status'] == 'in_progress' and now() >= attempt['expires_at']:
            return finish(conn, attempt)
        return attempt

    def serialize(attempt, summary=False):
        if not attempt:
            return None
        value = {key: attempt[key] for key in (
            'id', 'chapter_id', 'chapter_title', 'status', 'duration_minutes', 'score', 'correct_count')}
        for key in ('started_at', 'expires_at', 'submitted_at'):
            value[key] = attempt[key].isoformat() if attempt[key] else None
        value['server_now'] = now().isoformat()
        value['total'] = len(attempt['questions'])
        if not summary:
            value['questions'] = [{key: item for key, item in q.items()
                if key not in ('correct_answer', 'explanation', 'knowledge_point')}
                for q in attempt['questions']]
            value['answers'] = attempt['answers']
            if attempt['status'] == 'submitted':
                value['results'] = attempt['results']
        return value

    def response_for(attempt):
        return jsonify(success=True, attempt=serialize(attempt))

    def valid_answers(attempt, body):
        if not isinstance(body, dict) or not isinstance(body.get('answers', {}), dict):
            return None
        answers = body.get('answers', {})
        allowed = {str(q['id']) for q in attempt['questions']}
        if any(key not in allowed or not isinstance(value, str) or len(value) > 2000
               for key, value in answers.items()):
            return None
        return answers

    @app.get('/api/quizzes/current')
    def quiz_current():
        user, error, status = require_login()
        if error:
            return error, status
        with get_db() as conn:
            attempt = conn.execute("""SELECT * FROM chapter_quiz_attempts
                WHERE user_id=%s AND status='in_progress' FOR UPDATE""", (user['id'],)).fetchone()
            return response_for(expire(conn, attempt))

    @app.get('/api/quizzes')
    def quiz_history():
        user, error, status = require_login()
        if error:
            return error, status
        with get_db() as conn:
            attempts = conn.execute("""SELECT * FROM chapter_quiz_attempts WHERE user_id=%s
                ORDER BY id DESC LIMIT 30 FOR UPDATE""", (user['id'],)).fetchall()
            return jsonify(success=True, attempts=[serialize(expire(conn, item), summary=True) for item in attempts])

    @app.post('/api/quizzes')
    def quiz_create():
        user, error, status = require_login()
        if error:
            return error, status
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(success=False, message='测验参数无效'), 400
        chapter, count, minutes = body.get('chapter_id'), body.get('count', 10), body.get('duration_minutes', 15)
        if (type(chapter) is not int or chapter < 1 or type(count) is not int or not 1 <= count <= 50
                or type(minutes) is not int or not 1 <= minutes <= 120):
            return jsonify(success=False, message='请选择章节，题数为1–50，时间为1–120分钟'), 400
        if user['role'] == 'student':
            refresh_user_progress(user['id'])
            if not get_user_progress_map(user['id']).get(chapter, {}).get('is_unlocked'):
                return jsonify(success=False, message='该章节尚未解锁'), 403
        with get_db() as conn:
            # Serialize creation per account, including requests from several tabs.
            conn.execute('SELECT id FROM users WHERE id=%s FOR UPDATE', (user['id'],))
            current = conn.execute("""SELECT * FROM chapter_quiz_attempts
                WHERE user_id=%s AND status='in_progress' FOR UPDATE""", (user['id'],)).fetchone()
            current = expire(conn, current)
            if current and current['status'] == 'in_progress':
                return response_for(current)
            chapter_row = conn.execute('SELECT title FROM chapters WHERE id=%s', (chapter,)).fetchone()
            if not chapter_row:
                return jsonify(success=False, message='章节不存在'), 404
            rows = conn.execute("""SELECT * FROM questions WHERE chapter_id=%s
                AND question_type IN ('single','multiple','judge','fill')
                ORDER BY RANDOM() LIMIT %s""", (chapter, count)).fetchall()
            if not rows:
                return jsonify(success=False, message='本章暂无客观题，绘图题请在章节练习中提交批改。'), 400
            questions = [{**public_question(row), 'correct_answer': row['correct_answer'] or '',
                'explanation': row['explanation'] or '', 'knowledge_point': row['knowledge_point'] or ''}
                for row in rows]
            attempt = conn.execute("""INSERT INTO chapter_quiz_attempts
                (user_id,chapter_id,chapter_title,duration_minutes,expires_at,questions)
                VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
                (user['id'], chapter, chapter_row['title'], minutes, now() + timedelta(minutes=minutes), Jsonb(questions))).fetchone()
            return response_for(attempt)

    @app.get('/api/quizzes/<int:attempt_id>')
    def quiz_detail(attempt_id):
        user, error, status = require_login()
        if error:
            return error, status
        with get_db() as conn:
            attempt = conn.execute('SELECT * FROM chapter_quiz_attempts WHERE id=%s AND user_id=%s FOR UPDATE',
                                   (attempt_id, user['id'])).fetchone()
            if not attempt:
                return jsonify(success=False, message='测验记录不存在'), 404
            return response_for(expire(conn, attempt))

    @app.route('/api/quizzes/<int:attempt_id>/answers', methods=['PUT'])
    @app.route('/api/quizzes/<int:attempt_id>/submit', methods=['POST'])
    def quiz_save(attempt_id):
        user, error, status = require_login()
        if error:
            return error, status
        with get_db() as conn:
            attempt = conn.execute('SELECT * FROM chapter_quiz_attempts WHERE id=%s AND user_id=%s FOR UPDATE',
                                   (attempt_id, user['id'])).fetchone()
            if not attempt:
                return jsonify(success=False, message='测验记录不存在'), 404
            attempt = expire(conn, attempt)
            if attempt['status'] == 'submitted':
                return response_for(attempt)
            answers = valid_answers(attempt, request.get_json(silent=True))
            if answers is None:
                return jsonify(success=False, message='答案必须属于本次测验，且每题不超过2000字'), 400
            attempt = conn.execute('UPDATE chapter_quiz_attempts SET answers=%s WHERE id=%s RETURNING *',
                (Jsonb({**attempt['answers'], **answers}), attempt_id)).fetchone()
            if request.method == 'POST':
                attempt = finish(conn, attempt)
            return response_for(attempt)
