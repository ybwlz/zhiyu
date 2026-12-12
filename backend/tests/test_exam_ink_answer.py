# -*- coding: utf-8 -*-
"""考试手写答题：简答/填空可只交手写笔画，落库可回看；纯手写不假装 AI 判分。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

INK={"width":360,"height":240,"strokes":[{"points":[[10,20,0.5],[60,80,0.6]],"color":"#000000","width":2.0,"tool":"pen"}]}

class ExamInkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client=app.test_client(); s=secrets.token_hex(4); cls.uids=[]
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                for n in ("a","b"):
                    cur.execute("INSERT INTO users (username,password_hash,nickname) VALUES (%s,'x',%s)",("ei-"+n+"-"+s,"手写"+n))
                    uid=cur.lastrowid; tok=secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",(tok,uid))
                    cls.uids.append(uid); setattr(cls,"uid_"+n,uid); setattr(cls,"tok_"+n,tok)
            conn.commit()
        finally: conn.close()
    @classmethod
    def tearDownClass(cls):
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    for t in ("ai_tasks","question_attempts","question_mastery","questions","tokens","users"):
                        col="owner_id" if t=="questions" else ("id" if t=="users" else "user_id")
                        cur.execute(f"DELETE FROM {t} WHERE {col}=%s",(uid,))
            conn.commit()
        finally: conn.close()
    def h(self,t): return {"Authorization":"Bearer "+t}
    def mkq(self,qtype="essay"):
        r=self.client.post("/api/questions",json={"stem":"计算并说明","qtype":qtype,"answer":"A" if qtype=="single" else "42","options":[{"key":"A","text":"甲"},{"key":"B","text":"乙"}] if qtype=="single" else None},headers=self.h(self.tok_a))
        self.assertIn(r.status_code,(200,201),r.get_data(as_text=True)); return r.get_json()["data"]["id"]
    def test_ink_only_essay_saved_reviewable_not_graded(self):
        qid=self.mkq()
        r=self.client.post(f"/api/questions/{qid}/attempts",json={"given_answer":"","ink_answer":INK},headers=self.h(self.tok_a))
        self.assertEqual(r.status_code,200,r.get_data(as_text=True)); d=r.get_json()["data"]
        self.assertIsNone(d["correct"]); self.assertTrue(d["has_ink"])
        g=self.client.get(f"/api/questions/attempts/{d['attempt_id']}",headers=self.h(self.tok_a))
        self.assertEqual(g.status_code,200,g.get_data(as_text=True))
        gd=g.get_json()["data"]; self.assertEqual(gd["ink_answer"]["strokes"][0]["points"][1][0],60)
        other=self.client.get(f"/api/questions/attempts/{d['attempt_id']}",headers=self.h(self.tok_b))
        self.assertEqual(other.status_code,404)
        grade=self.client.post("/api/ai/tasks",json={"kind":"grade","attempt_id":d["attempt_id"]},headers=self.h(self.tok_a))
        self.assertEqual(grade.status_code,400,grade.get_data(as_text=True))
        self.assertIn("ink_not_graded",grade.get_data(as_text=True))
    def test_ink_blank_not_auto_wrong_and_objective_rejected(self):
        qid=self.mkq("blank")
        r=self.client.post(f"/api/questions/{qid}/attempts",json={"given_answer":"","ink_answer":INK},headers=self.h(self.tok_a))
        self.assertEqual(r.status_code,200,r.get_data(as_text=True)); self.assertIsNone(r.get_json()["data"]["correct"])
        q2=self.mkq("single")
        r2=self.client.post(f"/api/questions/{q2}/attempts",json={"given_answer":"A","ink_answer":INK},headers=self.h(self.tok_a))
        self.assertEqual(r2.status_code,400)
    def test_bad_ink_rejected(self):
        qid=self.mkq()
        for bad in ({"width":0,"height":10,"strokes":[]},{"width":10,"height":10,"strokes":[{"points":[["x",1]]}]},{"width":10,"height":10,"strokes":[{"points":[[99999,1]]}]}):
            r=self.client.post(f"/api/questions/{qid}/attempts",json={"given_answer":"","ink_answer":bad},headers=self.h(self.tok_a))
            self.assertEqual(r.status_code,400,bad)
if __name__=="__main__": unittest.main()
