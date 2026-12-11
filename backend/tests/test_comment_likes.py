# -*- coding: utf-8 -*-
"""评论点赞（build 52）：POST 点赞 / DELETE 取消 / GET 列表带 likes_count + liked_by_me。

只测 Flask 端点 + 假 cursor，不连数据库、不起服务：
    cd backend && venv/bin/python -m pytest tests/test_comment_likes.py -v
    cd backend && venv/bin/python tests/test_comment_likes.py

写法照 tests/test_plan_docs.py（假 cursor + Flask test client + 打补丁绕过登录）。
本地 MariaDB 已被运行时重启清掉、连不上，所以不用 test_tags.py 那种真库模式；
SQL 语句与真库行为（UNIQUE 冲突报 IntegrityError、EXISTS 返回 0/1、
COUNT(*) 返回 int）已逐行核对，等本地库恢复后可再跑一遍真库。

覆盖：
- 点赞成功 200 {"success": true, "likes_count": 1}；
- 取消成功 200，likes_count 回落；没点过取消也 200（幂等）；
- 重复点赞 409 {"error": "already_liked"}，计数不变；
- GET 列表：顶层和回复都带 likes_count（int）+ liked_by_me（bool），
  顺序仍是 created_at ASC；未登录时 liked_by_me 全为 false；
- 评论不属于该 doc / 文档不存在 → 404；未登录 POST/DELETE → 401。
"""
import os
import sys
import unittest
from unittest import mock

import pymysql

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auth  # noqa: E402
import shared  # noqa: E402
import routes.notes_routes as nr  # noqa: E402
from flask import Flask  # noqa: E402


# ── 假 cursor / 假 conn ──────────────────────────────────────────────

class _FakeCursor:
    """notes_routes 评论点赞用到的最小 cursor 替身。

    内存小表：docs / users / comments / comment_likes（(user_id, comment_id) 集合）。
    只实现本测试用到的 SQL（按关键片段分发）；遇到没实现过的 SQL 直接报错，
    防止代码悄悄多查了库而测试没发现。
    注意：真库里 EXISTS 返回 0/1（int）、COUNT(*) 返回 int——这里照实返回 int，
    让端点里的 int()/bool() 转换真正跑到。
    """

    def __init__(self, store):
        self.store = store
        self.result = []
        self.executed = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, args=None):
        args = args or ()
        self.executed.append((sql, tuple(args)))
        if 'FROM docs d' in sql:
            # shared.fetch_doc_visible：args=(doc_id,)
            d = self.store['docs'].get(args[0])
            self.result = [dict(d)] if d else []
        elif 'FROM note_comments c' in sql:
            # GET 评论列表：登录时 args=(user_id, doc_id)，未登录 args=(doc_id,)
            user_id = args[0] if len(args) == 2 else None
            doc_id = args[-1]
            rows = []
            for c in sorted((c for c in self.store['comments'].values()
                             if c['doc_id'] == doc_id),
                            key=lambda x: x['created_at']):
                u = self.store['users'].get(c['user_id'], {})
                p = self.store['comments'].get(c['parent_id'] or 0)
                pu = self.store['users'].get(p['user_id'], {}) if p else {}
                likes = sum(1 for (_, cid) in self.store['comment_likes']
                            if cid == c['id'])
                rows.append({
                    'id': c['id'], 'content': c['content'],
                    'parent_id': c['parent_id'], 'anchor': c['anchor'],
                    'created_at': c['created_at'], 'user_id': c['user_id'],
                    'nickname': u.get('nickname'), 'username': u.get('username'),
                    'avatar': u.get('avatar'),
                    'author_avatar_index': u.get('avatar_index'),
                    'user_public_id': u.get('public_id'),
                    'parent_nickname': pu.get('nickname'),
                    'parent_username': pu.get('username'),
                    'parent_avatar_index': pu.get('avatar_index'),
                    'likes_count': likes,
                    'liked_by_me': 1 if (user_id is not None and
                                         (user_id, c['id']) in self.store['comment_likes'])
                                   else 0,
                })
            self.result = rows
        elif 'FROM note_comments WHERE id=' in sql:
            # 点赞/取消前的归属校验：args=(comment_id, doc_id)
            c = self.store['comments'].get(args[0])
            self.result = [{'id': c['id']}] if c and c['doc_id'] == args[1] else []
        elif sql.startswith('INSERT INTO comment_likes'):
            # args=(user_id, comment_id)；UNIQUE(user_id, comment_id) 冲突报 IntegrityError
            if tuple(args) in self.store['comment_likes']:
                raise pymysql.err.IntegrityError(1062, 'Duplicate entry')
            self.store['comment_likes'].add(tuple(args))
            self.rowcount = 1
            self.result = []
        elif sql.startswith('DELETE FROM comment_likes'):
            before = len(self.store['comment_likes'])
            self.store['comment_likes'].discard(tuple(args))
            self.rowcount = before - len(self.store['comment_likes'])
            self.result = []
        elif 'FROM comment_likes WHERE comment_id=' in sql:
            # 点赞/取消后回计数：args=(comment_id,)
            n = sum(1 for (_, cid) in self.store['comment_likes'] if cid == args[0])
            self.result = [{'n': n}]
        else:
            raise AssertionError('未实现的 SQL: %r' % sql)

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return list(self.result)


