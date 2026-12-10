# -*- coding: utf-8 -*-
"""头像历史（编辑资料页「更换头像」弹层：自定义上传 + 历史头像）。

约定（本批定案）：
- user_avatars 表存历史：kind='url'（自定义上传图，value=/uploads/avatars/...）
  或 kind='preset'（预置插画，value=下标字符串）；去重、最近使用在前、上限 12。
- 设置头像的入口都写历史：POST /api/user/avatar（上传）、
  PUT /api/user/profile（avatar / avatar_index 变更）、
  POST /api/user/avatar/apply（应用历史/预置：preset 清掉自定义图、
  url 必须在本人历史里，否则 403）。
- GET /api/user/avatars 返回本人历史（带 current 标记）；
  GET /api/users/<uid> 本人看带 avatar_history，他人看不到。
- 还在历史里的旧自定义头像文件不许被释放删掉（换回去要能显示）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_avatar_history.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建
的测试数据；不要在生产库上跑。
"""
import base64
import io
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

_PNG_1PX = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8'
    'z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')


def _png_bytes(tag: int) -> bytes:
    # 同一张 1x1 PNG 尾部垫不同字节 → 内容哈希不同，后端按新文件存
    return _PNG_1PX + bytes([tag]) * (tag + 1)


class AvatarHistoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.disk_files = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM user_avatars WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM files WHERE owner_user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()
        for p in cls.disk_files:
            try:
                os.remove(p)
            except OSError:
                pass

    def _make_user(self, avatar_index=None):
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, avatar_index) "
                    "VALUES (%s, 'x', %s, %s)",
                    ('avh-' + suffix, '头像史' + suffix, avatar_index))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _avatars(self, headers):
        r = self.client.get('/api/user/avatars', headers=headers)
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()['avatars']

    def _upload(self, headers, tag):
        r = self.client.post(
            '/api/user/avatar',
            headers=headers,
            data={'avatar': (io.BytesIO(_png_bytes(tag)), 'a%d.png' % tag)},
            content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.data[:300])
        data = r.get_json()
        self.assertTrue(data.get('success'))
        path = data['avatar']
        disk = os.path.join(UPLOAD_FOLDER, path[len('/uploads/'):])
        self.disk_files.append(disk)
        return path

    def _profile(self, uid, headers):
        r = self.client.get('/api/users/%d' % uid, headers=headers)
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()

    # ── 初始状态与隐私 ──────────────────────────────────────

    def test_01_initial_empty_and_privacy(self):
        uid, h = self._make_user(avatar_index=1)
        _, h_other = self._make_user()
        self.assertEqual(self._avatars(h), [])
        mine = self._profile(uid, h)
        self.assertEqual(mine.get('avatar_history'), [])
        other = self._profile(uid, h_other)
        self.assertNotIn('avatar_history', other)

    # ── 上传写历史 ─────────────────────────────────────────

    def test_02_upload_records_history(self):
        uid, h = self._make_user()
        p1 = self._upload(h, 1)
        rows = self._avatars(h)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'url')
        self.assertEqual(rows[0]['value'], p1)
        self.assertTrue(rows[0]['current'])
        mine = self._profile(uid, h)
        self.assertEqual(mine['avatar'], p1)
        self.assertEqual(len(mine['avatar_history']), 1)
        self.assertEqual(mine['avatar_history'][0]['value'], p1)

    def test_03_second_upload_keeps_first(self):
        uid, h = self._make_user()
        p1 = self._upload(h, 1)
        disk1 = os.path.join(UPLOAD_FOLDER, p1[len('/uploads/'):])
        p2 = self._upload(h, 2)
        rows = self._avatars(h)
        self.assertEqual([r['value'] for r in rows], [p2, p1])
        self.assertTrue(rows[0]['current'])
        self.assertFalse(rows[1]['current'])
        # 旧头像还在历史里 → 文件不许被释放删掉
        self.assertTrue(os.path.exists(disk1), '历史头像文件被误删')

    # ── PUT 资料写历史 ─────────────────────────────────────

    def test_04_put_preset_records_history_dedup(self):
        uid, h = self._make_user()
        r = self.client.put('/api/user/profile', headers=h,
                            json={'avatar_index': 3})
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = self._avatars(h)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'preset')
        self.assertEqual(rows[0]['value'], '3')
        # 再选一次同一预置：不重复记
        self.client.put('/api/user/profile', headers=h,
                        json={'avatar_index': 3})
        rows = self._avatars(h)
        self.assertEqual(len(rows), 1)

    # ── 应用历史（apply） ──────────────────────────────────

    def test_05_apply_preset_clears_custom(self):
        uid, h = self._make_user()
        p1 = self._upload(h, 1)
        self.client.put('/api/user/profile', headers=h,
                        json={'avatar_index': 3})
        r = self.client.post('/api/user/avatar/apply', headers=h,
                             json={'kind': 'preset', 'value': '3'})
        self.assertEqual(r.status_code, 200, r.data[:300])
        mine = self._profile(uid, h)
        self.assertFalse(mine['avatar'])
        self.assertEqual(mine['avatar_index'], 3)
        rows = self._avatars(h)
        self.assertEqual(rows[0]['kind'], 'preset')
        self.assertTrue(rows[0]['current'])
        url_rows = [x for x in rows if x['kind'] == 'url']
        self.assertEqual([x['value'] for x in url_rows], [p1])
        self.assertFalse(url_rows[0]['current'])

    def test_06_apply_url_restores_and_moves_front(self):
        uid, h = self._make_user()
        p1 = self._upload(h, 1)
        p2 = self._upload(h, 2)
        r = self.client.post('/api/user/avatar/apply', headers=h,
                             json={'kind': 'url', 'value': p1})
        self.assertEqual(r.status_code, 200, r.data[:300])
        mine = self._profile(uid, h)
        self.assertEqual(mine['avatar'], p1)
        rows = self._avatars(h)
        self.assertEqual([x['value'] for x in rows], [p1, p2])
        self.assertTrue(rows[0]['current'])

    def test_07_apply_foreign_url_forbidden(self):
        uid, h = self._make_user()
        _, h_other = self._make_user()
        p1 = self._upload(h, 1)
        r = self.client.post('/api/user/avatar/apply', headers=h_other,
                             json={'kind': 'url', 'value': p1})
        self.assertEqual(r.status_code, 403, r.data[:300])
        r = self.client.post('/api/user/avatar/apply', headers=h,
                             json={'kind': 'url',
                                   'value': '/uploads/avatars/nope.jpg'})
        self.assertEqual(r.status_code, 403, r.data[:300])

    def test_08_apply_bad_preset_rejected(self):
        _, h = self._make_user()
        for bad in ('9', '-1', 'x'):
            r = self.client.post('/api/user/avatar/apply', headers=h,
                                 json={'kind': 'preset', 'value': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data[:300]))

    # ── 上限与顺序 ─────────────────────────────────────────

    def test_09_cap_12_recent_first_no_dup(self):
        uid, h = self._make_user()
        for i in range(6):
            self.client.put('/api/user/profile', headers=h,
                            json={'avatar_index': i})
        paths = [self._upload(h, 10 + i) for i in range(7)]
        rows = self._avatars(h)
        self.assertEqual(len(rows), 12)
        # 最近用的在最前：最后上传的那张
        self.assertEqual(rows[0]['value'], paths[-1])
        # 最早记的预置 0 已被挤掉
        keys = [(r['kind'], r['value']) for r in rows]
        self.assertNotIn(('preset', '0'), keys)
        self.assertEqual(len(set(keys)), 12)
        # 重新应用已有的条目：只挪到最前，不新增、不超限
        target = rows[5]
        r = self.client.post('/api/user/avatar/apply', headers=h,
                             json={'kind': target['kind'],
                                   'value': target['value']})
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = self._avatars(h)
        self.assertEqual(len(rows), 12)
        self.assertEqual((rows[0]['kind'], rows[0]['value']),
                         (target['kind'], target['value']))


    # ── 删除历史（DELETE /api/user/avatar/history） ──────

    def _delete_history(self, headers, kind, value):
        return self.client.delete('/api/user/avatar/history', headers=headers,
                                  json={'kind': kind, 'value': value})

    def _file_ref_count(self, path):
        rel = path[len('/uploads/'):]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT ref_count FROM files WHERE storage_path=%s",
                            (rel,))
                row = cur.fetchone()
                return None if row is None else row['ref_count']
        finally:
            conn.close()

    def test_10_delete_url_entry_not_current(self):
        uid, h = self._make_user()
        p1 = self._upload(h, 1)
        p2 = self._upload(h, 2)
        ref1_before = self._file_ref_count(p1)
        ref2_before = self._file_ref_count(p2)
        r = self._delete_history(h, 'url', p1)
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = self._avatars(h)
        self.assertEqual([x['value'] for x in rows], [p2])
        # 当前头像不受影响
        mine = self._profile(uid, h)
        self.assertEqual(mine['avatar'], p2)
        # 被删的不是当前头像 → 文件引用释放一次（同内容跨用例去重，
        # ref_count 是累计值，只断言相对变化）
        self.assertEqual(self._file_ref_count(p1), ref1_before - 1)
        self.assertEqual(self._file_ref_count(p2), ref2_before)

    def test_11_delete_current_url_entry_keeps_avatar(self):
        uid, h = self._make_user()
        p1 = self._upload(h, 1)
        ref_before = self._file_ref_count(p1)
        r = self._delete_history(h, 'url', p1)
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(self._avatars(h), [])
        # 历史里没了，但当前头像照常生效、文件引用不释放
        mine = self._profile(uid, h)
        self.assertEqual(mine['avatar'], p1)
        self.assertEqual(self._file_ref_count(p1), ref_before)

    def test_12_delete_preset_entry_keeps_avatar_index(self):
        uid, h = self._make_user()
        self.client.put('/api/user/profile', headers=h,
                        json={'avatar_index': 3})
        self.assertEqual(len(self._avatars(h)), 1)
        r = self._delete_history(h, 'preset', '3')
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(self._avatars(h), [])
        mine = self._profile(uid, h)
        self.assertEqual(mine['avatar_index'], 3)

    def test_13_delete_missing_and_foreign(self):
        uid, h = self._make_user()
        _, h_other = self._make_user()
        p1 = self._upload(h, 1)
        # 不存在的条目 → 404
        r = self._delete_history(h, 'url', '/uploads/avatars/nope.jpg')
        self.assertEqual(r.status_code, 404, r.data[:300])
        # 别人的 token 删我的条目 → 404（按 user_id 圈定，当作不存在）
        r = self._delete_history(h_other, 'url', p1)
        self.assertEqual(r.status_code, 404, r.data[:300])
        self.assertEqual(len(self._avatars(h)), 1)
        # 没登录 → 401
        r = self.client.delete('/api/user/avatar/history',
                               json={'kind': 'url', 'value': p1})
        self.assertEqual(r.status_code, 401, r.data[:300])

    def test_14_delete_bad_request(self):
        _, h = self._make_user()
        for payload in ({'kind': 'xxx', 'value': '1'},
                        {'kind': 'url', 'value': ''},
                        {'kind': '', 'value': '1'}):
            r = self.client.delete('/api/user/avatar/history', headers=h,
                                   json=payload)
            self.assertEqual(r.status_code, 400, (payload, r.data[:300]))


if __name__ == '__main__':
    unittest.main()
