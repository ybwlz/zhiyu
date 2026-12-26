# -*- coding: utf-8 -*-
"""2026-12-27 搜人分页核真：超一页不截断无声、total 只数可见、
注销/隐藏不计入、profile_visible=0 时币数遮蔽、LIKE 通配符不放大、
无分页参数保持旧列表响应（App 兼容）、未登录 401。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_searchlearn_1227.py
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

N = 25  # 可见匹配人数 > 旧 LIMIT 20


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    ids = []
    try:
        with conn.cursor() as cur:
            for i in range(N):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, points, public_id) "
                    "VALUES (%s, 'x', %s, %s, %s)",
                    (f'sl-{suffix}-{i:02d}', f'搜人分页{suffix}号{i}', 100 + i,
                     secrets.token_hex(8)))
                ids.append(cur.lastrowid)
            # 隐藏（search_visible=0）、注销、主页隐藏（profile_visible=0，币数须遮蔽）
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, search_visible) "
                "VALUES (%s, 'x', %s, 0)", (f'sl-{suffix}-hid', f'搜人分页{suffix}隐藏'))
            hid = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, cancelled_at) "
                "VALUES (%s, 'x', %s, NOW())", (f'sl-{suffix}-can', f'搜人分页{suffix}注销'))
            can = cur.lastrowid
            cur.execute(
                "UPDATE users SET profile_visible=0, points=999 WHERE id=%s", (ids[1],))
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, ids[0]))
        conn.commit()
    finally:
        conn.close()
    return {'suffix': suffix, 'ids': ids, 'hid': hid, 'can': can, 'tok': tok}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            all_ids = seed['ids'] + [seed['hid'], seed['can']]
            ph = ','.join(['%s'] * len(all_ids))
            cur.execute(f"DELETE FROM tokens WHERE user_id IN ({ph})", all_ids)
            cur.execute(f"DELETE FROM follows WHERE follower_id IN ({ph}) OR followee_id IN ({ph})",
                        all_ids + all_ids)
            cur.execute(f"DELETE FROM users WHERE id IN ({ph})", all_ids)
        conn.commit()
    finally:
        conn.close()


class SearchPaginationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.seed = _seed()
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _h(self):
        return {'Authorization': 'Bearer ' + self.seed['tok']}

    def _q(self):
        return 'sl-' + self.seed['suffix']

    def test_01_paginated_total_only_visible(self):
        r = self.client.get(f"/api/users/search?q={self._q()}&offset=0&limit=20",
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(d['total'], N)  # 隐藏+注销不计入
        self.assertEqual(len(d['items']), 20)
        self.assertTrue(d['has_more'])
        ids = [u['id'] for u in d['items']]
        self.assertNotIn(self.seed['hid'], ids)
        self.assertNotIn(self.seed['can'], ids)

    def test_02_second_page_no_overlap_stable(self):
        r1 = self.client.get(f"/api/users/search?q={self._q()}&offset=0&limit=20",
                             headers=self._h()).get_json()
        r2 = self.client.get(f"/api/users/search?q={self._q()}&offset=20&limit=20",
                             headers=self._h()).get_json()
        self.assertEqual(len(r2['items']), N - 20)
        self.assertFalse(r2['has_more'])
        self.assertEqual({u['id'] for u in r1['items']} & {u['id'] for u in r2['items']}, set())
        # 排序稳定：重查第一页顺序一致
        r1b = self.client.get(f"/api/users/search?q={self._q()}&offset=0&limit=20",
                              headers=self._h()).get_json()
        self.assertEqual([u['id'] for u in r1['items']], [u['id'] for u in r1b['items']])

    def test_03_legacy_list_response_compat(self):
        r = self.client.get(f"/api/users/search?q={self._q()}", headers=self._h())
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertIsInstance(d, list)  # App 旧口径：直接列表
        self.assertEqual(len(d), 20)

    def test_04_profile_hidden_points_masked_and_public_id(self):
        r = self.client.get(f"/api/users/search?q={self._q()}&offset=0&limit=50",
                            headers=self._h()).get_json()
        row = next(u for u in r['items'] if u['id'] == self.seed['ids'][1])
        self.assertEqual(row['points'], 0)  # profile_visible=0 不露币数
        self.assertTrue(row.get('other_public_id'))  # 点进主页用 public_id 不用数字 id
        self.assertEqual(row['other_public_id'], row['public_id'])

    def test_05_like_wildcards_not_amplified(self):
        r = self.client.get("/api/users/search?q=%25&offset=0&limit=50", headers=self._h())
        d = r.get_json()
        self.assertEqual(d['total'], 0)  # q='%' 不许匹配全站
        r = self.client.get("/api/users/search?q=_&offset=0&limit=50", headers=self._h())
        self.assertEqual(r.get_json()['total'], 0)

    def test_06_guest_401_and_bad_params_clamped(self):
        r = self.client.get(f"/api/users/search?q={self._q()}&offset=0&limit=20")
        self.assertEqual(r.status_code, 401)
        r = self.client.get(f"/api/users/search?q={self._q()}&offset=-5&limit=9999",
                            headers=self._h())
        d = r.get_json()
        self.assertEqual(d['offset'], 0)
        self.assertLessEqual(d['limit'], 50)
        self.assertEqual(len(d['items']), N)


if __name__ == '__main__':
    unittest.main()
