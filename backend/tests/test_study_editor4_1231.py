# -*- coding: utf-8 -*-
"""网页书房/编辑器四走后端守卫（2026-12-31）：
①修改稿/草稿箱存分类+可见性（列、读写、返回）
②整包导入重试带 series_id 补进原合集，不新建第二本
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def read(p):
    return (ROOT / p).read_text(encoding='utf-8')


class DraftMetaTest(unittest.TestCase):
    def test_columns_in_db_and_migration(self):
        db = read('backend/db.py')
        self.assertIn('("type", "VARCHAR(100) NULL")', db)
        self.assertIn('ALTER TABLE note_drafts ADD COLUMN visibility', db)
        mig = read('backend/migrations/20261231_draft_meta.sql')
        self.assertIn('doc_drafts ADD COLUMN visibility', mig)
        self.assertIn('note_drafts ADD COLUMN visibility', mig)

    def test_doc_draft_roundtrip(self):
        src = read('backend/routes/docs_routes.py')
        self.assertIn('SELECT content, title, base_version, cover, type, visibility', src)
        self.assertIn("UPDATE doc_drafts SET visibility=%s", src)
        self.assertIn("UPDATE doc_drafts SET type=%s", src)

    def test_note_draft_roundtrip(self):
        src = read('backend/routes/draft_routes.py')
        self.assertIn("'visibility': row.get('visibility') or 'private'", src)
        self.assertIn('tags, visibility) ', src)
        self.assertIn('visibility=%s WHERE id=%s', src)


class PackAppendSeriesTest(unittest.TestCase):
    def test_retry_appends_to_owned_series(self):
        src = read('backend/routes/import_routes.py')
        self.assertIn("request.form.get('series_id')", src)
        self.assertIn('SELECT id FROM note_series WHERE id=%s AND user_id=%s', src)
        self.assertIn('COALESCE(MAX(sort_order), -1)', src)
        # 已在合集里的跳过，不重复编章
        self.assertIn('if did in in_series:', src)


if __name__ == '__main__':
    unittest.main()
