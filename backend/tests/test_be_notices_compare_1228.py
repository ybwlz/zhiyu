# -*- coding: utf-8 -*-
"""notices 与 stats/compare 盲区核真（2026-12-28）。

调用方核真：/api/notices + /read 网页消息页系统通知 + App 通知中心
系统 tab 在调；/api/stats/compare 网页 MeStats + App 阅读统计/书房小结
在调。都不是假功能。本文件锁口径并修：
- 分页参数非数字以前 int() 直接 500；
- /notices/read 传 ids 全是非法值以前会把全部标已读，ids 传字符串
  以前逐字拆成多个 id，body 非对象以前 500；
- stats/compare 新增笔记以前把回收站里的也算进去，
  本周窗含未来时间行。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_notices_compare_1228.py -v
"""
import json
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
import resource_read  # noqa: E402
from app import app  # noqa: E402

CHINA = timezone(timedelta(hours=8))


def _utc_str(china_dt):
    return china_dt.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


class NoticesCompareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    for tbl in ('notifications', 'read_logs', 'review_schedule',
                                'resources', 'tokens'):
                        cur.execute(f"DELETE FROM {tbl} WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self):
        sfx = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x',%s)", (f'nc-{sfx}', '核真'))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _notice(self, uid, actor, title='标题', content='正文', extra=None,
                typ='admin_notice', is_read=0):
        if extra is None:
            extra = json.dumps({'title': title, 'content': content},
                               ensure_ascii=False)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO notifications (user_id,actor_id,type,extra,is_read) "
                            "VALUES (%s,%s,%s,%s,%s)", (uid, actor, typ, extra, is_read))
                nid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return nid

    def _unread(self, uid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM notifications WHERE user_id=%s "
                            "AND type='admin_notice' AND is_read=0", (uid,))
                return cur.fetchone()['c']
        finally:
            conn.close()

    # ── /api/notices ──
    def test_notices_auth_isolation_and_shape(self):
        self.assertEqual(self.client.get('/api/notices').status_code, 401)
        self.assertEqual(self.client.post('/api/notices/read', json={}).status_code, 401)
        a, ha = self._user()
        b, hb = self._user()
        n1 = self._notice(a, b, '给A的', '只给A看')
        self._notice(b, a, '给B的', '只给B看')
        self._notice(a, b, '点赞类', '', typ='like')
        r = self.client.get('/api/notices', headers=ha)
        self.assertEqual(r.status_code, 200, r.data)
        d = r.get_json()
        self.assertEqual((d['total'], d['unread']), (1, 1))
        self.assertEqual([i['id'] for i in d['items']], [n1])
        self.assertEqual(d['items'][0]['title'], '给A的')
        self.assertIs(d['items'][0]['is_read'], False)
        # 传别人的 user_id 参数也不看别人的
        r2 = self.client.get(f'/api/notices?user_id={b}', headers=ha)
        self.assertEqual([i['id'] for i in r2.get_json()['items']], [n1])

    def test_notices_bad_pagination_400_not_500(self):
        _, h = self._user()
        for q in ('page=abc', 'size=xyz', 'page=1.5', 'size='):
            r = self.client.get('/api/notices?' + q, headers=h)
            if q == 'size=':
                self.assertEqual(r.status_code, 200, q)  # 空值按默认
            else:
                self.assertEqual(r.status_code, 400, (q, r.data))
                self.assertIn('error', r.get_json())
        # size 小于 10 也真按 size 给（以前被抬到 10）
        a, ha = self._user()
        for i in range(3):
            self._notice(a, a, f'第{i}条')
        r = self.client.get('/api/notices?size=2&page=1', headers=ha)
        self.assertEqual(len(r.get_json()['items']), 2)
        r = self.client.get('/api/notices?size=2&page=2', headers=ha)
        self.assertEqual(len(r.get_json()['items']), 1)
        # 负数/超大钳制不 500
        r = self.client.get('/api/notices?page=-3&size=99999', headers=ha)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['page'], 1)

    def test_notices_dirty_extra_does_not_break(self):
        a, h = self._user()
        self._notice(a, a, extra='不是JSON的纯文本')
        self._notice(a, a, extra=json.dumps({'title': 123, 'content': {'x': 1}}))
        self._notice(a, a, extra=json.dumps(['列表']))
        r = self.client.get('/api/notices', headers=h)
        self.assertEqual(r.status_code, 200, r.data)
        for item in r.get_json()['items']:
            self.assertIsInstance(item['title'], str)
            self.assertIsInstance(item['content'], str)

    def test_notices_read_semantics(self):
        a, ha = self._user()
        b, _ = self._user()
        n1 = self._notice(a, b)
        n2 = self._notice(a, b)
        nb = self._notice(b, a)
        # ids 全非法：400 明说，绝不顺手全标已读
        r = self.client.post('/api/notices/read', json={'ids': ['abc', None]},
                             headers=ha)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(self._unread(a), 2)
        # ids 传字符串：400，不逐字拆 id
        r = self.client.post('/api/notices/read', json={'ids': str(n1)}, headers=ha)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(self._unread(a), 2)
        # body 非对象：400 不 500
        r = self.client.post('/api/notices/read', json=[n1], headers=ha)
        self.assertEqual(r.status_code, 400, r.data)
        # 指定 id 只标自己的那条，回实际更新数；别人的 id 标不动也不泄露
        r = self.client.post('/api/notices/read', json={'ids': [n1, nb, n1]},
                             headers=ha)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json().get('updated'), 1)
        self.assertEqual(self._unread(a), 1)
        self.assertEqual(self._unread(b), 1)
        # App 既有契约：ids=[] 与不传 body 都是全部标已读
        r = self.client.post('/api/notices/read', json={'ids': []}, headers=ha)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self._unread(a), 0)
        n3 = self._notice(a, b)
        r = self.client.post('/api/notices/read', headers=ha)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self._unread(a), 0)
        self.assertEqual(self._unread(b), 1)

    def test_notice_same_row_in_notification_center(self):
        # 与通知中心同源：同一行、is_read 同步，不各记一份
        a, ha = self._user()
        nid = self._notice(a, a, '同源通知')
        r = self.client.get('/api/notifications?types=admin_notice', headers=ha)
        self.assertIn(nid, [x['id'] for x in r.get_json()['list']])
        self.client.post('/api/notices/read', json={'ids': [nid]}, headers=ha)
        r = self.client.get('/api/notifications?types=admin_notice', headers=ha)
        row = [x for x in r.get_json()['list'] if x['id'] == nid][0]
        self.assertEqual(row['is_read'], 1)

    # ── /api/stats/compare ──
    def _doc(self, cur, uid, sfx, fmt='md', created=None, trashed=False):
        cur.execute("INSERT INTO docs (type,title,slug,content,user_id,visibility,"
                    "format,created_at,trashed_at) VALUES ('note','t',%s,'x',%s,"
                    "'private',%s,%s,%s)",
                    (f'nc-{sfx}-{secrets.token_hex(3)}', uid, fmt,
                     created, created if trashed else None))
        did = cur.lastrowid
        kind = {'md': 'note', 'pdf': 'paper'}.get(fmt, 'file')
        cur.execute("INSERT INTO resources (id,user_id,kind,type,slug,content,title,visibility,"
                    "created_at,trashed_at) VALUES (%s,%s,%s,'note',%s,'x','t','private',%s,%s)",
                    (did, uid, kind, f'nc-r-{did}', created, created if trashed else None))
        return did

    def test_compare_auth_isolation_and_counts(self):
        self.assertEqual(self.client.get('/api/stats/compare').status_code, 401)
        a, ha = self._user()
        b, _ = self._user()
        now_cn = datetime.now(CHINA)
        monday = (now_cn - timedelta(days=now_cn.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0)
        this_t = _utc_str(monday + timedelta(hours=1))
        # 本周时刻不能在未来：周一凌晨 1 点前用现在
        if monday + timedelta(hours=1) > now_cn:
            this_t = _utc_str(now_cn - timedelta(minutes=1))
        last_t = _utc_str(monday - timedelta(days=1))
        sfx = secrets.token_hex(3)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                d1 = self._doc(cur, a, sfx, created=this_t)
                self._doc(cur, a, sfx, created=last_t)
                # 别人的数据不进我的对比
                self._doc(cur, b, sfx, created=this_t)
                cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds,created_at) "
                            "VALUES (%s,%s,1800,%s)", (a, d1, this_t))
                cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds,created_at) "
                            "VALUES (%s,%s,600,%s)", (a, d1, last_t))
                cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds,created_at) "
                            "VALUES (%s,%s,3600,%s)", (b, d1, this_t))
                cur.execute("INSERT INTO review_schedule (user_id,doc_id,next_review_at,"
                            "last_reviewed_at) VALUES (%s,%s,%s,%s)",
                            (a, d1, this_t, this_t))
            conn.commit()
        finally:
            conn.close()
        for mode in (False, True):
            resource_read.USE_RESOURCES = mode
            try:
                r = self.client.get(f'/api/stats/compare?user_id={b}', headers=ha)
            finally:
                resource_read.USE_RESOURCES = False
            self.assertEqual(r.status_code, 200, r.data)
            d = r.get_json()
            self.assertEqual(d['this_week'], {'read_docs': 1, 'read_minutes': 30,
                                              'new_notes': 1, 'reviews_done': 1}, mode)
            self.assertEqual(d['last_week']['new_notes'], 1, mode)
            self.assertEqual(d['last_week']['read_minutes'], 10, mode)
            self.assertIs(d['has_compare'], True)
            self.assertEqual(d['week_start'], str(monday.date()))

    def test_compare_new_notes_excludes_trashed_and_future(self):
        a, ha = self._user()
        now_cn = datetime.now(CHINA)
        monday = (now_cn - timedelta(days=now_cn.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0)
        this_t = _utc_str(min(monday + timedelta(hours=1),
                              now_cn - timedelta(minutes=1))
                          if monday + timedelta(hours=1) > now_cn
                          else monday + timedelta(hours=1))
        future_cn = min(now_cn + timedelta(days=1),
                        monday + timedelta(days=6, hours=12))
        sfx = secrets.token_hex(3)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self._doc(cur, a, sfx, fmt='md', created=this_t)
                self._doc(cur, a, sfx, fmt='pdf', created=this_t)
                self._doc(cur, a, sfx, fmt='md', created=this_t, trashed=True)
                d_future = self._doc(cur, a, sfx, fmt='md',
                                     created=_utc_str(future_cn))
                cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds,created_at) "
                            "VALUES (%s,%s,3600,%s)",
                            (a, d_future, _utc_str(future_cn)))
            conn.commit()
        finally:
            conn.close()
        for mode in (False, True):
            resource_read.USE_RESOURCES = mode
            try:
                r = self.client.get('/api/stats/compare', headers=ha)
            finally:
                resource_read.USE_RESOURCES = False
            d = r.get_json()
            # md + pdf 两篇（与成就 writer 同口径）；回收站与未来行不算
            self.assertEqual(d['this_week']['new_notes'], 2, (mode, d))
            self.assertEqual(d['this_week']['read_minutes'], 0, (mode, d))
            self.assertIs(d['has_compare'], False)


if __name__ == '__main__':
    unittest.main()
