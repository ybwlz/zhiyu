# -*- coding: utf-8 -*-
"""契约 key 核补（2026-12-29，downloads92 同步批）：

② unread_by_type 的 key 是原始 type（15 种），App 按
admin_notice/system/system_notice/notice/notices 认「系统」类，
其余归互动——后端系统类还有 admin_coins（发币）、redeem（兑换），
App 认不出会把发币/兑换未读算进互动。后端补规范六类
unread_by_category（like/comment/friend/message/updates/system，
与网页通知中心六 tab 同一分区、不重叠、求和=全量未读），
unread_by_type 原样保留（网页徽标在用，不许加别名键双计）。

③ 搜索 scope=mixed 结果行此前不带章节归属：别人的合集章节与
散篇混排、看不出是某本书的一章（public 已排除章节，mixed 没有）。
结果行补 series_id/series_title 标注（散篇为 None），自己章节
照常搜到并标注。

跑法（backend 目录）：
DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_contract_keys_1229.py -v
连本地 MariaDB 开发库，用完清理自己建的数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

TAG = 'ctkey' + secrets.token_hex(3)


class ContractKeysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.doc_ids, cls.series_ids = [], [], []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                def user(name):
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)", (TAG + name, TAG + name))
                    uid = cur.lastrowid
                    cls.uids.append(uid)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    return uid, {'Authorization': 'Bearer ' + tok}

                cls.me, cls.h = user('-me')
                cls.other, _ = user('-other')

                def doc(owner, title):
                    sfx = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility) "
                        "VALUES ('笔记', %s, %s, %s, %s, %s, 'public')",
                        (title, TAG + '-' + sfx, 't' + sfx,
                         TAG + '正文', owner))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    return did

                # 别人的合集一章 + 别人散篇 + 自己合集一章，标题同词
                cls.other_chapter = doc(cls.other, TAG + '词别人章')
                cls.other_loose = doc(cls.other, TAG + '词别人散篇')
                cls.my_chapter = doc(cls.me, TAG + '词自己章')

                def series(owner, title, did):
                    cur.execute(
                        "INSERT INTO note_series (user_id, title, description) "
                        "VALUES (%s, %s, '整本')", (owner, title))
                    sid = cur.lastrowid
                    cls.series_ids.append(sid)
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order) VALUES (%s, %s, 0)",
                        (sid, did))
                    return sid

                cls.other_sid = series(cls.other, TAG + '别人合集',
                                       cls.other_chapter)
                cls.my_sid = series(cls.me, TAG + '自己合集', cls.my_chapter)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for sid in cls.series_ids:
                    cur.execute(
                        "DELETE FROM note_series_items WHERE series_id=%s",
                        (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                if cls.doc_ids:
                    ph = ','.join(['%s'] * len(cls.doc_ids))
                    cur.execute(f"DELETE FROM docs WHERE id IN ({ph})",
                                cls.doc_ids)
                for uid in cls.uids:
                    cur.execute(
                        "DELETE FROM notifications WHERE user_id=%s "
                        "OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _noti(self, typ):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO notifications (user_id, actor_id, type) "
                    "VALUES (%s, %s, %s)", (self.me, self.other, typ))
            conn.commit()
        finally:
            conn.close()

    def test_unread_by_category_six_canonical_keys(self):
        # 每类各来一条，系统类三条（站长通知/发币/兑换）
        for typ in ('like', 'favorite', 'comment', 'mention',
                    'friend_request', 'follow', 'message',
                    'series_update', 'digest',
                    'admin_notice', 'admin_coins', 'redeem'):
            self._noti(typ)
        r = self.client.get('/api/notifications?types=like,favorite',
                            headers=self.h)
        self.assertEqual(r.status_code, 200, r.data)
        d = r.get_json()
        # 原始 type 口径不变（网页徽标靠它分区求和，不许加别名双计）
        self.assertEqual(d['unread_by_type'].get('admin_coins'), 1, d)
        self.assertNotIn('system', d['unread_by_type'], d)
        # 规范六类：全量口径（带 types 筛选也不跳数），六键齐全
        self.assertEqual(d.get('unread_by_category'), {
            'like': 2, 'comment': 2, 'friend': 2, 'message': 1,
            'updates': 2, 'system': 3}, d)
        self.assertEqual(sum(d['unread_by_category'].values()),
                         sum(d['unread_by_type'].values()), d)

    def test_mixed_search_rows_carry_series_annotation(self):
        q = urllib.parse.quote(TAG + '词')
        r = self.client.get(f'/api/search?q={q}&scope=mixed',
                            headers=self.h)
        self.assertEqual(r.status_code, 200, r.data)
        rows = {row['id']: row for row in r.get_json()['results']}
        self.assertIn(self.other_chapter, rows, rows.keys())
        self.assertEqual(rows[self.other_chapter].get('series_id'),
                         self.other_sid, rows[self.other_chapter])
        self.assertEqual(rows[self.other_chapter].get('series_title'),
                         TAG + '别人合集', rows[self.other_chapter])
        self.assertIn(self.my_chapter, rows, rows.keys())
        self.assertEqual(rows[self.my_chapter].get('series_id'),
                         self.my_sid, rows[self.my_chapter])
        self.assertIn(self.other_loose, rows, rows.keys())
        self.assertIsNone(rows[self.other_loose].get('series_id'),
                          rows[self.other_loose])


if __name__ == '__main__':
    unittest.main()