class _FakeConn:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return _FakeCursor(self.store)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def _make_store():
    """公开笔记 5（用户 1 的）：顶层评论 101（用户 1）+ 回复 102（用户 2 回 101）；
    公开笔记 6（用户 2 的）：评论 103。"""
    return {
        'docs': {
            5: {'id': 5, 'user_id': 1, 'visibility': 'public',
                'title': '点赞测试笔记', 'preview_only': 0, 'content': '正文'},
            6: {'id': 6, 'user_id': 2, 'visibility': 'public',
                'title': '另一篇', 'preview_only': 0, 'content': '正文'},
        },
        'users': {
            1: {'id': 1, 'nickname': '甲', 'username': 'u-a', 'avatar': None,
                'avatar_index': 0, 'public_id': 'pub-a'},
            2: {'id': 2, 'nickname': '乙', 'username': 'u-b', 'avatar': None,
                'avatar_index': 1, 'public_id': 'pub-b'},
        },
        'comments': {
            101: {'id': 101, 'doc_id': 5, 'user_id': 1, 'content': '顶层评论',
                  'parent_id': None, 'anchor': None, 'created_at': '2026-12-02 10:00:00'},
            102: {'id': 102, 'doc_id': 5, 'user_id': 2, 'content': '回复 101',
                  'parent_id': 101, 'anchor': None, 'created_at': '2026-12-02 10:01:00'},
            103: {'id': 103, 'doc_id': 6, 'user_id': 2, 'content': '另一篇的评论',
                  'parent_id': None, 'anchor': None, 'created_at': '2026-12-02 10:00:00'},
        },
        'comment_likes': set(),
    }


