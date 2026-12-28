# -*- coding: utf-8 -*-
"""后端全量核真第二轮（2026-12-28）盲区补测：退群接口。

覆盖盘点发现 POST /api/groups/<gid>/leave 无任何测试，读码核真：
群里还有其他成员时 doomed 未初始化就引用，退群必 500（成员其实
已删、已提交，用户却看到失败）。本文件锁死：普通成员退群成功、
群主退群转交最早入群成员、最后一人退群解散、非成员 403、游客 401。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_fullcheck2_1228.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class GroupLeaveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.gids = [], []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for gid in cls.gids:
                    cur.execute("DELETE FROM message_reads WHERE message_id IN "
                                "(SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
                    cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, nickname):
        uname = f"gl-{secrets.token_hex(4)}"
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x',%s)", (uname, nickname))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _group(self, owner, members):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO chat_groups (name, owner_id) VALUES (%s,%s)",
                            ('退群测试' + secrets.token_hex(3), owner))
                gid = cur.lastrowid
                for uid in members:
                    cur.execute("INSERT INTO chat_group_members (group_id,user_id) "
                                "VALUES (%s,%s)", (gid, uid))
            conn.commit()
        finally:
            conn.close()
        self.gids.append(gid)
        return gid

    def _members(self, gid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT user_id FROM chat_group_members WHERE group_id=%s "
                            "ORDER BY id", (gid,))
                return [r['user_id'] for r in cur.fetchall()]
        finally:
            conn.close()

    def test_member_leaves_with_others_remaining(self):
        owner, _ = self._user('群主')
        member, mh = self._user('成员')
        gid = self._group(owner, [owner, member])
        r = self.client.post(f'/api/groups/{gid}/leave', headers=mh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._members(gid), [owner])

    def test_owner_leaves_transfers_to_earliest_member(self):
        owner, oh = self._user('群主')
        first, _ = self._user('最早成员')
        second, _ = self._user('后来成员')
        gid = self._group(owner, [owner, first, second])
        r = self.client.post(f'/api/groups/{gid}/leave', headers=oh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT owner_id FROM chat_groups WHERE id=%s", (gid,))
                self.assertEqual(cur.fetchone()['owner_id'], first)
        finally:
            conn.close()
        self.assertEqual(self._members(gid), [first, second])

    def test_last_member_leaves_dissolves_group(self):
        owner, oh = self._user('独苗群主')
        gid = self._group(owner, [owner])
        r = self.client.post(f'/api/groups/{gid}/leave', headers=oh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM chat_groups WHERE id=%s", (gid,))
                self.assertIsNone(cur.fetchone())
        finally:
            conn.close()

    def test_non_member_403_and_guest_401(self):
        owner, _ = self._user('群主')
        outsider, xh = self._user('外人')
        gid = self._group(owner, [owner])
        r = self.client.post(f'/api/groups/{gid}/leave', headers=xh)
        self.assertEqual(r.status_code, 403)
        r = self.client.post(f'/api/groups/{gid}/leave')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self._members(gid), [owner])


class MallRedeemTest(unittest.TestCase):
    """盲区补测：POST /api/mall/redeem 无测试。核真：code 传非字符串
    （数字/列表）时 .strip() 直接 500；查 used_by 后无条件 UPDATE，
    并发同码可双发币——改条件抢占后才发币。"""

    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.codes = [], []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for code in cls.codes:
                    cur.execute("DELETE FROM redeem_codes WHERE code=%s", (code,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM point_logs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self):
        uname = f"mr-{secrets.token_hex(4)}"
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x','兑换')", (uname,))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _code(self, amount=50):
        code = 'FC2' + secrets.token_hex(4).upper()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO redeem_codes (code, amount, created_by) "
                            "VALUES (%s,%s,0)", (code, amount))
            conn.commit()
        finally:
            conn.close()
        self.codes.append(code)
        return code

    def _points(self, uid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT points FROM users WHERE id=%s", (uid,))
                return cur.fetchone()['points']
        finally:
            conn.close()

    def test_redeem_once_second_user_rejected_no_double_grant(self):
        uid1, h1 = self._user()
        uid2, h2 = self._user()
        code = self._code(50)
        before1, before2 = self._points(uid1), self._points(uid2)
        r = self.client.post('/api/mall/redeem', json={'code': code.lower()}, headers=h1)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._points(uid1), before1 + 50)
        r = self.client.post('/api/mall/redeem', json={'code': code}, headers=h2)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self._points(uid2), before2)

    def test_non_string_code_is_400_not_500(self):
        _, h = self._user()
        for bad in (12345, ['x'], {'a': 1}):
            r = self.client.post('/api/mall/redeem', json={'code': bad}, headers=h)
            self.assertEqual(r.status_code, 400, (bad, r.get_data(as_text=True)))

    def test_unknown_and_guest(self):
        _, h = self._user()
        r = self.client.post('/api/mall/redeem',
                             json={'code': 'NOPE' + secrets.token_hex(3)}, headers=h)
        self.assertEqual(r.status_code, 404)
        r = self.client.post('/api/mall/redeem', json={'code': 'X'})
        self.assertEqual(r.status_code, 401)


if __name__ == '__main__':
    unittest.main()
