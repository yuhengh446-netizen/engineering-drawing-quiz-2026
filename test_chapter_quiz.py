"""Chapter quiz integration checks; every write is confined to a disposable schema."""
import importlib
import os
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import make_conninfo

from migrate_to_postgres import SCHEMA_SQL


class ChapterQuizTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_dotenv(Path(__file__).with_name('.env'))
        cls.previous_env = os.environ.get('DATABASE_URL')
        existing = sys.modules.get('app')
        cls.original_url = existing.DATABASE_URL if existing else os.environ['DATABASE_URL']
        cls.schema = 'chapter_quiz_test_' + uuid.uuid4().hex
        cls.system = existing
        cls.previous_testing = existing.app.config.get('TESTING', False) if existing else False
        cls.previous_ready = existing._schema_ready if existing else True
        with psycopg.connect(cls.original_url) as conn:
            conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        cls.addClassCleanup(cls.cleanup_schema)
        cls.test_url = make_conninfo(cls.original_url, options=f'-csearch_path={cls.schema}')
        with psycopg.connect(cls.test_url) as conn:
            conn.execute(SCHEMA_SQL)
        # app.ensure_schema runs at import time, so set the isolated connection first.
        os.environ['DATABASE_URL'] = cls.test_url
        cls.system = importlib.import_module('app')
        cls.system.DATABASE_URL = cls.test_url
        cls.system._schema_ready = False
        cls.system.ensure_schema()
        cls.system.app.config['TESTING'] = True

    @classmethod
    def cleanup_schema(cls):
        if cls.system:
            cls.system.DATABASE_URL = cls.original_url
            cls.system.app.config['TESTING'] = cls.previous_testing
            cls.system._schema_ready = cls.previous_ready
        if cls.previous_env is None:
            os.environ.pop('DATABASE_URL', None)
        else:
            os.environ['DATABASE_URL'] = cls.previous_env
        with psycopg.connect(cls.original_url) as conn:
            assert cls.schema.startswith('chapter_quiz_test_')
            conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))

    def setUp(self):
        with self.system.get_db() as conn:
            conn.execute('TRUNCATE chapters,users,question_images,questions,answers,user_chapter_progress CASCADE')
            conn.execute("INSERT INTO chapters VALUES (1,'基础',1),(2,'投影',2),(3,'绘图',3)")
            self.ids = {}
            for name, role in [('student', 'student'), ('other', 'student'), ('teacher', 'teacher'), ('admin', 'admin')]:
                self.ids[name] = conn.execute(
                    'INSERT INTO users(username,password,role,score) VALUES(%s,%s,%s,37) RETURNING id',
                    (name, 'test123', role)).fetchone()['id']
            self.answers = {}
            self.types = {}
            for kind, answer in [('single', 'A'), ('multiple', 'AC'), ('judge', 'T'), ('fill', '平行|parallel')]:
                qid = conn.execute("""INSERT INTO questions
                    (chapter_id,text,options,correct_answer,question_type,knowledge_point,explanation)
                    VALUES (1,%s,'["平行","相交","同向","曲线"]'::jsonb,%s,%s,'投影规律','原始解析') RETURNING id""",
                    (f'{kind} 原始题干', answer, kind)).fetchone()['id']
                self.answers[str(qid)] = answer.split('|')[0]
                self.types[kind] = qid
            conn.execute("INSERT INTO questions(chapter_id,text,correct_answer) VALUES(2,'锁定章节题目','B')")
            conn.execute("INSERT INTO questions(chapter_id,text,question_type) VALUES(1,'混合章节绘图题','drawing'),(3,'仅绘图题','drawing')")
        self.clients = {}
        for name, uid in self.ids.items():
            self.system.ensure_user_progress(uid)
            client = self.system.app.test_client()
            with client.session_transaction() as session:
                session['user_id'] = uid
            self.clients[name] = client
        self.student = self.clients['student']

    def create(self, client=None, **overrides):
        body = dict(chapter_id=1, count=10, duration_minutes=15)
        body.update(overrides)
        response = (client or self.student).post('/api/quizzes', json=body)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['attempt']

    def test_permissions_and_private_attempts(self):
        anonymous = self.system.app.test_client()
        for method, path in [('get', '/api/quizzes'), ('get', '/api/quizzes/current'),
                             ('get', '/api/quizzes/1'), ('post', '/api/quizzes'),
                             ('post', '/api/quizzes/1/submit'), ('put', '/api/quizzes/1/answers')]:
            self.assertEqual(getattr(anonymous, method)(path).status_code, 401)
        self.assertEqual(self.student.post('/api/quizzes', json={'chapter_id': 2}).status_code, 403)
        attempt = self.create()
        for name in ['other', 'teacher', 'admin']:
            client = self.clients[name]
            for method, suffix in [('get', ''), ('put', '/answers'), ('post', '/submit')]:
                self.assertEqual(getattr(client, method)(f'/api/quizzes/{attempt["id"]}{suffix}', json={'answers': self.answers}).status_code, 404)
            self.assertEqual(client.get('/api/quizzes').json['attempts'], [])
            self.assertIsNone(client.get('/api/quizzes/current').json['attempt'])
        self.assertEqual(self.create(self.clients['teacher'], chapter_id=2)['chapter_id'], 2)
        self.assertEqual(self.clients['admin'].post('/api/quizzes', json={'chapter_id': 3}).status_code, 400)
        self.assertEqual(self.clients['admin'].post('/api/quizzes', json={'chapter_id': 999}).status_code, 404)

    def test_question_secrecy_selection_and_single_active_attempt(self):
        attempt = self.create(count=50)
        self.assertEqual(attempt['total'], 4)
        self.assertEqual({q['question_type'] for q in attempt['questions']}, {'single', 'multiple', 'judge', 'fill'})
        for question in attempt['questions']:
            for key in ['correct_answer', 'explanation', 'knowledge_point']:
                self.assertNotIn(key, question)
        self.assertNotIn('results', attempt)
        repeated = self.create(count=1, duration_minutes=120)
        self.assertEqual(repeated['id'], attempt['id'])
        self.assertEqual(repeated['expires_at'], attempt['expires_at'])
        self.assertEqual(repeated['duration_minutes'], 15)
        detail = self.student.get(f'/api/quizzes/{attempt["id"]}').json['attempt']
        self.assertNotIn('results', detail)
        history = self.student.get('/api/quizzes').json['attempts']
        self.assertEqual(len(history), 1)
        self.assertNotIn('questions', history[0])
        self.assertNotIn('answers', history[0])

    def test_save_restore_merge_and_clear_without_extending_time(self):
        attempt = self.create()
        aid = attempt['id']
        q1, q2 = list(self.answers)[:2]
        first = self.student.put(f'/api/quizzes/{aid}/answers', json={'answers': {q1: 'A'}}).json['attempt']
        self.assertEqual(first['answers'], {q1: 'A'})
        self.student.put(f'/api/quizzes/{aid}/answers', json={'answers': {q2: 'AC'}})
        restored_client = self.system.app.test_client()
        with restored_client.session_transaction() as session:
            session['user_id'] = self.ids['student']
        restored = restored_client.get('/api/quizzes/current').json['attempt']
        self.assertEqual(restored['id'], aid)
        self.assertEqual(restored['answers'], {q1: 'A', q2: 'AC'})
        self.assertEqual(restored['expires_at'], attempt['expires_at'])
        cleared = restored_client.put(f'/api/quizzes/{aid}/answers', json={'answers': {q1: ''}}).json['attempt']
        self.assertEqual(cleared['answers'], {q1: '', q2: 'AC'})

    def test_submission_snapshot_idempotence_and_practice_isolation(self):
        attempt = self.create()
        aid = attempt['id']
        with self.system.get_db() as conn:
            progress_before = conn.execute('SELECT * FROM user_chapter_progress WHERE user_id=%s ORDER BY chapter_id', (self.ids['student'],)).fetchall()
            conn.execute("UPDATE questions SET text='编辑后题干', correct_answer='B', explanation='编辑后解析', options='[\"已修改\"]'::jsonb WHERE chapter_id=1 AND question_type<>'drawing'")
        result = self.student.post(f'/api/quizzes/{aid}/submit', json={'answers': self.answers}).json['attempt']
        self.assertEqual((result['status'], result['score'], result['correct_count']), ('submitted', 100, 4))
        self.assertTrue(all('原始题干' in q['text'] for q in result['questions']))
        self.assertTrue(all(r['explanation'] == '原始解析' for r in result['results']))
        self.assertEqual(result['answers'], self.answers)
        for method, suffix in [('post', '/submit'), ('put', '/answers')]:
            repeated = getattr(self.student, method)(f'/api/quizzes/{aid}{suffix}', json={'answers': {q: 'B' for q in self.answers}}).json['attempt']
            for field in ['score', 'answers', 'results', 'submitted_at']:
                self.assertEqual(repeated[field], result[field])
        with self.system.get_db() as conn:
            conn.execute("DELETE FROM questions WHERE chapter_id=1 AND question_type<>'drawing'")
            self.assertEqual(conn.execute('SELECT COUNT(*) AS total FROM answers').fetchone()['total'], 0)
            self.assertEqual(conn.execute('SELECT score FROM users WHERE id=%s', (self.ids['student'],)).fetchone()['score'], 37)
            self.assertEqual(conn.execute('SELECT * FROM user_chapter_progress WHERE user_id=%s ORDER BY chapter_id', (self.ids['student'],)).fetchall(), progress_before)
        historical = self.student.get(f'/api/quizzes/{aid}').json['attempt']
        self.assertEqual(historical['questions'], result['questions'])
        self.assertEqual(historical['results'], result['results'])
        self.assertIsNone(self.student.get('/api/quizzes/current').json['attempt'])
        self.assertEqual(self.student.get('/api/quizzes').json['attempts'][0]['score'], 100)

    def test_expiry_uses_saved_answers_and_rejects_late_changes(self):
        attempt = self.create(duration_minutes=1)
        aid = attempt['id']
        first = str(self.types['single'])
        self.student.put(f'/api/quizzes/{aid}/answers', json={'answers': {first: 'A'}})
        expiry = datetime.now(timezone.utc) - timedelta(seconds=5)
        with self.system.get_db() as conn:
            conn.execute('UPDATE chapter_quiz_attempts SET expires_at=%s WHERE id=%s', (expiry, aid))
        late = self.student.post(f'/api/quizzes/{aid}/submit', json={'answers': self.answers}).json['attempt']
        self.assertEqual((late['status'], late['score'], late['correct_count']), ('submitted', 25, 1))
        self.assertEqual(late['answers'], {first: 'A'})
        self.assertEqual(datetime.fromisoformat(late['submitted_at']), expiry)
        self.assertEqual(len(late['results']), 4)
        new_attempt = self.create(duration_minutes=1)
        self.assertNotEqual(new_attempt['id'], aid)
        self.assertEqual(new_attempt['status'], 'in_progress')

    def test_read_endpoints_finalize_expired_attempt(self):
        for endpoint in ['current', 'detail', 'history']:
            with self.subTest(endpoint=endpoint):
                attempt = self.create()
                with self.system.get_db() as conn:
                    conn.execute("UPDATE chapter_quiz_attempts SET expires_at=NOW()-INTERVAL '1 second' WHERE id=%s", (attempt['id'],))
                path = '/api/quizzes' if endpoint == 'history' else f'/api/quizzes/{attempt["id"]}' if endpoint == 'detail' else '/api/quizzes/current'
                response = self.student.get(path)
                self.assertEqual(response.status_code, 200)
                result = response.json['attempts'][0] if endpoint == 'history' else response.json['attempt']
                self.assertEqual((result['status'], result['score']), ('submitted', 0))

    def test_invalid_configuration_and_answers(self):
        for body in [None, [], {}, {'chapter_id': True}, {'chapter_id': 1, 'count': 0},
                     {'chapter_id': 1, 'count': 51}, {'chapter_id': 1, 'count': '5'},
                     {'chapter_id': 1, 'duration_minutes': 0}, {'chapter_id': 1, 'duration_minutes': 121}]:
            self.assertEqual(self.student.post('/api/quizzes', json=body).status_code, 400)
        aid = self.create()['id']
        qid = next(iter(self.answers))
        for body in [None, [], {'answers': []}, {'answers': {'9999999': 'A'}},
                     {'answers': {qid: None}}, {'answers': {qid: ['A']}}, {'answers': {qid: 'A' * 2001}}]:
            response = self.student.put(f'/api/quizzes/{aid}/answers', json=body)
            self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.student.get(f'/api/quizzes/{aid}').json['attempt']['answers'], {})


if __name__ == '__main__':
    unittest.main(verbosity=2)
