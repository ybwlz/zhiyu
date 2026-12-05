# -*- coding: utf-8 -*-
"""v2.4 编辑器 + 手写（后端）：note_inks 建表 / 墨迹增删改查 / 非作者 403 /
超大 strokes 400 / 公开笔记可见性 / note_annotations 新锚定字段存取。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_inks.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '墨迹甲')", ('ink-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '墨迹乙')", ('ink-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '墨迹测试私密笔记', %s, %s, '# 私\\n正文。', %s, 'private')",
                ('ink-doc-priv-' + suffix, secrets.token_hex(8), uid_a))
            doc_priv = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '墨迹测试公开笔记', %s, %s, '# 公\\n正文。', %s, 'public')",
                ('ink-doc-pub-' + suffix, secrets.token_hex(8), uid_a))
            doc_pub = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {
        'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b,
        'tok_a': tok_a, 'tok_b': tok_b,
        'doc_priv': doc_priv, 'doc_pub': doc_pub,
    }


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for doc_id in (seed['doc_priv'], seed['doc_pub']):
                cur.execute("DELETE FROM note_inks WHERE note_id=%s", (doc_id,))
                cur.execute("DELETE FROM note_annotations WHERE doc_id=%s", (doc_id,))
                cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


def _strokes(n=1, point_len=3):
    return [{'points': [[float(i), float(i), 0.5] for i in range(point_len)],
             'color': '#000000', 'width': 2.0, 'tool': 'pen'} for _ in range(n)]


class InksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()  # 建 note_inks 表 + note_annotations 新列（幂等）
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    # ── 建表 ──
    def test_tables_and_columns_exist(self):
        """note_inks 表 + note_annotations 5 个新列都存在"""
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.TABLES "
                            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='note_inks'")
                self.assertEqual(cur.fetchone()['c'], 1)
                cur.execute("SELECT COLUMN_NAME AS n FROM INFORMATION_SCHEMA.COLUMNS "
                            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='note_annotations' "
                            "AND COLUMN_NAME IN ('anchor_block_id','anchor_start','anchor_end','ann_type','ann_data')")
                self.assertEqual({r['n'] for r in cur.fetchall()},
                                 {'anchor_block_id', 'anchor_start', 'anchor_end', 'ann_type', 'ann_data'})
                cur.execute("SELECT COLUMN_NAME AS n FROM INFORMATION_SCHEMA.COLUMNS "
                            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='note_inks'")
                self.assertEqual({r['n'] for r in cur.fetchall()},
                                 {'id', 'note_id', 'user_id', 'block_id', 'strokes', 'color',
                                  'width', 'order_idx', 'created_at', 'updated_at'})
        finally:
            conn.close()

    # ── 增删改查 ──
    def test_ink_crud(self):
        """新建 → 列表取回 → PUT 改 strokes/order/color/width → DELETE 后列表为空"""
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-crud', 'strokes': _strokes(2),
                                   'color': '#ff0000', 'width': 3.5, 'order_idx': 1},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        ink_id = r.get_json()['id']
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/inks",
                               headers=self.h_a).get_json()
        row = next(x for x in rows if x['id'] == ink_id)
        self.assertEqual(row['block_id'], 'blk-crud')
        self.assertEqual(row['color'], '#ff0000')
        self.assertAlmostEqual(row['width'], 3.5)
        self.assertEqual(row['order_idx'], 1)
        self.assertEqual(len(row['strokes']), 2)
        self.assertEqual(row['strokes'][0]['tool'], 'pen')
        # PUT
        r = self.client.put(f'/api/inks/{ink_id}',
                            json={'strokes': _strokes(1), 'order_idx': 5,
                                  'color': '#00ff00', 'width': 1.0}, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/inks",
                               headers=self.h_a).get_json()
        row = next(x for x in rows if x['id'] == ink_id)
        self.assertEqual(len(row['strokes']), 1)
        self.assertEqual(row['order_idx'], 5)
        self.assertEqual(row['color'], '#00ff00')
        # DELETE
        r = self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)
        self.assertEqual(r.status_code, 200)
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/inks",
                               headers=self.h_a).get_json()
        self.assertFalse(any(x['id'] == ink_id for x in rows))
        # 再删一次 404
        r = self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)
        self.assertEqual(r.status_code, 404)

    def test_ink_duplicate_block_409(self):
        """同一笔记同一 block_id 建两次，第二次 409"""
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-dup', 'strokes': _strokes(1)},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 200)
        ink_id = r.get_json()['id']
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-dup', 'strokes': _strokes(1)},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()['error'], 'block_exists')
        self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)

    def test_ink_order(self):
        """列表按 order_idx 升序"""
        ids = []
        for i, blk in enumerate(('blk-o2', 'blk-o0', 'blk-o1')):
            r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                                 json={'block_id': blk, 'strokes': _strokes(1),
                                       'order_idx': (2, 0, 1)[i]}, headers=self.h_a)
            ids.append(r.get_json()['id'])
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/inks",
                               headers=self.h_a).get_json()
        got = [x['block_id'] for x in rows if x['block_id'].startswith('blk-o')]
        self.assertEqual(got, ['blk-o0', 'blk-o1', 'blk-o2'])
        for ink_id in ids:
            self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)

    # ── 权限 ──
    def test_ink_non_author_403(self):
        """非作者写私密笔记报 403；改/删别人的墨迹 404"""
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-403', 'strokes': _strokes(1)},
                             headers=self.h_b)
        self.assertEqual(r.status_code, 403)
        # 作者先建一个，乙改/删
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-403b', 'strokes': _strokes(1)},
                             headers=self.h_a)
        ink_id = r.get_json()['id']
        r = self.client.put(f'/api/inks/{ink_id}', json={'order_idx': 9}, headers=self.h_b)
        self.assertEqual(r.status_code, 404)
        r = self.client.delete(f'/api/inks/{ink_id}', headers=self.h_b)
        self.assertEqual(r.status_code, 404)
        self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)

    def test_ink_requires_login(self):
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-nologin', 'strokes': _strokes(1)})
        self.assertEqual(r.status_code, 401)
        r = self.client.get(f"/api/notes/{self.seed['doc_priv']}/inks")
        self.assertEqual(r.status_code, 401)

    def test_ink_private_visible_only_to_owner(self):
        """私密笔记：别人 GET 只能看到自己的（为空），作者能看到"""
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-priv', 'strokes': _strokes(1)},
                             headers=self.h_a)
        ink_id = r.get_json()['id']
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/inks",
                               headers=self.h_b).get_json()
        self.assertFalse(any(x['id'] == ink_id for x in rows))
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/inks",
                               headers=self.h_a).get_json()
        self.assertTrue(any(x['id'] == ink_id for x in rows))
        self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)

    def test_ink_public_visible_to_all(self):
        """公开笔记：未登录也能看到作者的墨迹"""
        r = self.client.post(f"/api/notes/{self.seed['doc_pub']}/inks",
                             json={'block_id': 'blk-pub', 'strokes': _strokes(1)},
                             headers=self.h_a)
        ink_id = r.get_json()['id']
        rows = self.client.get(f"/api/notes/{self.seed['doc_pub']}/inks").get_json()
        self.assertTrue(any(x['id'] == ink_id for x in rows))
        self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)

    def test_ink_not_found(self):
        r = self.client.get('/api/notes/999999999/inks', headers=self.h_a)
        self.assertEqual(r.status_code, 404)
        r = self.client.post('/api/notes/999999999/inks',
                             json={'block_id': 'x', 'strokes': _strokes(1)}, headers=self.h_a)
        self.assertEqual(r.status_code, 404)

    # ── 大小限制 ──
    def test_ink_oversize_400(self):
        """strokes 超 200 条报 400；JSON 超 200KB 报 400；边界 200 条通过"""
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-big1', 'strokes': _strokes(201)},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-big2',
                                   'strokes': [{'points': [[0, 0, 0.5]] * 50000,
                                                'color': '#000', 'width': 1, 'tool': 'pen'}]},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-ok200', 'strokes': _strokes(200)},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.client.delete(f"/api/inks/{r.get_json()['id']}", headers=self.h_a)
        # PUT 超大也 400
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/inks",
                             json={'block_id': 'blk-put', 'strokes': _strokes(1)},
                             headers=self.h_a)
        ink_id = r.get_json()['id']
        r = self.client.put(f'/api/inks/{ink_id}', json={'strokes': _strokes(201)},
                            headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)

    # ── note_annotations 新锚定字段 ──
    def test_annotation_anchor_fields_roundtrip(self):
        """POST 批注带锚定字段 → GET 取回一致；PUT 改锚定字段 → 取回一致；
        不传锚定字段时旧行为不变（新字段为 NULL）"""
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/annotations",
                             json={'kind': 'note', 'para_idx': 3, 'sel_text': '选中文字',
                                   'note_text': '页边注', 'ann_type': 'margin-note',
                                   'anchor_block_id': 'blk-123', 'anchor_start': 5,
                                   'anchor_end': 12, 'ann_data': {'color': '#ffff00'}},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        aid = r.get_json()['id']
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/annotations",
                               headers=self.h_a).get_json()
        row = next(x for x in rows if x['id'] == aid)
        self.assertEqual(row['ann_type'], 'margin-note')
        self.assertEqual(row['anchor_block_id'], 'blk-123')
        self.assertEqual(row['anchor_start'], 5)
        self.assertEqual(row['anchor_end'], 12)
        self.assertEqual(row['ann_data'], {'color': '#ffff00'})
        # 旧字段不受影响
        self.assertEqual(row['kind'], 'note')
        self.assertEqual(row['note_text'], '页边注')
        # PUT 改锚定
        r = self.client.put(f'/api/annotations/{aid}',
                            json={'ann_type': 'highlight', 'anchor_start': 7,
                                  'anchor_end': 9, 'ann_data': {'color': '#00ff00'}},
                            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/annotations",
                               headers=self.h_a).get_json()
        row = next(x for x in rows if x['id'] == aid)
        self.assertEqual(row['ann_type'], 'highlight')
        self.assertEqual(row['anchor_start'], 7)
        self.assertEqual(row['anchor_end'], 9)
        self.assertEqual(row['ann_data'], {'color': '#00ff00'})
        self.assertEqual(row['anchor_block_id'], 'blk-123')  # 没传的不动
        # doodle 批注也能带锚定
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/annotations",
                             json={'strokes': _strokes(1), 'canvas_w': 100, 'canvas_h': 100,
                                   'ann_type': 'ink', 'anchor_block_id': 'blk-9'},
                             headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        aid2 = r.get_json()['id']
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/annotations",
                               headers=self.h_a).get_json()
        row2 = next(x for x in rows if x['id'] == aid2)
        self.assertEqual(row2['ann_type'], 'ink')
        self.assertEqual(row2['anchor_block_id'], 'blk-9')
        # 不传锚定字段：新字段全为 NULL
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/annotations",
                             json={'kind': 'note', 'note_text': '老式批注'},
                             headers=self.h_a)
        aid3 = r.get_json()['id']
        rows = self.client.get(f"/api/notes/{self.seed['doc_priv']}/annotations",
                               headers=self.h_a).get_json()
        row3 = next(x for x in rows if x['id'] == aid3)
        self.assertIsNone(row3['ann_type'])
        self.assertIsNone(row3['anchor_block_id'])
        self.assertIsNone(row3['anchor_start'])
        self.assertIsNone(row3['anchor_end'])
        self.assertIsNone(row3['ann_data'])
        self.client.delete(f'/api/annotations/{aid}', headers=self.h_a)
        self.client.delete(f'/api/annotations/{aid2}', headers=self.h_a)
        self.client.delete(f'/api/annotations/{aid3}', headers=self.h_a)


if __name__ == '__main__':
    unittest.main()
