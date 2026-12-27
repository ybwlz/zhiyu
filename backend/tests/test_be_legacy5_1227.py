# -*- coding: utf-8 -*-
"""后端/网页遗留组五（2026-12-27）：
- 好友通过通知：respond accept 与反向申请自动通过都给申请人发
  friend_accepted；偏好关 friend_request 类不生成；重复处理不重复发；
  通知列表 types=friend_accepted 可筛、回 actor_id 供点进主页。
- 闪卡编辑：PATCH 改 front/back/deck 后复习进度（reps/interval/due）不丢；
  非本人 404；空问题面 400 说人话且旧卡不变。
- 计划关联笔记：关联的他人笔记转私密/进回收站/被删后，计划列表与
  /plans/<id>/docs 不再泄露标题，明说 available=False；自己的私密笔记照常。
- 专注刷新恢复：GET /api/focus/current 回进行中会话与剩余秒；
  已结束不复活（回 null）；过期未结回 remaining 0 + expired；
  finish 连点第二次 400 不重复记；actual_min 不超过计划时长。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_legacy5_1227.py -v
"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

SUF = secrets.token_hex(4)

def _user(name):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username,password_hash,nickname) VALUES (%s,'x',%s)",
                        ('legacy5-' + name + '-' + SUF, '遗留五' + name))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok

def _doc(uid, title, visibility='public', trashed=False):
    s = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility,trashed_at) "
                        "VALUES ('笔记',%s,%s,%s,'正文',%s,%s,%s)",
                        (title, 'legacy5-' + s, 'l5' + s, uid, visibility,
                         '2026-12-27 00:00:00' if trashed else None))
            did = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return did

def _q(sql, args=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()

class Legacy5Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.a, cls.ta = _user('a'); cls.b, cls.tb = _user('b')
        cls.c, cls.tc = _user('c'); cls.d, cls.td = _user('d')
        cls.e, cls.te = _user('e'); cls.f, cls.tf = _user('f')

    @classmethod
    def tearDownClass(cls):
        uids = [cls.a, cls.b, cls.c, cls.d, cls.e, cls.f]
        ph = ','.join(['%s'] * len(uids))
        for sql in [
            f"DELETE FROM notifications WHERE user_id IN ({ph}) OR actor_id IN ({ph})",
            f"DELETE FROM friendships WHERE user_id IN ({ph}) OR friend_id IN ({ph})",
            f"DELETE FROM user_notification_prefs WHERE user_id IN ({ph})",
            f"DELETE FROM flashcards WHERE user_id IN ({ph})",
            f"DELETE FROM focus_sessions WHERE user_id IN ({ph})",
            f"DELETE FROM plan_docs WHERE plan_id IN (SELECT id FROM plans WHERE user_id IN ({ph}))",
            f"DELETE FROM plans WHERE user_id IN ({ph})",
            f"DELETE FROM docs WHERE user_id IN ({ph})",
            f"DELETE FROM tokens WHERE user_id IN ({ph})",
            f"DELETE FROM users WHERE id IN ({ph})",
        ]:
            n = sql.count('%s') // len(uids)
            try:
                _q(sql, tuple(uids * n))
            except Exception as ex:
                print('cleanup skip', ex)

    def _h(self, tok): return {'Authorization': 'Bearer ' + tok}

    def test_friend_accept_notifies_requester(self):
        # a 申请 b，b 通过 → a 收到 friend_accepted，b 不收到给自己的
        r = self.client.post('/api/friends/request', json={'user_id': str(self.b)}, headers=self._h(self.ta))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rid = _q("SELECT id FROM friendships WHERE user_id=%s AND friend_id=%s", (self.a, self.b))[0]['id']
        r = self.client.post(f'/api/friends/{rid}', json={'action': 'accept'}, headers=self._h(self.tb))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rows = _q("SELECT * FROM notifications WHERE user_id=%s AND type='friend_accepted'", (self.a,))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['actor_id'], self.b)
        self.assertEqual(list(_q("SELECT * FROM notifications WHERE user_id=%s AND type='friend_accepted'", (self.b,))), [])
        # 重复处理 409 且不重复发
        r = self.client.post(f'/api/friends/{rid}', json={'action': 'accept'}, headers=self._h(self.tb))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(_q("SELECT * FROM notifications WHERE user_id=%s AND type='friend_accepted'", (self.a,))), 1)
        # 通知列表可按类型筛且回 actor_id（点进对方主页用）
        r = self.client.get('/api/notifications?types=friend_accepted', headers=self._h(self.ta))
        items = r.get_json()['list']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['actor_id'], self.b)

    def test_friend_auto_accept_notifies_and_prefs_gate(self):
        # c 申请 d；d 关掉好友类通知后反向申请 c 自动通过 → c 收到，d 不收 friend_request 类
        r = self.client.post('/api/friends/request', json={'user_id': str(self.d)}, headers=self._h(self.tc))
        self.assertEqual(r.status_code, 200)
        r = self.client.put('/api/notifications/prefs', json={'friend_request': False}, headers=self._h(self.td))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/friends/request', json={'user_id': str(self.c)}, headers=self._h(self.td))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json().get('auto_accepted'))
        rows = _q("SELECT * FROM notifications WHERE user_id=%s AND type='friend_accepted'", (self.c,))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['actor_id'], self.d)
        # 偏好关掉的人：列表里 friend_accepted 不显（e 申请 f 前 f 先关类，f 通过后 e 也收不到）
        self.client.put('/api/notifications/prefs', json={'friend_request': False}, headers=self._h(self.te))
        self.client.post('/api/friends/request', json={'user_id': str(self.f)}, headers=self._h(self.te))
        rid = _q("SELECT id FROM friendships WHERE user_id=%s AND friend_id=%s", (self.e, self.f))[0]['id']
        self.client.post(f'/api/friends/{rid}', json={'action': 'accept'}, headers=self._h(self.tf))
        self.assertEqual(list(_q("SELECT * FROM notifications WHERE user_id=%s AND type='friend_accepted'", (self.e,))), [])

    def test_flashcard_edit_keeps_progress(self):
        _q("INSERT INTO flashcards (user_id,front,back,deck,reps,lapses,interval_days,next_review_at) "
           "VALUES (%s,'旧问题','旧答案','旧组',5,2,7,NOW()+INTERVAL 7 DAY)", (self.a,))
        cid = _q("SELECT id FROM flashcards WHERE user_id=%s", (self.a,))[0]['id']
        r = self.client.patch(f'/api/flashcards/{cid}',
                              json={'front': '新问题', 'back': '新答案', 'deck': '新组'},
                              headers=self._h(self.ta))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual((data['front'], data['back'], data['deck']), ('新问题', '新答案', '新组'))
        self.assertEqual((data['reps'], data['lapses'], data['interval_days']), (5, 2, 7))
        # 非本人 404；空问题面 400 人话且旧值不变
        r = self.client.patch(f'/api/flashcards/{cid}', json={'front': '偷改'}, headers=self._h(self.tb))
        self.assertEqual(r.status_code, 404)
        r = self.client.patch(f'/api/flashcards/{cid}', json={'front': '  '}, headers=self._h(self.ta))
        self.assertEqual(r.status_code, 400)
        self.assertIn('问题', r.get_json()['error']['message'])
        self.assertEqual(_q("SELECT front FROM flashcards WHERE id=%s", (cid,))[0]['front'], '新问题')

    def test_plan_docs_unavailable_no_title_leak(self):
        own_priv = _doc(self.a, '遗留五自己的私密', 'private')
        other_pub = _doc(self.b, '遗留五他人公开后转私密', 'public')
        r = self.client.post('/api/plans', json={'title': '遗留五计划', 'target_type': 'minutes',
                             'target_value': 100, 'doc_ids': [own_priv, other_pub]}, headers=self._h(self.ta))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        plan_id = r.get_json()['plan']['id']
        _q("UPDATE docs SET visibility='private' WHERE id=%s", (other_pub,))
        r = self.client.get('/api/plans', headers=self._h(self.ta))
        plan = [p for p in r.get_json()['plans'] if p['id'] == plan_id][0]
        by_id = {d['id']: d for d in plan['docs']}
        self.assertEqual(by_id[own_priv]['title'], '遗留五自己的私密')
        self.assertTrue(by_id[own_priv]['available'])
        self.assertFalse(by_id[other_pub]['available'])
        self.assertNotIn('遗留五他人公开后转私密', str(plan))
        # /docs 子接口同口径
        r = self.client.get(f'/api/plans/{plan_id}/docs', headers=self._h(self.ta))
        self.assertNotIn('遗留五他人公开后转私密', r.get_data(as_text=True))
        # 删掉（硬删）后仍明说不可见，不消失不泄露
        _q("DELETE FROM docs WHERE id=%s", (other_pub,))
        r = self.client.get(f'/api/plans/{plan_id}/docs', headers=self._h(self.ta))
        docs = {d['id']: d for d in r.get_json()['docs']}
        self.assertIn(other_pub, docs)
        self.assertFalse(docs[other_pub]['available'])
        self.assertFalse(docs[other_pub]['title'])

    def test_focus_current_restore_and_finish_once(self):
        self.assertEqual(self.client.get('/api/focus/current').status_code, 401)
        r = self.client.get('/api/focus/current', headers=self._h(self.ta))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIsNone(r.get_json()['session'])
        r = self.client.post('/api/focus/start', json={'duration_min': 25}, headers=self._h(self.ta))
        sid = r.get_json()['session']['id']
        # 模拟已专注 10 分钟后刷新页面
        _q("UPDATE focus_sessions SET started_at=NOW()-INTERVAL 10 MINUTE WHERE id=%s", (sid,))
        r = self.client.get('/api/focus/current', headers=self._h(self.ta))
        s = r.get_json()['session']
        self.assertEqual(s['id'], sid)
        self.assertTrue(14 * 60 <= s['remaining_sec'] <= 15 * 60, s)
        self.assertFalse(s['expired'])
        # 别人的 current 看不到我的
        r = self.client.get('/api/focus/current', headers=self._h(self.tb))
        self.assertIsNone(r.get_json()['session'])
        # 放弃后不复活；连点 finish 第二次 400
        r = self.client.post('/api/focus/finish', json={'session_id': sid, 'status': 'interrupted'}, headers=self._h(self.ta))
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/focus/finish', json={'session_id': sid, 'status': 'interrupted'}, headers=self._h(self.ta))
        self.assertEqual(r.status_code, 400)
        r = self.client.get('/api/focus/current', headers=self._h(self.ta))
        self.assertIsNone(r.get_json()['session'])

    def test_focus_expired_current_and_actual_capped(self):
        r = self.client.post('/api/focus/start', json={'duration_min': 15}, headers=self._h(self.a and self.ta))
        sid = r.get_json()['session']['id']
        _q("UPDATE focus_sessions SET started_at=NOW()-INTERVAL 3 DAY WHERE id=%s", (sid,))
        r = self.client.get('/api/focus/current', headers=self._h(self.ta))
        s = r.get_json()['session']
        self.assertEqual(s['remaining_sec'], 0)
        self.assertTrue(s['expired'])
        r = self.client.post('/api/focus/finish', json={'session_id': sid, 'status': 'done'}, headers=self._h(self.ta))
        self.assertEqual(r.status_code, 200)
        self.assertLessEqual(r.get_json()['actual_min'], 15)

if __name__ == '__main__':
    unittest.main()