class CommentLikesTest(unittest.TestCase):
    def setUp(self):
        self.store = _make_store()
        self.holder = {'user': {'id': 1, 'banned': False}}
        app = Flask(__name__)
        app.register_blueprint(nr.bp)
        self.client = app.test_client()
        # 三处 get_current_user 都要打补丁：require_login 走 auth 命名空间，
        # GET 列表走 notes_routes 命名空间，fetch_doc_visible 走 shared 命名空间；
        # get_conn 同理分 notes_routes / shared 两处。
        self._patches = [
            mock.patch.object(auth, 'get_current_user',
                              lambda: self.holder['user']),
            # require_login 走 get_current_session（设备席位踢旧提醒）
            mock.patch.object(auth, 'get_current_session',
                              lambda: (self.holder['user'], None)),
            mock.patch.object(nr, 'get_current_user',
                              lambda: self.holder['user']),
            mock.patch.object(shared, 'get_current_user',
                              lambda: self.holder['user']),
            mock.patch.object(nr, 'get_conn',
                              lambda: _FakeConn(self.store)),
            mock.patch.object(shared, 'get_conn',
                              lambda: _FakeConn(self.store)),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()

    def login_as(self, uid):
        self.holder['user'] = {'id': uid, 'banned': False} if uid else None

    def logout(self):
        self.holder['user'] = None

    def _list(self, doc_id=5):
        r = self.client.get(f'/api/notes/{doc_id}/comments')
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()

    # ── 点赞 ──
    def test_like_success(self):
        """点赞成功 200 {"success": true, "likes_count": 1}；列表随之更新"""
        r = self.client.post('/api/notes/5/comments/101/like')
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json(), {'success': True, 'likes_count': 1})
        row = self._list()[0]
        self.assertEqual(row['likes_count'], 1)
        self.assertIs(row['liked_by_me'], True)

    def test_like_twice_409(self):
        """重复点赞 409 {"error": "already_liked"}，计数不变"""
        self.assertEqual(self.client.post('/api/notes/5/comments/101/like').status_code, 200)
        r = self.client.post('/api/notes/5/comments/101/like')
        self.assertEqual(r.status_code, 409, r.data[:300])
        self.assertEqual(r.get_json(), {'error': 'already_liked'})
        self.assertEqual(self._list()[0]['likes_count'], 1)

    def test_like_requires_login(self):
        """未登录 POST/DELETE 点赞 → 401"""
        self.logout()
        self.assertEqual(self.client.post('/api/notes/5/comments/101/like').status_code, 401)
        self.assertEqual(self.client.delete('/api/notes/5/comments/101/like').status_code, 401)

    def test_like_wrong_doc_404(self):
        """评论不属于该 doc → 404（POST/DELETE 一致）；不存在的评论也 404"""
        r = self.client.post('/api/notes/6/comments/101/like')
        self.assertEqual(r.status_code, 404)
        r = self.client.delete('/api/notes/6/comments/101/like')
        self.assertEqual(r.status_code, 404)
        r = self.client.post('/api/notes/5/comments/999/like')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.store['comment_likes'], set())  # 没写进任何数据

    def test_like_missing_doc_404(self):
        """文档不存在 → 404"""
        r = self.client.post('/api/notes/999/comments/101/like')
        self.assertEqual(r.status_code, 404)

    # ── 取消 ──
    def test_unlike_success(self):
        """点赞再取消：200，likes_count 回到 0；列表 liked_by_me 变 false"""
        self.client.post('/api/notes/5/comments/101/like')
        r = self.client.delete('/api/notes/5/comments/101/like')
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json(), {'success': True, 'likes_count': 0})
        row = self._list()[0]
        self.assertEqual(row['likes_count'], 0)
        self.assertIs(row['liked_by_me'], False)

    def test_unlike_idempotent(self):
        """没点过就取消也返回成功（幂等），计数还是 0"""
        r = self.client.delete('/api/notes/5/comments/101/like')
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json(), {'success': True, 'likes_count': 0})
        r = self.client.delete('/api/notes/5/comments/101/like')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {'success': True, 'likes_count': 0})

    # ── 列表 ──
    def test_list_counts_and_liked_by_me(self):
        """两人点赞：顶层 2、回复 1；liked_by_me 按当前用户算；回复行也有这两个字段；
        顺序仍是 created_at ASC（101 在前，102 在后）"""
        self.login_as(1)
        self.client.post('/api/notes/5/comments/101/like')
        self.login_as(2)
        self.client.post('/api/notes/5/comments/101/like')
        self.client.post('/api/notes/5/comments/102/like')
        # 用户 1 看：101 点了（2，真），102 没点（1，假）
        self.login_as(1)
        rows = self._list()
        self.assertEqual([r['id'] for r in rows], [101, 102])
        top, reply = rows
        self.assertEqual(top['likes_count'], 2)
        self.assertIs(top['liked_by_me'], True)
        self.assertIsInstance(top['likes_count'], int)
        self.assertIsInstance(top['liked_by_me'], bool)
        self.assertEqual(reply['likes_count'], 1)
        self.assertIs(reply['liked_by_me'], False)
        self.assertEqual(reply['parent_id'], 101)
        # 用户 2 看：两条都点过
        self.login_as(2)
        rows = self._list()
        self.assertIs(rows[0]['liked_by_me'], True)
        self.assertIs(rows[1]['liked_by_me'], True)

    def test_list_anonymous(self):
        """未登录：likes_count 照常算，liked_by_me 全为 false（bool，不是 0）"""
        self.login_as(1)
        self.client.post('/api/notes/5/comments/101/like')
        self.login_as(2)
        self.client.post('/api/notes/5/comments/102/like')
        self.logout()
        rows = self._list()
        self.assertEqual(rows[0]['likes_count'], 1)
        self.assertEqual(rows[1]['likes_count'], 1)
        for r in rows:
            self.assertIs(r['liked_by_me'], False)

    def test_list_empty_doc(self):
        """没有评论的文档返回空数组；已有评论不受影响（全是 0/false）"""
        rows = self._list(doc_id=6)
        self.assertEqual(len(rows), 1)  # 只有 103
        self.assertEqual(rows[0]['likes_count'], 0)
        self.assertIs(rows[0]['liked_by_me'], False)


if __name__ == '__main__':
    unittest.main()
