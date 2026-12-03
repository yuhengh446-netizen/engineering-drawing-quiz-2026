"""Integration checks in a disposable PostgreSQL schema, never in the live tables."""
import base64
import io
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from PIL import Image

import app as system
from learning import ensure_learning_schema
from migrate_to_postgres import SCHEMA_SQL


class LearningFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_url = system.DATABASE_URL
        cls.schema = 'learning_test_' + uuid.uuid4().hex
        with psycopg.connect(cls.original_url) as conn:
            conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        system.DATABASE_URL = make_conninfo(cls.original_url, options=f'-csearch_path={cls.schema}')
        system.app.config['TESTING'] = True
        with system.get_db() as conn:
            conn.execute(SCHEMA_SQL)
            conn.execute('ALTER TABLE questions ADD COLUMN algorithm_topic_id TEXT, ADD COLUMN algorithm_sub_id INTEGER')
            conn.execute('ALTER TABLE answers ADD COLUMN drawing_question_code TEXT')
            ensure_learning_schema(conn)

    @classmethod
    def tearDownClass(cls):
        system.DATABASE_URL = cls.original_url
        with psycopg.connect(cls.original_url) as conn:
            assert cls.schema.startswith('learning_test_')
            conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))

    def setUp(self):
        with system.get_db() as conn:
            conn.execute('TRUNCATE chapters,users,question_images,questions,answers,user_chapter_progress,assignments,question_threads CASCADE')
            conn.execute("INSERT INTO chapters VALUES(1,'基础',1),(2,'投影',2)")
            self.ids = {}
            for role, name in [('teacher','teacher'),('teacher','other_teacher'),('student','student'),('student','other_student')]:
                self.ids[name] = conn.execute('INSERT INTO users(username,password,role) VALUES(%s,%s,%s) RETURNING id',(name,'test123',role)).fetchone()['id']
            self.qids = []
            for title in ['第一题','第二题']:
                self.qids.append(conn.execute("INSERT INTO questions(chapter_id,text,options,correct_answer,knowledge_point,explanation) VALUES(2,%s,'[\"平行\",\"相交\",\"随机\",\"曲线\"]'::jsonb,'A','投影关系','投影线相互平行。') RETURNING id",(title,)).fetchone()['id'])
            self.drawing = conn.execute("INSERT INTO questions(chapter_id,text,question_type,source_key,algorithm_topic_id,algorithm_sub_id) VALUES(2,'绘图测试','drawing','template/template/3-6/3-6-1.jpg','3-6',1) RETURNING id").fetchone()['id']
        self.clients = {}
        for name, uid in self.ids.items():
            system.ensure_user_progress(uid)
            client = system.app.test_client()
            with client.session_transaction() as session:
                session['user_id'] = uid
            self.clients[name] = client
        self.teacher = self.clients['teacher']
        self.student = self.clients['student']

    def create_assignment(self, questions=None):
        response = self.teacher.post('/api/learning/assignments', json={
            'title':'投影练习','instructions':'先作答，再订正',
            'due_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
            'question_ids':questions or self.qids,'student_ids':[self.ids['student']],
        })
        self.assertEqual(response.status_code,200,response.json)
        return response.json['id']

    def submit(self, aid, qid, answer):
        response = self.student.post('/api/submit',json={'assignment_id':aid,'question_id':qid,'answer':answer})
        self.assertEqual(response.status_code,200,response.json)
        return response.json

    def test_assignment_revision_diagnosis_and_points(self):
        self.assertEqual(self.student.get('/api/questions/2').status_code,403)
        aid = self.create_assignment()
        self.assertEqual(self.student.get('/api/learning/assignments').json['assignments'][0]['status'],'pending')
        self.submit(aid,self.qids[0],'B')
        detail = self.student.get(f'/api/learning/assignments/{aid}').json['assignment']
        self.assertEqual((detail['submitted'],detail['passed'],detail['status']),(1,0,'in_progress'))
        weak = self.student.get('/api/learning/weaknesses').json['weaknesses'][0]
        self.assertEqual((weak['accuracy'],weak['wrong_ids']),(0,[self.qids[0]]))
        practice = self.student.get('/api/learning/practice',query_string={'chapter_id':2,'knowledge_point':'投影关系'}).json
        self.assertEqual([q['id'] for q in practice['questions']],self.qids)
        self.assertNotIn('correct_answer',practice['questions'][0])
        self.submit(aid,self.qids[1],'B')
        self.assertEqual(self.student.get(f'/api/learning/assignments/{aid}').json['assignment']['status'],'revision')
        self.assertEqual(self.submit(aid,self.qids[0],'A')['points_earned'],10)
        self.assertEqual(self.submit(aid,self.qids[0],'A')['points_earned'],0)
        self.submit(aid,self.qids[1],'A')
        detail = self.student.get(f'/api/learning/assignments/{aid}').json['assignment']
        self.assertEqual((detail['status'],detail['score']),('completed',100))
        history = self.student.get(f'/api/learning/history/{self.qids[0]}?assignment_id={aid}').json['attempts']
        self.assertEqual([a['score'] for a in history],[100,100,0])
        self.assertEqual([a['delta'] for a in history],[0,100,None])
        self.assertEqual(self.student.get('/api/learning/weaknesses').json['weaknesses'],[])
        self.assertEqual(self.teacher.get(f'/api/learning/assignments/{aid}').json['assignment']['students'][0]['status'],'completed')

    def test_assignment_isolation_and_late_revision(self):
        aid = self.create_assignment()
        aid2 = self.create_assignment()
        self.submit(aid,self.qids[0],'A')
        self.assertEqual(self.student.get(f'/api/learning/assignments/{aid2}').json['assignment']['submitted'],0)
        self.assertEqual(self.student.get(f'/api/learning/history/{self.qids[0]}?assignment_id={aid2}').json['attempts'],[])
        with system.get_db() as conn:
            conn.execute("UPDATE assignments SET due_at=NOW()-INTERVAL '1 day' WHERE id=%s",(aid,))
        self.submit(aid,self.qids[1],'A')
        detail = self.student.get(f'/api/learning/assignments/{aid}').json['assignment']
        self.assertTrue(detail['late'] and detail['overdue'])
        self.assertEqual(detail['status'],'completed')

    def test_history_question_groups_permissions_and_isolation(self):
        aid = self.create_assignment()
        second_aid = self.create_assignment()
        removed_student_aid = self.create_assignment()
        removed_question_aid = self.create_assignment()
        base_time = datetime.now(timezone.utc) - timedelta(hours=1)
        with system.get_db() as conn:
            admin_id = conn.execute("INSERT INTO users(username,password,role) VALUES('history_admin','test123','admin') RETURNING id").fetchone()['id']
            rows = [
                (self.ids['student'], self.qids[0], aid, False, 1),
                (self.ids['student'], self.qids[0], aid, True, 2),
                (self.ids['student'], self.qids[0], None, False, 3),
                (self.ids['student'], self.qids[0], second_aid, True, 4),
                (self.ids['student'], self.drawing, None, True, 5),
                (self.ids['student'], self.qids[0], removed_student_aid, True, 6),
                (self.ids['student'], self.qids[1], removed_question_aid, True, 7),
                (self.ids['other_student'], self.qids[1], None, False, 8),
            ]
            for uid, qid, assignment, correct, offset in rows:
                conn.execute('''INSERT INTO answers(user_id,question_id,assignment_id,answer_text,is_correct,created_at)
                    VALUES(%s,%s,%s,%s,%s,%s)''', (uid, qid, assignment, 'A' if correct else 'B', correct, base_time + timedelta(minutes=offset)))
            conn.execute('DELETE FROM assignment_students WHERE assignment_id=%s AND student_id=%s', (removed_student_aid, self.ids['student']))
            conn.execute('DELETE FROM assignment_questions WHERE assignment_id=%s AND question_id=%s', (removed_question_aid, self.qids[1]))
        admin = system.app.test_client()
        with admin.session_transaction() as session:
            session['user_id'] = admin_id
        self.assertEqual(system.app.test_client().get('/api/learning/history-questions').status_code, 401)
        for client in [self.teacher, admin]:
            self.assertEqual(client.get('/api/learning/history-questions').status_code, 403)
        response = self.student.get('/api/learning/history-questions')
        self.assertEqual(response.status_code, 200, response.json)
        groups = response.json['questions']
        self.assertEqual([(g['question_id'], g['assignment_id'], g['attempt_count']) for g in groups], [
            (self.drawing, None, 1), (self.qids[0], second_aid, 1),
            (self.qids[0], None, 1), (self.qids[0], aid, 2),
        ])
        self.assertEqual(groups[0]['question_code'], '3-6-1')
        self.assertEqual(groups[0]['question_type'], 'drawing')
        self.assertIsNone(groups[0]['assignment_title'])
        self.assertEqual(groups[1]['assignment_title'], '投影练习')
        self.assertEqual(groups[1]['chapter_id'], 2)
        self.assertEqual(groups[1]['text'], '第一题')
        self.assertEqual(datetime.fromisoformat(groups[-1]['last_submitted_at']), base_time + timedelta(minutes=2))
        self.assertEqual(self.student.get(f'/api/learning/history-questions?student_id={self.ids["other_student"]}').json['questions'], groups)
        other_groups = self.clients['other_student'].get('/api/learning/history-questions').json['questions']
        self.assertEqual([(g['question_id'], g['assignment_id'], g['attempt_count']) for g in other_groups], [(self.qids[1], None, 1)])
        # Chapter practice remains selectable when the chapter is currently locked,
        # and its detail must not merge versions from separate assignments.
        self.assertEqual(system.get_user_progress_map(self.ids['student'])[2]['is_unlocked'], 0)
        practice = self.student.get(f'/api/learning/history/{self.qids[0]}?scope=practice').json['attempts']
        self.assertEqual([(a['assignment_id'], a['score']) for a in practice], [(None, 0)])
        assignment = self.student.get(f'/api/learning/history/{self.qids[0]}?assignment_id={aid}').json['attempts']
        self.assertEqual([a['score'] for a in assignment], [100, 0])

    def test_permissions_and_validation(self):
        aid = self.create_assignment()
        for name in ['other_teacher','other_student']:
            self.assertEqual(self.clients[name].get(f'/api/learning/assignments/{aid}').status_code,403)
            self.assertEqual(self.clients[name].post('/api/submit',json={'assignment_id':aid,'question_id':self.qids[0],'answer':'A'}).status_code,403)
        self.assertEqual(self.student.post('/api/learning/assignments',json={}).status_code,403)
        self.assertEqual(self.teacher.post('/api/learning/assignments',json={}).status_code,400)
        self.assertEqual(self.student.post('/api/submit',json={'assignment_id':aid,'question_id':self.drawing,'answer':'A'}).status_code,403)
        self.assertEqual(self.student.get(f'/api/learning/history/{self.qids[0]}?student_id={self.ids["other_student"]}').status_code,403)
        self.assertEqual(self.clients['other_student'].get(f'/api/learning/questions/{self.qids[0]}').status_code,403)
        self.assertEqual(system.app.test_client().get('/api/learning/assignments').status_code,401)

    def test_private_question_reply_and_followup(self):
        aid = self.create_assignment()
        response = self.student.post('/api/learning/threads',json={'question_id':self.qids[0],'teacher_id':self.ids['teacher'],'assignment_id':aid,'body':'为什么选A？'})
        self.assertEqual(response.status_code,200,response.json)
        tid = response.json['id']
        for name in ['other_teacher','other_student']:
            self.assertEqual(self.clients[name].get(f'/api/learning/threads/{tid}').status_code,403)
            self.assertEqual(self.clients[name].post(f'/api/learning/threads/{tid}',json={'body':'越权'}).status_code,403)
            self.assertEqual(self.clients[name].get('/api/learning/threads').json['threads'],[])
        self.assertEqual(self.teacher.get('/api/learning/threads').json['threads'][0]['status'],'waiting')
        self.teacher.post(f'/api/learning/threads/{tid}',json={'body':'请检查投影线的平行关系。'})
        self.assertEqual(self.student.get('/api/learning/threads').json['threads'][0]['status'],'replied')
        self.student.post(f'/api/learning/threads/{tid}',json={'body':'还有一个疑问。'})
        self.assertEqual(len(self.student.get(f'/api/learning/threads/{tid}').json['messages']),3)
        self.assertEqual(self.teacher.get('/api/learning/threads').json['threads'][0]['status'],'waiting')
        self.assertEqual(self.student.post(f'/api/learning/threads/{tid}',json={'body':' '}).status_code,400)

    def test_drawing_versions_and_failed_grading(self):
        aid = self.create_assignment([self.drawing])
        data = io.BytesIO(); Image.new('RGB',(100,100),'white').save(data,format='PNG')
        payload = {'assignment_id':aid,'question_id':self.drawing,'question_code':'3-6-1','drawing':'data:image/png;base64,'+base64.b64encode(data.getvalue()).decode()}
        for score in [65,85]:
            with patch.object(system,'run_drawing_algorithm',return_value={'status':'completed','score':score,'result_data':data.getvalue(),'elapsed_ms':5}):
                result = self.student.post('/api/submit',json=payload)
                self.assertEqual(result.status_code,200,result.json)
        with patch.object(system,'run_drawing_algorithm',return_value={'status':'failed','error':'测试失败'}):
            self.assertEqual(self.student.post('/api/submit',json=payload).status_code,422)
        history = self.student.get(f'/api/learning/history/{self.drawing}?assignment_id={aid}').json['attempts']
        self.assertEqual([a['score'] for a in history],[85,65])
        self.assertEqual(history[0]['delta'],20)
        self.assertTrue(history[0]['original_path'] and history[0]['result_path'])
        self.assertEqual(self.clients['other_student'].get(history[0]['original_path']).status_code,403)
        self.assertEqual(self.student.get(f'/api/learning/assignments/{aid}').json['assignment']['status'],'pending_review')

    def test_teacher_review_queue_annotation_and_version_conflict(self):
        aid = self.create_assignment([self.drawing])
        data = io.BytesIO(); Image.new('RGB',(100,100),'white').save(data,format='PNG')
        payload = {'assignment_id':aid,'question_id':self.drawing,'question_code':'3-6-1','drawing':'data:image/png;base64,'+base64.b64encode(data.getvalue()).decode()}
        with patch.object(system,'run_drawing_algorithm',return_value={'status':'completed','score':85,'result_data':data.getvalue(),'elapsed_ms':5}):
            first = self.student.post('/api/submit',json=payload).json
        queue = self.teacher.get(f'/api/teacher/review-queue?assignment_id={aid}').json
        review = queue['reviews'][0]
        self.assertEqual((review['review_status'],review['algorithm_score'],review['version_count']),('pending',85,1))
        bad = self.teacher.post(f"/api/teacher/answers/{review['answer_id']}/review",json={'status':'revision','score':65,'feedback':'请检查虚线','annotation':{'strokes':[{'kind':'ellipse','points':[[0.1,0.1],[0.5,0.5]]}]},'expected_event_id':review['review_event_id']})
        self.assertEqual(bad.status_code,200,bad.json)
        student_history = self.student.get(f'/api/learning/history/{self.drawing}?assignment_id={aid}').json['attempts'][0]
        self.assertEqual((student_history['review_status'],student_history['score'],student_history['teacher_feedback']),('revision',65,'请检查虚线'))
        stale = self.teacher.post(f"/api/teacher/answers/{review['answer_id']}/review",json={'status':'accepted','score':85,'feedback':'再次审核','annotation':{'strokes':[]},'expected_event_id':0})
        self.assertEqual(stale.status_code,409)
        with patch.object(system,'run_drawing_algorithm',return_value={'status':'completed','score':95,'result_data':data.getvalue(),'elapsed_ms':5}):
            self.student.post('/api/submit',json=payload)
        queue = self.teacher.get(f'/api/teacher/review-queue?assignment_id={aid}&status=pending').json
        latest = queue['reviews'][0]
        self.assertEqual(latest['version_count'],2)
        accepted = self.teacher.post(f"/api/teacher/answers/{latest['answer_id']}/review",json={'status':'accepted','score':95,'feedback':'已通过','annotation':{'strokes':[]},'expected_event_id':latest['review_event_id']})
        self.assertEqual(accepted.status_code,200,accepted.json)
        self.assertEqual(self.student.get(f'/api/learning/assignments/{aid}').json['assignment']['status'],'completed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
