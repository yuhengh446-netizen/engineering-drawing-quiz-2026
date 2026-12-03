"""Chapter mainline and remediation checks in a disposable PostgreSQL schema."""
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
from migrate_to_postgres import SCHEMA_SQL
from challenge_bank import make_card


class ChallengeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url=system.DATABASE_URL
        cls.ready=system._schema_ready
        cls.testing=system.app.config.get('TESTING',False)
        cls.schema='challenge_test_'+uuid.uuid4().hex
        with psycopg.connect(cls.url) as conn:
            conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        system.DATABASE_URL=make_conninfo(cls.url,options=f'-csearch_path={cls.schema}')
        with system.get_db() as conn:conn.execute(SCHEMA_SQL)
        system._schema_ready=False;system.ensure_schema();system.app.config['TESTING']=True

    @classmethod
    def tearDownClass(cls):
        system.DATABASE_URL=cls.url;system._schema_ready=cls.ready;system.app.config['TESTING']=cls.testing
        with psycopg.connect(cls.url) as conn:
            assert cls.schema.startswith('challenge_test_')
            conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))

    def setUp(self):
        with system.get_db() as conn:
            conn.execute('TRUNCATE chapters,users,question_images,questions,answers,user_chapter_progress CASCADE')
            conn.execute("INSERT INTO chapters VALUES(1,'图幅',1),(2,'投影',2),(3,'绘图',3)")
            self.ids={}
            for name,role in [('student','student'),('other','student'),('teacher','teacher')]:
                self.ids[name]=conn.execute('INSERT INTO users(username,password,role) VALUES(%s,%s,%s) RETURNING id',(name,'test123',role)).fetchone()['id']
            self.qids=[]
            for i in range(2):
                self.qids.append(conn.execute("INSERT INTO questions(chapter_id,text,options,correct_answer,knowledge_point,explanation,display_order,source_key) VALUES(1,%s,'[\"A3\",\"A4\",\"A1\",\"A0\"]'::jsonb,'A','基本图幅','A2沿长边对折后得到A3。',%s,%s) RETURNING id",(f'图幅基础题{i+1}',i,f'legacy:{i+1}')).fetchone()['id'])
            self.later=conn.execute("INSERT INTO questions(chapter_id,text,options,correct_answer) VALUES(2,'下一章题','[\"平行\",\"相交\"]'::jsonb,'A') RETURNING id").fetchone()['id']
            self.drawing=conn.execute("INSERT INTO questions(chapter_id,text,question_type,source_key,algorithm_topic_id,algorithm_sub_id) VALUES(3,'绘图题','drawing','template/template/3-6/3-6-1.jpg','3-6',1) RETURNING id").fetchone()['id']
        self.clients={}
        for name,uid in self.ids.items():
            system.ensure_user_progress(uid)
            c=system.app.test_client()
            with c.session_transaction() as session:session['user_id']=uid
            self.clients[name]=c
        self.student=self.clients['student']

    def main(self,qid,answer='A',client=None,**extra):
        return (client or self.student).post('/api/submit',json=dict(question_id=qid,answer=answer,practice_mode='chapter',**extra))

    def state(self):return self.student.get('/api/questions/1').json['challenge']

    def solve(self,state=None,correct=True,client=None):
        state=state or self.state();p=state['pending']
        with system.get_db() as conn:
            stored=conn.execute('SELECT card FROM chapter_challenge_progress WHERE user_id=%s AND question_id=%s',(self.ids['student'],p['question_id'])).fetchone()['card']
        answer=stored['correct_answer']
        if not correct:answer='A' if answer!='A' else 'B'
        return (client or self.student).post('/api/challenge/remediation',json={'question_id':p['question_id'],'token':p['card']['token'],'answer':answer})

    def test_shared_questions_and_linear_gate(self):
        first=self.student.get('/api/questions/1').json
        second=self.clients['other'].get('/api/questions/1').json
        self.assertEqual(first['questions'],second['questions'])
        self.assertEqual(first['challenge']['current_question_id'],self.qids[0])
        self.assertEqual(self.main(self.qids[1]).status_code,409)
        right=self.main(self.qids[0]);self.assertEqual(right.status_code,200)
        self.assertEqual(right.json['challenge']['current_question_id'],self.qids[1])
        self.assertEqual(second['challenge']['passed_question_ids'],[])

    def test_wrong_loop_until_correct_and_unlock(self):
        wrong=self.main(self.qids[0],'B');self.assertEqual(wrong.status_code,200)
        state=wrong.json['challenge'];card=state['pending']['card']
        self.assertNotIn('correct_answer',card);self.assertTrue(card['tip']);self.assertTrue(card['knowledge_point'])
        self.assertEqual(self.main(self.qids[1]).status_code,409)
        self.assertEqual(self.main(self.qids[0]).status_code,409)
        again=self.solve(state,False);self.assertFalse(again.json['correct'])
        self.assertNotEqual(again.json['challenge']['pending']['card']['token'],card['token'])
        self.assertNotEqual(again.json['challenge']['pending']['card']['text'],card['text'])
        stale=self.student.post('/api/challenge/remediation',json={'question_id':self.qids[0],'token':card['token'],'answer':'A'})
        self.assertEqual(stale.status_code,409)
        solved=self.solve(again.json['challenge']);self.assertTrue(solved.json['correct'])
        self.assertIsNone(solved.json['challenge']['pending'])
        self.assertIn(self.qids[0],solved.json['challenge']['passed_question_ids'])
        with system.get_db() as conn:
            self.assertFalse(conn.execute('SELECT is_correct FROM answers WHERE user_id=%s',(self.ids['student'],)).fetchone()['is_correct'])
            self.assertEqual(conn.execute('SELECT score FROM users WHERE id=%s',(self.ids['student'],)).fetchone()['score'],0)
        self.assertEqual(self.main(self.qids[1]).status_code,200)
        chapters=self.student.get('/api/chapters').json['chapters']
        self.assertTrue(chapters[0]['is_completed']);self.assertTrue(chapters[1]['is_unlocked'])

    def test_refresh_and_account_isolation(self):
        pending=self.main(self.qids[0],'B').json['challenge']
        self.assertEqual(self.state()['pending']['card']['token'],pending['pending']['card']['token'])
        self.assertIsNone(self.clients['other'].get('/api/questions/1').json['challenge']['pending'])
        denied=self.solve(pending,client=self.clients['other']);self.assertEqual(denied.status_code,409)
        self.assertIsNotNone(self.state()['pending'])
        self.assertEqual(system.app.test_client().post('/api/challenge/remediation',json={}).status_code,401)

    def test_assignment_and_non_main_answers_cannot_clear_gate(self):
        self.main(self.qids[0],'B')
        created=self.clients['teacher'].post('/api/learning/assignments',json={'title':'独立作业','instructions':'完成作业','question_ids':self.qids,'student_ids':[self.ids['student']],'due_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()})
        aid=created.json['id']
        assignment=self.student.post('/api/submit',json={'question_id':self.qids[0],'assignment_id':aid,'answer':'A'})
        self.assertEqual(assignment.status_code,200);self.assertIsNotNone(self.state()['pending'])
        direct=self.student.post('/api/submit',json={'question_id':self.qids[1],'answer':'A'})
        self.assertEqual(direct.status_code,200)
        self.assertNotIn(self.qids[1],self.state()['passed_question_ids'])
        self.assertEqual(self.main(self.qids[1]).status_code,409)

    def test_drawing_wrong_enters_knowledge_remediation(self):
        with system.get_db() as conn:conn.execute('UPDATE user_chapter_progress SET is_unlocked=TRUE WHERE user_id=%s AND chapter_id=3',(self.ids['student'],))
        image=io.BytesIO();Image.new('RGB',(64,64),'white').save(image,format='PNG')
        data='data:image/png;base64,'+base64.b64encode(image.getvalue()).decode()
        with patch.object(system,'run_drawing_algorithm',return_value={'status':'completed','score':65,'elapsed_ms':1}):
            response=self.main(self.drawing,drawing=data,filename='sample.png',question_code='3-6-1')
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(response.json['correct'])
        self.assertEqual(response.json['challenge']['pending']['card']['knowledge_point'],'组合体绘图与检查')

    def test_reset_clears_pending(self):
        self.main(self.qids[0],'B')
        result=self.clients['teacher'].post(f"/api/teacher/students/{self.ids['student']}/reset_learning")
        self.assertEqual(result.status_code,200)
        self.assertIsNone(self.state()['pending']);self.assertEqual(self.state()['passed_question_ids'],[])

    def test_private_answer_bank_cannot_be_downloaded(self):
        anonymous=system.app.test_client()
        for path in ['/challenge_bank.py','/chapter_challenge.py','/.env','/database.db','/assets/../.env']:
            response=anonymous.get(path)
            try:self.assertEqual(response.status_code,404,path)
            finally:response.close()
        for path in ['/challenge.js','/challenge.css','/readability.css','/assets/illustrations/drafting-board.svg']:
            response=anonymous.get(path)
            try:self.assertEqual(response.status_code,200,path)
            finally:response.close()


if __name__=='__main__':unittest.main()
