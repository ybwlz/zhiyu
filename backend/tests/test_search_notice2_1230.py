# -*- coding: utf-8 -*-
"""搜索/通知二走后端（2026-12-30）：
① 导入完成/失败通知归「更新动态」类：unread_by_category 六类求和
   =全部未读，types 筛选能筛到（此前只在全部里露头、分类徽标对不上）。
② 标签搜索篇数不数合集章节：点标签进公开笔记搜索章节不散列，
   篇数若含章节会写「29 篇」点开 0 篇（与热门词口径一致）。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_search_notice2_1230.py -v
"""
import os, secrets, sys, unittest, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

TAG = 'sn2' + secrets.token_hex(3)


class SearchNotice2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client()
        cls.uids, cls.doc_ids, cls.series_ids, cls.tag_ids = [], [], [], []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s,'x',%s)",
                            (TAG + '-a', TAG))
                cls.uid = cur.lastrowid; cls.uids.append(cls.uid)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                            (tok, cls.uid))
                cls.h = {'Authorization': 'Bearer ' + tok}
                for t in ('import_done', 'import_failed', 'like'):
                    cur.execute("INSERT INTO notifications (user_id, actor_id, type, extra) VALUES (%s,0,%s,'{}')",
                                (cls.uid, t))
                def doc(title):
                    sfx = secrets.token_hex(6)
                    cur.execute("INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) "
                                "VALUES ('笔记',%s,%s,%s,'正文',%s,'public')",
                                (title, TAG + '-' + sfx, 't' + sfx, cls.uid))
                    did = cur.lastrowid; cls.doc_ids.append(did); return did
                chap = doc(TAG + '章节'); loose = doc(TAG + '散篇')
                cur.execute("INSERT INTO note_series (user_id,title,description) VALUES (%s,%s,'整本')",
                            (cls.uid, TAG + '合集'))
                cls.sid = cur.lastrowid; cls.series_ids.append(cls.sid)
                cur.execute("INSERT INTO note_series_items (series_id,doc_id,sort_order) VALUES (%s,%s,0)",
                            (cls.sid, chap))
                cur.execute("INSERT INTO tags (name, user_id) VALUES (%s,%s)", (TAG + '标', cls.uid))
                cls.tag_id = cur.lastrowid; cls.tag_ids.append(cls.tag_id)
                for did in (chap, loose):
                    cur.execute("INSERT INTO note_tags (note_id,tag_id) VALUES (%s,%s)", (did, cls.tag_id))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM notifications WHERE user_id=%s", (cls.uid,))
                for sid in cls.series_ids:
                    cur.execute("DELETE FROM note_series_items WHERE series_id=%s", (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                if cls.tag_ids:
                    ph = ','.join(['%s'] * len(cls.tag_ids))
                    cur.execute(f"DELETE FROM note_tags WHERE tag_id IN ({ph})", cls.tag_ids)
                    cur.execute(f"DELETE FROM tags WHERE id IN ({ph})", cls.tag_ids)
                if cls.doc_ids:
                    ph = ','.join(['%s'] * len(cls.doc_ids))
                    cur.execute(f"DELETE FROM resources WHERE id IN ({ph})", cls.doc_ids)
                    cur.execute(f"DELETE FROM docs WHERE id IN ({ph})", cls.doc_ids)
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def test_import_notices_in_updates_category(self):
        r = self.client.get('/api/notifications?types=series_update,doc_update,doc_cited,digest,import_done,import_failed',
                            headers=self.h)
        self.assertEqual(r.status_code, 200, r.data[:200])
        d = r.get_json()
        types = [x['type'] for x in d['list']]
        self.assertIn('import_done', types)
        self.assertIn('import_failed', types)
        self.assertEqual(d['unread_by_category']['updates'], 2, '导入两条归更新动态')
        self.assertEqual(sum(d['unread_by_category'].values()), 3, '六类求和=全部未读不双计不漏计')

    def test_tag_count_excludes_chapters(self):
        r = self.client.get('/api/search/tags?q=' + urllib.parse.quote(TAG + '标'))
        self.assertEqual(r.status_code, 200, r.data[:200])
        items = r.get_json()['items']
        mine = [x for x in items if x['name'] == TAG + '标']
        self.assertTrue(mine, '标签搜得到')
        self.assertEqual(mine[0]['count'], 1, '篇数只数散篇，章节整本走合集入口')


if __name__ == '__main__':
    unittest.main()
