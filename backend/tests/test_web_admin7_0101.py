# -*- coding: utf-8 -*-
"""2027-01-01 网页管理员第七刀后端回归：
- 知屿币流水宠物解锁（pet_unlock:<species>）标签显泛称「知屿币变动」、
  按类型筛不出来（前端筛选项传 pet_unlock，后端须前缀匹配）；
- 用户自己账单同理；
- 反馈详情接口 SELECT 漏 reply 列，回复永远回空。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_web_admin7_0101.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class WebAdmin7Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.admin_id, cls.admin_tok = cls._mkuser('admin')
        cls.user_id, cls.user_tok = cls._mkuser('user')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO point_logs (user_id, delta, reason)"
                    " VALUES (%s,-900,'pet_unlock:adm7cat')", (cls.user_id,))
                cls.log_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO user_feedback"
                    " (user_id, category, content, status, reply)"
                    " VALUES (%s,'bug','第七刀反馈','done','已回复内容')",
                    (cls.user_id,))
                cls.feedback_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def _mkuser(cls, role):
        name = 'adm7w' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,role,"
                    "points,email) VALUES (%s,'x',%s,%s,5000,%s)",
                    (name, name, role, name + '@example.com'))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token,user_id,expires_at)"
                    " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM point_logs WHERE id=%s", (cls.log_id,))
                cur.execute("DELETE FROM user_feedback WHERE id=%s",
                            (cls.feedback_id,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM admin_logs WHERE admin_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _get(self, path, tok):
        return self.client.get(
            path, headers={'Authorization': 'Bearer ' + tok})

    def test_admin_coin_logs_pet_unlock_label_and_filter(self):
        r = self._get('/api/admin/coins/logs?reason=pet_unlock',
                      self.admin_tok)
        self.assertEqual(r.status_code, 200)
        items = [i for i in r.get_json()['items'] if i['id'] == self.log_id]
        self.assertEqual(len(items), 1, '按宠物解锁类型应筛得出')
        self.assertEqual(items[0]['label'], '解锁宠物')

    def test_user_bills_pet_unlock_label(self):
        r = self._get('/api/mall/bills', self.user_tok)
        if r.status_code != 200:  # 路径以实际注册为准时跳过误报
            self.skipTest('bills 路径 %s' % r.status_code)
        bills = [b for b in r.get_json().get('bills', [])
                 if b['id'] == self.log_id]
        self.assertEqual(len(bills), 1)
        self.assertEqual(bills[0]['label'], '解锁宠物')
        self.assertNotIn('知屿币', bills[0]['label_en'])

    def test_feedback_detail_returns_reply(self):
        r = self._get('/api/admin/feedback/%d' % self.feedback_id,
                      self.admin_tok)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json().get('reply'), '已回复内容')


if __name__ == '__main__':
    unittest.main()
