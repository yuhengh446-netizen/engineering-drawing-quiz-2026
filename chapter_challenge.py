"""Persistent, server-checked chapter progression and mandatory remedial loops."""
import uuid
from flask import request, jsonify
from psycopg.types.json import Jsonb
from challenge_bank import make_card


def ensure_challenge_schema(conn):
    row=conn.execute("SELECT to_regclass('chapter_challenge_progress') AS name").fetchone()
    exists=row['name'] if isinstance(row,dict) else row[0]
    conn.execute('''CREATE TABLE IF NOT EXISTS chapter_challenge_progress (
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        question_id BIGINT NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
        passed BOOLEAN NOT NULL DEFAULT FALSE, pending BOOLEAN NOT NULL DEFAULT FALSE,
        attempts INTEGER NOT NULL DEFAULT 0, card JSONB,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY(user_id, question_id), CHECK (NOT (passed AND pending))
    ); CREATE INDEX IF NOT EXISTS idx_challenge_pending ON chapter_challenge_progress(user_id) WHERE pending;''')
    if not exists:
        conn.execute('''INSERT INTO chapter_challenge_progress(user_id,question_id,passed)
            SELECT DISTINCT user_id,question_id,TRUE FROM answers
            WHERE is_correct AND assignment_id IS NULL ON CONFLICT DO NOTHING''')


def public_card(card):
    return {key:value for key,value in card.items() if key!='correct_answer'} if card else None


def snapshot(conn, user_id, chapter):
    rows=conn.execute('''SELECT q.id,p.passed FROM questions q
        LEFT JOIN chapter_challenge_progress p ON p.question_id=q.id AND p.user_id=%s
        WHERE q.chapter_id=%s AND NOT q.retired ORDER BY q.display_order,q.id''',(user_id,chapter)).fetchall()
    pending=conn.execute('''SELECT p.*,q.chapter_id FROM chapter_challenge_progress p
        JOIN questions q ON q.id=p.question_id WHERE p.user_id=%s AND p.pending AND NOT q.retired ORDER BY p.updated_at LIMIT 1''',(user_id,)).fetchone()
    return {'passed_question_ids':[row['id'] for row in rows if row['passed']],
            'current_question_id':next((row['id'] for row in rows if not row['passed']),None),
            'pending':({'question_id':pending['question_id'],'chapter':pending['chapter_id'],
                        'attempts':pending['attempts'],'card':public_card(pending['card'])} if pending else None)}


def validate_main(conn, user, question):
    state=snapshot(conn,user['id'],question['chapter_id'])
    if state['pending']:
        return '先完成待补练题，答对后才能继续闯关',state
    if user['role']=='student' and question['id'] not in state['passed_question_ids'] and state['current_question_id']!=question['id']:
        return '请按章节顺序完成当前主线题',state
    return None,state


def record_main(conn, user, question, correct):
    card=None if correct else make_card(question,0,uuid.uuid4().hex)
    conn.execute('''INSERT INTO chapter_challenge_progress(user_id,question_id,passed,pending,attempts,card)
        VALUES(%s,%s,%s,%s,0,%s) ON CONFLICT(user_id,question_id) DO UPDATE
        SET passed=EXCLUDED.passed,pending=EXCLUDED.pending,attempts=0,card=EXCLUDED.card,updated_at=NOW()''',
        (user['id'],question['id'],correct,not correct,Jsonb(card) if card else None))
    return snapshot(conn,user['id'],question['chapter_id'])


def register_challenge(app,get_db,require_login,check_answer,refresh_progress):
    @app.route('/api/challenge/remediation',methods=['POST'])
    def remediate():
        user,response,status=require_login()
        if response:return response,status
        data=request.get_json(silent=True) or {}
        qid=data.get('question_id')
        if type(qid) is not int or qid<=0:return jsonify(success=False,message='补练题参数无效'),400
        with get_db() as conn:
            conn.execute('SELECT id FROM users WHERE id=%s FOR UPDATE',(user['id'],))
            row=conn.execute('''SELECT p.*,q.chapter_id FROM chapter_challenge_progress p
                JOIN questions q ON q.id=p.question_id WHERE p.user_id=%s AND p.question_id=%s AND NOT q.retired FOR UPDATE OF p''',(user['id'],qid)).fetchone()
            if not row or not row['pending']:
                return jsonify(success=False,message='当前没有待完成的补练题'),409
            if data.get('token')!=row['card']['token']:
                return jsonify(success=False,message='补练题已更新，请按当前题目重新作答',challenge=snapshot(conn,user['id'],row['chapter_id'])),409
            correct,answer=check_answer('single',data.get('answer'),row['card']['correct_answer'])
            if answer is None:return jsonify(success=False,message='请选择一个选项'),400
            attempts=row['attempts']+1
            if correct:
                conn.execute('''UPDATE chapter_challenge_progress SET passed=TRUE,pending=FALSE,attempts=%s,card=NULL,updated_at=NOW()
                    WHERE user_id=%s AND question_id=%s''',(attempts,user['id'],qid))
            else:
                question=conn.execute('SELECT * FROM questions WHERE id=%s',(qid,)).fetchone()
                card=make_card(question,attempts,uuid.uuid4().hex)
                conn.execute('''UPDATE chapter_challenge_progress SET attempts=%s,card=%s,updated_at=NOW()
                    WHERE user_id=%s AND question_id=%s''',(attempts,Jsonb(card),user['id'],qid))
            state=snapshot(conn,user['id'],row['chapter_id'])
        progress=refresh_progress(user['id']) if correct else None
        return jsonify(success=True,correct=correct,challenge=state,
                       message='补练通过，可以继续主线闯关' if correct else '再看一遍知识点，继续完成同类题',
                       chapter_statuses=[{'chapter':n,'is_unlocked':int(v['is_unlocked']),'is_completed':int(v['is_completed'])} for n,v in sorted(progress.items())] if progress else None)
