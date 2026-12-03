"""Assignments, revision history, targeted practice and private question discussions."""
from datetime import datetime, timezone
import math

from flask import jsonify, request
from flask import Response
import csv
import io
from psycopg.types.json import Jsonb
from drawing_engine.numbering import question_identity
from chapter_challenge import ensure_challenge_schema


def ensure_learning_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS assignments (
            id BIGSERIAL PRIMARY KEY,
            teacher_id BIGINT NOT NULL REFERENCES users(id),
            title TEXT NOT NULL, instructions TEXT NOT NULL DEFAULT '',
            due_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE TABLE IF NOT EXISTS assignment_students (
            assignment_id BIGINT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
            student_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            PRIMARY KEY (assignment_id, student_id)
        );
        CREATE TABLE IF NOT EXISTS assignment_questions (
            assignment_id BIGINT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
            question_id BIGINT NOT NULL REFERENCES questions(id), position INTEGER NOT NULL,
            PRIMARY KEY (assignment_id, question_id)
        );
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS assignment_id BIGINT REFERENCES assignments(id);
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS feedback_text TEXT;
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS reference_answer TEXT;
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS teacher_review_status TEXT;
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS teacher_feedback TEXT;
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS teacher_score INTEGER;
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS teacher_annotation JSONB;
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS reviewed_by BIGINT REFERENCES users(id);
        ALTER TABLE answers ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ;
        CREATE TABLE IF NOT EXISTS answer_review_events (
            id BIGSERIAL PRIMARY KEY,
            answer_id BIGINT NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
            reviewer_id BIGINT NOT NULL REFERENCES users(id),
            status TEXT NOT NULL CHECK (status IN ('accepted','revision')),
            score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
            feedback TEXT NOT NULL, annotation JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_answers_assignment ON answers(assignment_id, user_id, question_id, id DESC);
        CREATE TABLE IF NOT EXISTS question_threads (
            id BIGSERIAL PRIMARY KEY,
            question_id BIGINT NOT NULL REFERENCES questions(id),
            student_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            teacher_id BIGINT NOT NULL REFERENCES users(id),
            assignment_id BIGINT REFERENCES assignments(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE TABLE IF NOT EXISTS question_messages (
            id BIGSERIAL PRIMARY KEY,
            thread_id BIGINT NOT NULL REFERENCES question_threads(id) ON DELETE CASCADE,
            author_id BIGINT NOT NULL REFERENCES users(id),
            body TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_question_messages_thread ON question_messages(thread_id, id);
        CREATE TABLE IF NOT EXISTS student_notifications (
            id BIGSERIAL PRIMARY KEY, student_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
            link TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), read_at TIMESTAMPTZ
        );
        CREATE INDEX IF NOT EXISTS idx_student_notifications ON student_notifications(student_id, read_at, created_at DESC);
        CREATE TABLE IF NOT EXISTS student_praises (
            id BIGSERIAL PRIMARY KEY,
            student_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            teacher_id BIGINT NOT NULL REFERENCES users(id),
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_student_praises_student ON student_praises(student_id, created_at DESC);
    """)
    ensure_challenge_schema(conn)


def assignment_access(conn, user, assignment_id, question_id=None):
    row = conn.execute("SELECT * FROM assignments WHERE id=%s", (assignment_id,)).fetchone()
    if not row:
        return None
    if user['role'] == 'student':
        if not conn.execute("SELECT 1 FROM assignment_students WHERE assignment_id=%s AND student_id=%s",
                            (assignment_id, user['id'])).fetchone():
            return None
    elif user['role'] != 'admin' and row['teacher_id'] != user['id']:
        return None
    if question_id is not None and not conn.execute(
        "SELECT 1 FROM assignment_questions WHERE assignment_id=%s AND question_id=%s",
        (assignment_id, question_id),
    ).fetchone():
        return None
    return row


def question_access(conn, user, question_id):
    if user['role'] in ('teacher', 'admin'):
        return True
    return bool(conn.execute("""
        SELECT 1 FROM questions q WHERE q.id=%s AND (
            EXISTS (SELECT 1 FROM user_chapter_progress p WHERE p.user_id=%s
                    AND p.chapter_id=q.chapter_id AND p.is_unlocked)
            OR EXISTS (SELECT 1 FROM assignment_questions aq JOIN assignment_students s
                       ON s.assignment_id=aq.assignment_id WHERE aq.question_id=q.id AND s.student_id=%s)
            OR EXISTS (SELECT 1 FROM answers a WHERE a.question_id=q.id AND a.user_id=%s)
        )
    """, (question_id, user['id'], user['id'], user['id'])).fetchone())


def knowledge(row):
    return (row.get('knowledge_point') or '').strip() or f"第{row['chapter_id']}章基础知识"


def valid_answer(row):
    return row['question_type'] != 'drawing' or row['drawing_score'] in (65, 75, 85, 95)


def score_of(row):
    if not valid_answer(row):
        return None
    return row['drawing_score'] if row['question_type'] == 'drawing' else (100 if row['is_correct'] else 0)


def iso(value):
    return value.isoformat() if value else None


def valid_annotation(value):
    if not isinstance(value, dict) or set(value) != {'strokes'}:
        return False
    strokes = value['strokes']
    if not isinstance(strokes, list) or len(strokes) > 80:
        return False
    for stroke in strokes:
        if not isinstance(stroke, dict) or set(stroke) != {'kind', 'points'} or stroke['kind'] not in ('pen', 'ellipse'):
            return False
        points = stroke['points']
        if not isinstance(points, list) or not 2 <= len(points) <= 1000 or (stroke['kind'] == 'ellipse' and len(points) != 2):
            return False
        for point in points:
            if not isinstance(point, list) or len(point) != 2 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0 <= v <= 1 for v in point):
                return False
    return True


def register_learning(app, get_db, require_login, require_teacher, public_question):
    def fail(message, status=400):
        return jsonify(success=False, message=message), status

    def ids(value):
        if not isinstance(value, list) or not value or len(value) > 1000:
            raise ValueError()
        if any(type(item) is not int or item <= 0 for item in value):
            raise ValueError()
        return list(dict.fromkeys(value))

    def summary(conn, assignment, student_id):
        questions = conn.execute("""
            SELECT q.*, a.id AS answer_id, a.is_correct, a.drawing_score, a.created_at AS submitted_at,
                   a.teacher_review_status, a.teacher_feedback, a.teacher_score
            FROM assignment_questions aq JOIN questions q ON q.id=aq.question_id
            LEFT JOIN LATERAL (
                SELECT * FROM answers WHERE assignment_id=aq.assignment_id AND question_id=q.id AND user_id=%s
                AND (q.question_type <> 'drawing' OR drawing_score IN (65,75,85,95)) ORDER BY id DESC LIMIT 1
            ) a ON TRUE WHERE aq.assignment_id=%s ORDER BY aq.position
        """, (student_id, assignment['id'])).fetchall()
        submitted = sum(q['answer_id'] is not None for q in questions)
        passed = sum(((q['question_type'] != 'drawing' and bool(q.get('is_correct'))) or
                      (q['question_type'] == 'drawing' and q.get('teacher_review_status') == 'accepted')) for q in questions)
        pending_review = any(q['answer_id'] is not None and q['question_type'] == 'drawing'
                             and q.get('teacher_review_status') in (None, 'pending') for q in questions)
        scores = [q['teacher_score'] if q['teacher_score'] is not None else score_of(q)
                  for q in questions if q['answer_id'] is not None]
        return {
            'total': len(questions), 'submitted': submitted, 'passed': passed,
            'status': 'completed' if submitted == len(questions) and passed == len(questions) and not pending_review
                      else 'revision' if submitted == len(questions) and any(q['teacher_review_status'] == 'revision' or
                                                                              (q['question_type'] != 'drawing' and not q['is_correct']) for q in questions)
                      else 'pending_review' if pending_review else 'in_progress' if submitted else 'pending',
            'score': round(sum(scores) / len(questions), 1) if questions and submitted else None,
            'late': any(q['submitted_at'] and q['submitted_at'] > assignment['due_at'] for q in questions),
            'questions': [dict(public_question(q), submitted=q['answer_id'] is not None,
                               passed=((q['question_type'] != 'drawing' and bool(q.get('is_correct'))) or
                                       (q['question_type'] == 'drawing' and q.get('teacher_review_status') == 'accepted')),
                               score=q.get('teacher_score') if q.get('teacher_score') is not None else (score_of(q) if q['answer_id'] else None),
                               review_status=q.get('teacher_review_status'), teacher_feedback=q.get('teacher_feedback'))
                          for q in questions],
        }

    def assignment_payload(row):
        return dict(row, created_at=iso(row['created_at']), due_at=iso(row['due_at']),
                    overdue=row['due_at'] < datetime.now(timezone.utc))

    @app.route('/api/learning/catalog')
    def learning_catalog():
        user, response, status = require_teacher()
        if response:
            return response, status
        with get_db() as conn:
            students = conn.execute("SELECT id, username FROM users WHERE role='student' ORDER BY username").fetchall()
            questions = conn.execute('SELECT * FROM questions WHERE NOT retired ORDER BY chapter_id, display_order, id').fetchall()
        return jsonify(success=True, students=students, questions=[public_question(q) for q in questions])

    @app.route('/api/learning/assignments', methods=['GET', 'POST'])
    def learning_assignments():
        user, response, status = require_login()
        if response:
            return response, status
        if request.method == 'POST':
            if user['role'] not in ('teacher', 'admin'):
                return fail('仅老师可以布置作业', 403)
            data = request.get_json(silent=True) or {}
            try:
                title = str(data.get('title') or '').strip()
                instructions = str(data.get('instructions') or '').strip()
                due = datetime.fromisoformat(str(data.get('due_at', '')).replace('Z', '+00:00'))
                question_ids, student_ids = ids(data.get('question_ids')), ids(data.get('student_ids'))
                if not title or len(title) > 120 or len(instructions) > 3000 or due.tzinfo is None or due <= datetime.now(timezone.utc):
                    raise ValueError()
            except (ValueError, TypeError):
                return fail('请填写标题、未来的截止时间，并选择题目和学生（标题最多120字，说明最多3000字）')
            with get_db() as conn:
                count_q = conn.execute('SELECT COUNT(*) AS n FROM questions WHERE id=ANY(%s) AND NOT retired', (question_ids,)).fetchone()['n']
                count_s = conn.execute("SELECT COUNT(*) AS n FROM users WHERE id=ANY(%s) AND role='student'", (student_ids,)).fetchone()['n']
                if count_q != len(question_ids) or count_s != len(student_ids):
                    return fail('选择的题目或学生已不存在，请刷新后重试')
                row = conn.execute('INSERT INTO assignments(teacher_id,title,instructions,due_at) VALUES(%s,%s,%s,%s) RETURNING id',
                                   (user['id'], title, instructions, due)).fetchone()
                for position, qid in enumerate(question_ids):
                    conn.execute('INSERT INTO assignment_questions VALUES(%s,%s,%s)', (row['id'], qid, position))
                for sid in student_ids:
                    conn.execute('INSERT INTO assignment_students VALUES(%s,%s)', (row['id'], sid))
            return jsonify(success=True, id=row['id'])
        with get_db() as conn:
            student_filter = request.args.get('student_id', type=int) if user['role'] in ('teacher', 'admin') else None
            rows = conn.execute("""
                SELECT a.*, u.username AS teacher_name FROM assignments a JOIN users u ON u.id=a.teacher_id
                WHERE ((%s='admin') OR (%s='teacher' AND a.teacher_id=%s)
                OR (%s='student' AND EXISTS(SELECT 1 FROM assignment_students s WHERE s.assignment_id=a.id AND s.student_id=%s)))
                AND (%s::bigint IS NULL OR EXISTS(SELECT 1 FROM assignment_students sf WHERE sf.assignment_id=a.id AND sf.student_id=%s))
                ORDER BY a.due_at DESC, a.id DESC
            """, (user['role'], user['role'], user['id'], user['role'], user['id'], student_filter, student_filter)).fetchall()
            result = []
            for row in rows:
                item = assignment_payload(row)
                if user['role'] == 'student':
                    item.update(summary(conn, row, user['id']))
                    item.pop('questions')
                else:
                    item['total'] = conn.execute('SELECT COUNT(*) AS n FROM assignment_questions WHERE assignment_id=%s', (row['id'],)).fetchone()['n']
                    item['student_count'] = conn.execute('SELECT COUNT(*) AS n FROM assignment_students WHERE assignment_id=%s', (row['id'],)).fetchone()['n']
                    if student_filter is not None:
                        item.update(summary(conn, row, student_filter))
                        item.pop('questions', None)
                result.append(item)
        return jsonify(success=True, assignments=result)

    @app.route('/api/learning/todo')
    def learning_todo():
        user, response, status = require_login()
        if response:
            return response, status
        with get_db() as conn:
            items = []
            if user['role'] == 'student':
                rows = conn.execute("""
                    SELECT a.id,a.title,a.due_at,COUNT(aq.question_id) AS total,
                           COUNT(ans.id) AS submitted, COUNT(ans.id) FILTER (WHERE ans.is_correct) AS passed
                    FROM assignments a JOIN assignment_students s ON s.assignment_id=a.id
                    JOIN assignment_questions aq ON aq.assignment_id=a.id
                    LEFT JOIN LATERAL (SELECT * FROM answers WHERE assignment_id=a.id AND user_id=%s AND question_id=aq.question_id ORDER BY id DESC LIMIT 1) ans ON TRUE
                    WHERE s.student_id=%s GROUP BY a.id ORDER BY a.due_at ASC LIMIT 8
                """, (user['id'],user['id'])).fetchall()
                for row in rows:
                    status_text = '已完成' if row['submitted'] == row['total'] and row['passed'] == row['total'] else '待完成' if not row['submitted'] else '待订正'
                    items.append({'kind':'assignment','title':row['title'],'body':f"{status_text} · {row['submitted']}/{row['total']} 题 · 截止 {row['due_at'].strftime('%m月%d日 %H:%M')}", 'link':f"assignmentsPage:{row['id']}", 'priority':0 if status_text != '已完成' else 2})
                notifications = conn.execute('SELECT id,kind,title,body,link,created_at FROM student_notifications WHERE student_id=%s AND read_at IS NULL ORDER BY created_at DESC LIMIT 8',(user['id'],)).fetchall()
                items.extend({'kind':n['kind'],'title':n['title'],'body':n['body'],'link':n['link'],'notification_id':n['id'],'priority':0} for n in notifications)
        items.sort(key=lambda item:(item['priority'],item.get('body','')))
        return jsonify(success=True, items=items[:12])

    @app.route('/api/learning/notifications/<int:notification_id>/read', methods=['POST'])
    def read_learning_notification(notification_id):
        user, response, status = require_login()
        if response: return response, status
        with get_db() as conn:
            conn.execute('UPDATE student_notifications SET read_at=NOW() WHERE id=%s AND student_id=%s',(notification_id,user['id']))
        return jsonify(success=True)

    @app.route('/api/learning/praises')
    def learning_praises():
        user, response, status = require_login()
        if response: return response, status
        with get_db() as conn:
            rows = conn.execute('''
                SELECT p.id,p.title,p.body,p.created_at,u.username AS teacher_name
                FROM student_praises p JOIN users u ON u.id=p.teacher_id
                WHERE p.student_id=%s ORDER BY p.created_at DESC LIMIT 12
            ''', (user['id'],)).fetchall()
        return jsonify(success=True, praises=[dict(row, created_at=iso(row['created_at'])) for row in rows])

    @app.route('/api/learning/assignments/<int:assignment_id>')
    def learning_assignment(assignment_id):
        user, response, status = require_login()
        if response:
            return response, status
        with get_db() as conn:
            row = assignment_access(conn, user, assignment_id)
            if not row:
                return fail('无权访问此作业', 403)
            item = assignment_payload(row)
            if user['role'] == 'student':
                item.update(summary(conn, row, user['id']))
            else:
                students = conn.execute('SELECT u.id,u.username FROM assignment_students s JOIN users u ON u.id=s.student_id WHERE assignment_id=%s ORDER BY u.username', (assignment_id,)).fetchall()
                item['students'] = [dict(s, **summary(conn, row, s['id'])) for s in students]
                item['questions'] = [public_question(q) for q in conn.execute('SELECT q.* FROM assignment_questions aq JOIN questions q ON q.id=aq.question_id WHERE aq.assignment_id=%s ORDER BY aq.position', (assignment_id,)).fetchall()]
        return jsonify(success=True, assignment=item)

    @app.route('/api/learning/questions/<int:question_id>')
    def learning_question(question_id):
        user, response, status = require_login()
        if response:
            return response, status
        with get_db() as conn:
            if not question_access(conn, user, question_id):
                return fail('该题尚未开放', 403)
            q = conn.execute('SELECT * FROM questions WHERE id=%s', (question_id,)).fetchone()
            if not q:
                return fail('题目不存在', 404)
        return jsonify(success=True, question=public_question(q))

    @app.get('/api/learning/history-questions')
    def learning_history_questions():
        user, response, status = require_login()
        if response:
            return response, status
        if user['role'] != 'student':
            return fail('请使用学生账号查看作答历史', 403)
        with get_db() as conn:
            rows = conn.execute('''
                SELECT q.id AS question_id, q.text, q.chapter_id, q.question_type,
                       q.source_key, q.algorithm_topic_id, q.algorithm_sub_id,
                       a.assignment_id, asg.title AS assignment_title,
                       COUNT(*) AS attempt_count, MAX(a.created_at) AS last_submitted_at
                FROM answers a JOIN questions q ON q.id=a.question_id
                LEFT JOIN assignments asg ON asg.id=a.assignment_id
                WHERE a.user_id=%s AND (
                    a.assignment_id IS NULL OR (
                        EXISTS (SELECT 1 FROM assignment_students ast
                                WHERE ast.assignment_id=a.assignment_id AND ast.student_id=a.user_id)
                        AND EXISTS (SELECT 1 FROM assignment_questions aq
                                    WHERE aq.assignment_id=a.assignment_id AND aq.question_id=a.question_id)
                    )
                )
                GROUP BY q.id, a.assignment_id, asg.id
                ORDER BY MAX(a.created_at) DESC, MAX(a.id) DESC
            ''', (user['id'],)).fetchall()
        questions = [dict(
            question_id=row['question_id'], text=row['text'], chapter_id=row['chapter_id'],
            question_type=row['question_type'],
            question_code=(question_identity(row) or {}).get('question_code'),
            assignment_id=row['assignment_id'], assignment_title=row['assignment_title'],
            attempt_count=row['attempt_count'], last_submitted_at=iso(row['last_submitted_at']),
        ) for row in rows]
        return jsonify(success=True, questions=questions)

    @app.route('/api/learning/history/<int:question_id>')
    def learning_history(question_id):
        user, response, status = require_login()
        if response:
            return response, status
        assignment_id = request.args.get('assignment_id', type=int)
        practice_only = request.args.get('scope') == 'practice'
        student_id = request.args.get('student_id', type=int) or user['id']
        with get_db() as conn:
            if student_id != user['id']:
                if user['role'] == 'student' or not assignment_id or not assignment_access(conn, user, assignment_id, question_id):
                    return fail('无权查看该学生的作答', 403)
                if not conn.execute('SELECT 1 FROM assignment_students WHERE assignment_id=%s AND student_id=%s', (assignment_id, student_id)).fetchone():
                    return fail('该学生不在此作业中', 403)
            elif assignment_id and not assignment_access(conn, user, assignment_id, question_id):
                return fail('无权访问此作业', 403)
            q = conn.execute('SELECT * FROM questions WHERE id=%s', (question_id,)).fetchone()
            if not q:
                return fail('题目不存在', 404)
            rows = conn.execute("""
                SELECT id,answer_text,is_correct,drawing_score,drawing_status,drawing_error,created_at,
                       drawing_data IS NOT NULL AS has_original, drawing_result_data IS NOT NULL AS has_result,
                       feedback_text,reference_answer,assignment_id,teacher_review_status,teacher_feedback,
                       teacher_score,teacher_annotation,reviewed_at
                FROM answers WHERE user_id=%s AND question_id=%s
                AND (%s::bigint IS NULL OR assignment_id=%s)
                AND (NOT %s OR assignment_id IS NULL) ORDER BY id
            """, (student_id, question_id, assignment_id, assignment_id, practice_only)).fetchall()
            review_events = conn.execute('SELECT e.*,u.username AS reviewer_name FROM answer_review_events e JOIN users u ON u.id=e.reviewer_id WHERE e.answer_id=ANY(%s) ORDER BY e.id DESC',
                                         ([r['id'] for r in rows],)).fetchall()
        attempts, previous = [], None
        for i, row in enumerate(rows):
            value = row['teacher_score'] if row['teacher_score'] is not None else score_of(dict(row, question_type=q['question_type']))
            attempts.append(dict(
                id=row['id'], version=i+1, answer=row['answer_text'], score=value,
                passed=row['teacher_review_status'] == 'accepted' if row['assignment_id'] else row['is_correct'],
                auto_score=score_of(dict(row, question_type=q['question_type'])),
                delta=value-previous if value is not None and previous is not None else None,
                created_at=iso(row['created_at']), assignment_id=row['assignment_id'],
                feedback=row['teacher_feedback'] or row['feedback_text'] or row['drawing_error'] or q['explanation'] or '暂无详细解析，可向老师提问。',
                reference_answer=row['reference_answer'] or (q['correct_answer'] if q['question_type'] != 'drawing' else None),
                review_status=(row['teacher_review_status'] or 'pending') if row['assignment_id'] else None,
                teacher_annotation=row['teacher_annotation'], teacher_feedback=row['teacher_feedback'],
                reviewed_at=iso(row['reviewed_at']),
                review_events=[dict(e,created_at=iso(e['created_at'])) for e in review_events if e['answer_id']==row['id']],
                annotated_path=f"/api/answer-drawings/{row['id']}?annotated=1&v={iso(row['reviewed_at'])}" if row['teacher_annotation'] and row['teacher_annotation'].get('strokes') else None,
                original_path=f"/api/answer-drawings/{row['id']}" if row['has_original'] else None,
                result_path=f"/api/answer-drawings/{row['id']}?result=1" if row['has_result'] else None,
            ))
            if value is not None:
                previous = value
        return jsonify(success=True, attempts=list(reversed(attempts)), question_type=q['question_type'])

    @app.route('/api/teacher/review-queue')
    def teacher_review_queue():
        teacher, response, status = require_teacher()
        if response:
            return response, status
        assignment_id = request.args.get('assignment_id', type=int)
        question_id = request.args.get('question_id', type=int)
        student_id = request.args.get('student_id', type=int)
        review_filter = (request.args.get('status') or 'all').strip().lower()
        if not assignment_id:
            return fail('请选择一份作业')
        with get_db() as conn:
            assignment = assignment_access(conn, teacher, assignment_id)
            if not assignment:
                return fail('无权访问此作业', 403)
            if student_id is not None:
                student = conn.execute("SELECT id,username FROM users WHERE id=%s AND role='student'", (student_id,)).fetchone()
                enrolled = conn.execute("SELECT 1 FROM assignment_students WHERE assignment_id=%s AND student_id=%s", (assignment_id, student_id)).fetchone()
                if not student or not enrolled:
                    return fail('该学生不在此作业中', 403)
            questions = conn.execute("""
                SELECT q.* FROM assignment_questions aq JOIN questions q ON q.id=aq.question_id
                WHERE aq.assignment_id=%s AND (%s::bigint IS NULL OR q.id=%s)
                ORDER BY aq.position
            """, (assignment_id, question_id, question_id)).fetchall()
            result = []
            for question in questions:
                students = conn.execute("""
                    SELECT u.id AS student_id,u.username,a.id AS answer_id,a.answer_text,a.is_correct,
                           a.drawing_score,a.drawing_status,a.drawing_error,a.drawing_elapsed_ms,a.created_at,
                           a.drawing_data IS NOT NULL AS has_original,a.drawing_result_data IS NOT NULL AS has_result,
                           a.teacher_review_status,a.teacher_feedback,a.teacher_score,a.teacher_annotation,a.reviewed_at,
                           (SELECT COUNT(*) FROM answers av WHERE av.assignment_id=%s AND av.user_id=u.id AND av.question_id=%s) AS version_count
                    FROM assignment_students ass JOIN users u ON u.id=ass.student_id
                    LEFT JOIN LATERAL (
                        SELECT * FROM answers av WHERE av.assignment_id=%s AND av.user_id=u.id AND av.question_id=%s
                        ORDER BY av.id DESC LIMIT 1
                    ) a ON TRUE
                    WHERE ass.assignment_id=%s AND (%s::bigint IS NULL OR u.id=%s)
                    ORDER BY CASE WHEN a.id IS NULL THEN 1 ELSE 0 END, a.created_at, u.username
                """, (assignment_id, question['id'], assignment_id, question['id'], assignment_id, student_id, student_id)).fetchall()
                for row in students:
                    current_status = ('unsubmitted' if row['answer_id'] is None else
                                      row['teacher_review_status'] or ('failed' if row['drawing_status'] not in (None, 'completed') else 'pending'))
                    if review_filter not in ('all', current_status):
                        continue
                    result.append({
                        'assignment_id': assignment_id, 'assignment_title': assignment['title'],
                        'question': public_question(question), 'student_id': row['student_id'],
                        'student_name': row['username'], 'answer_id': row['answer_id'],
                        'answer': row['answer_text'], 'score': row['teacher_score'] if row['teacher_score'] is not None else score_of(dict(row, question_type=question['question_type'])) if row['answer_id'] else None,
                        'algorithm_score': row['drawing_score'], 'drawing_status': row['drawing_status'],
                        'review_status': current_status, 'feedback': row['teacher_feedback'] or row['drawing_error'],
                        'annotation': row['teacher_annotation'], 'reviewed_at': iso(row['reviewed_at']),
                        'review_event_id': conn.execute('SELECT COALESCE(MAX(id),0) AS id FROM answer_review_events WHERE answer_id=%s', (row['answer_id'],)).fetchone()['id'] if row['answer_id'] else 0,
                        'reference_answer': question['correct_answer'], 'explanation': question['explanation'],
                        'template_path': f"/api/teacher/assignments/{assignment_id}/reference/{question['id']}" if question['question_type'] == 'drawing' else None,
                        'submitted_at': iso(row['created_at']), 'version_count': row['version_count'],
                        'original_path': f"/api/answer-drawings/{row['answer_id']}" if row['has_original'] else None,
                        'result_path': f"/api/answer-drawings/{row['answer_id']}?result=1" if row['has_result'] else None,
                    })
        return jsonify(success=True, assignment=dict(assignment, due_at=iso(assignment['due_at']), created_at=iso(assignment['created_at'])), reviews=result)

    @app.route('/api/teacher/praise', methods=['POST'])
    def teacher_praise():
        teacher, response, status = require_teacher()
        if response: return response, status
        data = request.get_json(silent=True) or {}
        student_id = data.get('student_id')
        title = str(data.get('title') or '').strip()
        body = str(data.get('body') or '').strip()
        if type(student_id) is not int or student_id <= 0 or not title or len(title) > 80 or len(body) > 500:
            return fail('表扬内容无效')
        with get_db() as conn:
            student = conn.execute("SELECT id FROM users WHERE id=%s AND role='student'", (student_id,)).fetchone()
            if not student: return fail('学生不存在', 404)
            conn.execute('INSERT INTO student_praises(student_id,teacher_id,title,body) VALUES(%s,%s,%s,%s)', (student_id, teacher['id'], title, body))
            conn.execute('''
                INSERT INTO student_notifications(student_id,kind,title,body,link)
                VALUES(%s,'praise',%s,%s,'profilePage')
            ''', (student_id, title, body or '老师给你发来了一张表扬卡，去个人中心看看吧。'))
        return jsonify(success=True, message='表扬卡已发送')

    @app.route('/api/teacher/assignments/<int:assignment_id>/grades.csv')
    def export_assignment_grades(assignment_id):
        teacher, response, status = require_teacher()
        if response: return response, status
        with get_db() as conn:
            assignment = assignment_access(conn, teacher, assignment_id)
            if not assignment: return fail('无权访问此作业', 403)
            rows = conn.execute("""
                SELECT u.username,q.text,q.question_type,a.id,a.created_at,a.drawing_score,a.teacher_score,
                       a.teacher_review_status,a.teacher_feedback,a.is_correct,
                       (SELECT COUNT(*) FROM answers av WHERE av.assignment_id=%s AND av.user_id=u.id AND av.question_id=q.id) AS attempts
                FROM assignment_students s JOIN users u ON u.id=s.student_id
                CROSS JOIN assignment_questions aq JOIN questions q ON q.id=aq.question_id
                LEFT JOIN LATERAL (SELECT * FROM answers av WHERE av.assignment_id=%s AND av.user_id=u.id AND av.question_id=q.id ORDER BY av.id DESC LIMIT 1) a ON TRUE
                WHERE s.assignment_id=%s ORDER BY u.username,aq.position
            """, (assignment_id,assignment_id,assignment_id)).fetchall()
        output=io.StringIO(); writer=csv.writer(output); writer.writerow(['学生','题目','题型','最终得分','自动评分','审核状态','订正次数','最近提交时间','老师评语'])
        for row in rows:
            writer.writerow([row['username'],row['text'],row['question_type'],row['teacher_score'] if row['teacher_score'] is not None else (row['drawing_score'] if row['drawing_score'] is not None else (100 if row['is_correct'] else 0) if row['id'] else ''),row['drawing_score'] or '',{'accepted':'已通过','revision':'待订正','pending':'待审核',None:'未提交'}.get(row['teacher_review_status'],row['teacher_review_status'] or ''),max(0,(row['attempts'] or 0)-1),row['created_at'].isoformat() if row['created_at'] else '',row['teacher_feedback'] or ''])
        return Response('\ufeff'+output.getvalue(),mimetype='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename=assignment-{assignment_id}-grades.csv'})

    @app.route('/api/teacher/answers/<int:answer_id>/review-events')
    def review_events(answer_id):
        teacher,response,status=require_teacher()
        if response:return response,status
        with get_db() as conn:
            row=conn.execute('SELECT a.assignment_id FROM answers a WHERE a.id=%s',(answer_id,)).fetchone()
            if not row or not assignment_access(conn,teacher,row['assignment_id']): return fail('无权查看审核记录',403)
            events=conn.execute('SELECT e.*,u.username AS reviewer_name FROM answer_review_events e JOIN users u ON u.id=e.reviewer_id WHERE e.answer_id=%s ORDER BY e.id DESC',(answer_id,)).fetchall()
        return jsonify(success=True,events=[dict(e,created_at=iso(e['created_at'])) for e in events])

    @app.route('/api/teacher/answers/<int:answer_id>/review-events/<int:event_id>/undo',methods=['POST'])
    def undo_review_event(answer_id,event_id):
        teacher,response,status=require_teacher()
        if response:return response,status
        with get_db() as conn:
            row=conn.execute('SELECT a.*,asg.teacher_id FROM answers a JOIN assignments asg ON asg.id=a.assignment_id WHERE a.id=%s',(answer_id,)).fetchone()
            if not row or (teacher['role']!='admin' and row['teacher_id']!=teacher['id']): return fail('无权撤销此审核',403)
            current=conn.execute('SELECT id FROM answer_review_events WHERE answer_id=%s ORDER BY id DESC LIMIT 1',(answer_id,)).fetchone()
            if not current or current['id']!=event_id:return fail('只能撤销最近一次审核',409)
            previous=conn.execute('SELECT * FROM answer_review_events WHERE answer_id=%s AND id<%s ORDER BY id DESC LIMIT 1',(answer_id,event_id)).fetchone()
            if previous:
                conn.execute('UPDATE answers SET teacher_review_status=%s,teacher_feedback=%s,teacher_score=%s,teacher_annotation=%s,reviewed_by=%s,reviewed_at=%s WHERE id=%s',(previous['status'],previous['feedback'],previous['score'],previous['annotation'],previous['reviewer_id'],previous['created_at'],answer_id))
            else:
                conn.execute('UPDATE answers SET teacher_review_status=NULL,teacher_feedback=NULL,teacher_score=NULL,teacher_annotation=NULL,reviewed_by=NULL,reviewed_at=NULL WHERE id=%s',(answer_id,))
            conn.execute('DELETE FROM answer_review_events WHERE id=%s',(event_id,))
        return jsonify(success=True,message='已撤销最近一次审核')

    @app.route('/api/teacher/answers/<int:answer_id>/review', methods=['POST'])
    def review_answer(answer_id):
        teacher, response, status = require_teacher()
        if response:
            return response, status
        data = request.get_json(silent=True) or {}
        review_status = str(data.get('status') or '').strip().lower()
        if review_status not in ('accepted', 'revision'):
            return fail('审核状态只能是 accepted 或 revision')
        feedback = str(data.get('feedback') or '').strip()
        if len(feedback) > 3000:
            return fail('评语不能超过3000字')
        annotation = data.get('annotation') or {'strokes': []}
        if not valid_annotation(annotation):
            return fail('批注格式无效')
        teacher_score = data.get('score')
        if type(teacher_score) is not int or not 0 <= teacher_score <= 100:
            return fail('老师评分应是0到100之间的整数')
        if review_status == 'revision' and not feedback:
            return fail('退回订正时请填写具体评语')
        expected_event = data.get('expected_event_id', 0)
        if type(expected_event) is not int or expected_event < 0:
            return fail('审核版本无效，请刷新后重试')
        with get_db() as conn:
            row = conn.execute("""
                SELECT a.*, q.question_type, asg.teacher_id, asg.id AS assignment_id
                FROM answers a JOIN questions q ON q.id=a.question_id
                JOIN assignments asg ON asg.id=a.assignment_id
                WHERE a.id=%s
            """, (answer_id,)).fetchone()
            if not row:
                return fail('作答记录不存在', 404)
            if teacher['role'] != 'admin' and row['teacher_id'] != teacher['id']:
                return fail('无权审核此作答', 403)
            # Submission uses the same user lock; serialize new versions and review decisions.
            conn.execute('SELECT id FROM users WHERE id=%s FOR UPDATE', (row['user_id'],))
            latest = conn.execute("""
                SELECT id FROM answers WHERE assignment_id=%s AND user_id=%s AND question_id=%s ORDER BY id DESC LIMIT 1
            """, (row['assignment_id'], row['user_id'], row['question_id'])).fetchone()
            if not latest or latest['id'] != answer_id:
                return fail('该版本已经不是最新提交，请刷新后审核最新版本', 409)
            event = conn.execute('SELECT COALESCE(MAX(id),0) AS id FROM answer_review_events WHERE answer_id=%s', (answer_id,)).fetchone()
            if event['id'] != expected_event:
                return fail('这份作业已被审核或修改，请刷新后再确认', 409)
            if (row['drawing_score'] if row['question_type'] == 'drawing' else (100 if row['is_correct'] else 0)) != teacher_score and not feedback:
                return fail('调整自动评分时请填写修改原因')
            if annotation['strokes'] and not row['drawing_data']:
                return fail('没有作业原图，无法保存图上批注')
            conn.execute("""
                UPDATE answers SET teacher_review_status=%s, teacher_feedback=%s, teacher_score=%s,
                    teacher_annotation=%s, reviewed_by=%s, reviewed_at=NOW()
                WHERE id=%s
            """, (review_status, feedback or None, teacher_score, Jsonb(annotation), teacher['id'], answer_id))
            event = conn.execute('INSERT INTO answer_review_events(answer_id,reviewer_id,status,score,feedback,annotation) VALUES(%s,%s,%s,%s,%s,%s) RETURNING id',
                                (answer_id,teacher['id'],review_status,teacher_score,feedback,Jsonb(annotation))).fetchone()
            conn.execute("""
                INSERT INTO student_notifications(student_id,kind,title,body,link)
                VALUES(%s,'review',%s,%s,%s)
            """, (row['user_id'], '作业批改结果已更新',
                  ('老师已确认通过。' if review_status == 'accepted' else f'老师要求订正：{feedback}'),
                  f"studyPage:{row['question_id']}"))
            assignment_completed = bool(conn.execute('''
                SELECT COUNT(*) = COUNT(*) FILTER (WHERE ans.id IS NOT NULL AND
                    (ans.is_correct OR ans.teacher_review_status='accepted')) AS done
                FROM assignment_questions aq
                LEFT JOIN LATERAL (SELECT * FROM answers av WHERE av.assignment_id=%s AND av.user_id=%s AND av.question_id=aq.question_id ORDER BY av.id DESC LIMIT 1) ans ON TRUE
                WHERE aq.assignment_id=%s
            ''', (row['assignment_id'], row['user_id'], row['assignment_id'])).fetchone()['done'])
            if assignment_completed:
                conn.execute('''
                    INSERT INTO student_notifications(student_id,kind,title,body,link)
                    SELECT %s,'assignment_complete','作业完成徽章已点亮','你已完成并通过这份作业，继续保持！',%s
                    WHERE NOT EXISTS (SELECT 1 FROM student_notifications WHERE student_id=%s AND kind='assignment_complete' AND link=%s)
                ''', (row['user_id'], f"assignmentsPage:{row['assignment_id']}", row['user_id'], f"assignmentsPage:{row['assignment_id']}"))
        return jsonify(success=True, answer_id=answer_id, review_status=review_status, score=teacher_score, event_id=event['id'], assignment_completed=assignment_completed)

    def weaknesses(conn, user):
        latest = conn.execute("""
            SELECT DISTINCT ON (a.question_id) q.id,q.chapter_id,q.knowledge_point,a.is_correct
            FROM answers a JOIN questions q ON q.id=a.question_id WHERE a.user_id=%s
            AND (q.question_type <> 'drawing' OR a.drawing_score IN (65,75,85,95))
            ORDER BY a.question_id,a.id DESC
        """, (user['id'],)).fetchall()
        groups = {}
        for row in latest:
            key = (row['chapter_id'], knowledge(row))
            group = groups.setdefault(key, dict(chapter_id=key[0], knowledge_point=key[1], total=0, correct=0, wrong_ids=[]))
            group['total'] += 1
            group['correct'] += int(row['is_correct'])
            if not row['is_correct']:
                group['wrong_ids'].append(row['id'])
        return sorted([dict(g, accuracy=round(g['correct']/g['total']*100)) for g in groups.values() if g['wrong_ids']],
                      key=lambda g: (g['accuracy'], -len(g['wrong_ids'])))

    @app.route('/api/learning/weaknesses')
    def learning_weaknesses():
        user, response, status = require_login()
        if response:
            return response, status
        with get_db() as conn:
            groups = weaknesses(conn, user)
        return jsonify(success=True, weaknesses=groups)

    @app.route('/api/learning/practice')
    def learning_practice():
        user, response, status = require_login()
        if response:
            return response, status
        chapter = request.args.get('chapter_id', type=int)
        point = request.args.get('knowledge_point', '')
        with get_db() as conn:
            group = next((g for g in weaknesses(conn, user) if g['chapter_id'] == chapter and g['knowledge_point'] == point), None)
            if not group:
                return fail('该知识点已没有待订正题目，请刷新学习诊断')
            rows = conn.execute('SELECT * FROM questions WHERE chapter_id=%s AND NOT retired ORDER BY display_order,id', (chapter,)).fetchall()
            rows = [q for q in rows if knowledge(q) == point and question_access(conn, user, q['id'])]
            rows.sort(key=lambda q: q['id'] not in group['wrong_ids'])
        return jsonify(success=True, questions=[public_question(q) for q in rows], knowledge_point=point)

    @app.route('/api/learning/teachers')
    def learning_teachers():
        _, response, status = require_login()
        if response:
            return response, status
        with get_db() as conn:
            rows = conn.execute("SELECT id,username FROM users WHERE role IN ('teacher','admin') ORDER BY role DESC,username").fetchall()
        return jsonify(success=True, teachers=rows)

    def thread_access(conn, user, thread_id):
        row = conn.execute('SELECT * FROM question_threads WHERE id=%s', (thread_id,)).fetchone()
        return row if row and (user['role'] == 'admin' or row['student_id'] == user['id'] or row['teacher_id'] == user['id']) else None

    @app.route('/api/learning/threads', methods=['GET', 'POST'])
    def learning_threads():
        user, response, status = require_login()
        if response:
            return response, status
        with get_db() as conn:
            if request.method == 'POST':
                if user['role'] != 'student':
                    return fail('请使用学生账号发起提问', 403)
                data = request.get_json(silent=True) or {}
                try:
                    qid, tid = int(data.get('question_id')), int(data.get('teacher_id'))
                    aid = int(data['assignment_id']) if data.get('assignment_id') else None
                except (TypeError, ValueError):
                    return fail('请选择题目和老师')
                body = str(data.get('body') or '').strip()
                if not body or len(body) > 2000:
                    return fail('提问内容需要1～2000字')
                if not question_access(conn, user, qid):
                    return fail('该题尚未开放', 403)
                if aid:
                    assignment = assignment_access(conn, user, aid, qid)
                    if not assignment or assignment['teacher_id'] != tid:
                        return fail('作业提问应提交给布置该作业的老师', 403)
                if not conn.execute("SELECT 1 FROM users WHERE id=%s AND role IN ('teacher','admin')", (tid,)).fetchone():
                    return fail('老师不存在')
                row = conn.execute('INSERT INTO question_threads(question_id,student_id,teacher_id,assignment_id) VALUES(%s,%s,%s,%s) RETURNING id', (qid,user['id'],tid,aid)).fetchone()
                conn.execute('INSERT INTO question_messages(thread_id,author_id,body) VALUES(%s,%s,%s)', (row['id'],user['id'],body))
                return jsonify(success=True, id=row['id'])
            qid = request.args.get('question_id', type=int)
            rows = conn.execute("""
                SELECT t.*,q.text AS question_text,s.username AS student_name,u.username AS teacher_name,
                       m.body AS last_message,m.author_id AS last_author,m.created_at AS updated_at
                FROM question_threads t JOIN questions q ON q.id=t.question_id JOIN users s ON s.id=t.student_id
                JOIN users u ON u.id=t.teacher_id JOIN LATERAL (
                    SELECT * FROM question_messages WHERE thread_id=t.id ORDER BY id DESC LIMIT 1
                ) m ON TRUE WHERE (%s='admin' OR t.student_id=%s OR t.teacher_id=%s)
                AND (%s::bigint IS NULL OR t.question_id=%s) ORDER BY m.id DESC
            """, (user['role'],user['id'],user['id'],qid,qid)).fetchall()
        return jsonify(success=True, threads=[dict(r, created_at=iso(r['created_at']), updated_at=iso(r['updated_at']),
                       status='waiting' if r['last_author'] == r['student_id'] else 'replied') for r in rows])

    @app.route('/api/learning/threads/<int:thread_id>', methods=['GET', 'POST'])
    def learning_thread(thread_id):
        user, response, status = require_login()
        if response:
            return response, status
        with get_db() as conn:
            thread = thread_access(conn, user, thread_id)
            if not thread:
                return fail('无权访问此提问', 403)
            if request.method == 'POST':
                body = str((request.get_json(silent=True) or {}).get('body') or '').strip()
                if not body or len(body) > 2000:
                    return fail('回复内容需要1～2000字')
                conn.execute('INSERT INTO question_messages(thread_id,author_id,body) VALUES(%s,%s,%s)', (thread_id,user['id'],body))
            rows = conn.execute('SELECT m.*,u.username,u.role FROM question_messages m JOIN users u ON u.id=m.author_id WHERE thread_id=%s ORDER BY m.id', (thread_id,)).fetchall()
            q = conn.execute('SELECT * FROM questions WHERE id=%s', (thread['question_id'],)).fetchone()
        return jsonify(success=True, question=public_question(q), thread_id=thread_id,
                       messages=[dict(r, created_at=iso(r['created_at'])) for r in rows])
