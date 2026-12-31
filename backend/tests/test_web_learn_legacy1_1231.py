# -*- coding: utf-8 -*-
"""网页学习遗留第一刀（2026-12-31）：
①整卷交卷 ink_answer 后端不读不存：纯手写主观答案永久丢失还记 0 分
  ——须存笔画、判分状态 not_graded（不记 0）、记录能回看；
②主观题补打分失败误报：regrade 须如实报 graded/failed 数，
  ai_unavailable 的 grading 须落作答行供重试/回看；
③专注带 plan_id 完成推进计划（后端回归，前端接线见 mjs 守卫）。
跑法：DB_HOST=127.0.0.1 venv python -m pytest tests/test_web_learn_legacy1_1231.py -v
"""
import json
import os
import secrets
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes import rubric_routes  # noqa: E402

INK = {"width": 360, "height": 240, "strokes": [
    {"points": [[10, 20, 0.5], [60, 80, 0.6]], "color": "#000000",
     "width": 2.0, "tool": "pen"}]}


class LearnLegacy1Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        s = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname) "
                    "VALUES (%s,'x','遗留一刀')", ("ll1-" + s,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token,user_id,expires_at) "
                    "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                uid = cls.uid
                cur.execute("DELETE FROM grading_rubrics WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM exam_paper_items WHERE paper_id IN "
                            "(SELECT id FROM exam_papers WHERE owner_id=%s)", (uid,))
                cur.execute("DELETE FROM exam_papers WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM exam_sessions WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM focus_sessions WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM plans WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def h(self):
        return {"Authorization": "Bearer " + self.tok}

    def mkq(self, qtype, answer, score=5):
        r = self.client.post("/api/questions", json={
            "stem": "题-" + qtype, "qtype": qtype, "answer": answer,
            "score": score,
            "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}]
            if qtype == "single" else None}, headers=self.h())
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        return r.get_json()["data"]["id"]

    def mkpaper(self, qids):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO exam_papers (owner_id,title,status) "
                            "VALUES (%s,'遗留卷','confirmed')", (self.uid,))
                pid = cur.lastrowid
                item_ids = []
                for i, qid in enumerate(qids):
                    cur.execute(
                        "INSERT INTO exam_paper_items "
                        "(paper_id,item_order,item_no,confirmed,question_id) "
                        "VALUES (%s,%s,%s,1,%s)", (pid, i, i + 1, qid))
                    item_ids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()
        return pid, item_ids

    def test_paper_pure_ink_saved_not_zero(self):
        q_essay = self.mkq("essay", "参考答案")
        q_single = self.mkq("single", "A", score=2)
        pid, items = self.mkpaper([q_essay, q_single])
        r = self.client.post(f"/api/exam-papers/{pid}/attempts", json={
            "duration_sec": 600,
            "answers": [
                {"item_id": items[0], "given_answer": "", "ink_answer": INK},
                {"item_id": items[1], "given_answer": "A"},
            ]}, headers=self.h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        d = r.get_json()["data"]
        essay, single = d["items"][0], d["items"][1]
        self.assertEqual(essay["grading_status"], "not_graded",
                         "纯手写不许记 unanswered/0 分")
        self.assertIsNone(essay["earned_score"])
        self.assertIsNone(essay["correct"])
        self.assertTrue(essay.get("has_ink"))
        self.assertEqual(single["earned_score"], 2)
        self.assertEqual(d["score"], 2)
        # 记录能回看笔画
        g = self.client.get(
            f"/api/questions/attempts/{essay['attempt_id']}", headers=self.h())
        self.assertEqual(g.status_code, 200, g.get_data(as_text=True))
        gd = g.get_json()["data"]
        self.assertEqual(gd["ink_answer"]["strokes"][0]["points"][1][0], 60)
        self.assertTrue(gd["has_ink"])
        sess = self.client.get(
            f"/api/questions/exam-sessions/{d['session_id']}", headers=self.h())
        self.assertEqual(sess.status_code, 200, sess.get_data(as_text=True))
        sitems = sess.get_json()["data"]["items"]
        self.assertTrue(sitems[0]["has_ink"])
        self.assertEqual(sitems[0]["ink_answer"]["strokes"][0]["points"][0][0], 10)

    def test_paper_bad_ink_rejected_not_silently_dropped(self):
        q_essay = self.mkq("essay", "参考答案")
        pid, items = self.mkpaper([q_essay])
        r = self.client.post(f"/api/exam-papers/{pid}/attempts", json={
            "duration_sec": 60,
            "answers": [{"item_id": items[0], "given_answer": "",
                         "ink_answer": {"width": 0, "height": 10,
                                        "strokes": []}}]},
            headers=self.h())
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_regrade_failure_honest_and_retryable(self):
        q_essay = self.mkq("essay", "参考答案")
        pid, items = self.mkpaper([q_essay])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO grading_rubrics "
                    "(owner_id,question_id,paper_id,source,status,points,"
                    "total_score) VALUES (%s,%s,%s,'manual','confirmed',%s,5)",
                    (self.uid, q_essay, pid,
                     json.dumps([{"text": "要点一", "score": 5}])))
            conn.commit()
        finally:
            conn.close()
        with mock.patch.object(rubric_routes, "grade_with_rubric",
                               return_value=(None, "AI 暂时不可用")):
            r = self.client.post(f"/api/exam-papers/{pid}/attempts", json={
                "duration_sec": 60,
                "answers": [{"item_id": items[0],
                             "given_answer": "我的文字答案"}]},
                headers=self.h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        d = r.get_json()["data"]
        self.assertEqual(d["items"][0]["grading_status"], "ai_unavailable")
        aid = d["items"][0]["attempt_id"]
        # grading 落行：回看能看到失败状态，可据此重试
        g = self.client.get(f"/api/questions/attempts/{aid}", headers=self.h())
        gd = g.get_json()["data"]
        self.assertEqual((gd.get("grading") or {}).get("status"),
                         "ai_unavailable", "判分失败状态没落作答行")
        # 补打分再失败：如实报 failed，不装打完
        with mock.patch.object(rubric_routes, "grade_with_rubric",
                               return_value=(None, "AI 还是不可用")):
            rg = self.client.post(
                f"/api/exam-papers/{pid}/attempts/{d['session_id']}/regrade",
                json={}, headers=self.h())
        self.assertEqual(rg.status_code, 200, rg.get_data(as_text=True))
        rd = rg.get_json()["data"]
        self.assertEqual(rd.get("graded_count"), 0)
        self.assertEqual(rd.get("failed_count"), 1)
        self.assertEqual(rd["items"][0]["grading"]["status"], "ai_unavailable")
        # 重试成功：真打分、场次总分更新
        ok = {"percent": 80, "earned_score": 4, "full_score": 5,
              "comment": "不错", "points": [{"text": "要点一", "earned": 4}]}
        with mock.patch.object(rubric_routes, "grade_with_rubric",
                               return_value=(ok, "")):
            rg2 = self.client.post(
                f"/api/exam-papers/{pid}/attempts/{d['session_id']}/regrade",
                json={}, headers=self.h())
        rd2 = rg2.get_json()["data"]
        self.assertEqual(rd2.get("graded_count"), 1)
        self.assertEqual(rd2.get("failed_count"), 0)
        self.assertEqual(rd2["score"], 4)

    def test_focus_with_plan_id_advances_plan(self):
        r = self.client.post("/api/plans", json={
            "title": "专注推进计划", "target_type": "minutes",
            "target_value": 100}, headers=self.h())
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        plan_id = (r.get_json().get("plan") or r.get_json().get("data")
                   or {})["id"]
        s = self.client.post("/api/focus/start", json={
            "duration_min": 25, "plan_id": plan_id}, headers=self.h())
        self.assertEqual(s.status_code, 200, s.get_data(as_text=True))
        sid = s.get_json()["session"]["id"]
        self.assertEqual(s.get_json()["session"]["plan_id"], plan_id)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE focus_sessions SET started_at="
                            "NOW()-INTERVAL 25 MINUTE WHERE id=%s", (sid,))
            conn.commit()
        finally:
            conn.close()
        f = self.client.post("/api/focus/finish", json={
            "session_id": sid, "status": "done"}, headers=self.h())
        self.assertEqual(f.status_code, 200, f.get_data(as_text=True))
        plans = self.client.get("/api/plans", headers=self.h()).get_json()
        mine = [p for p in plans["plans"] if p["id"] == plan_id][0]
        self.assertGreaterEqual(mine["current_value"], 25,
                                "带 plan_id 专注完成没推进计划")


if __name__ == "__main__":
    unittest.main()
