# -*- coding: utf-8 -*-
"""删文件夹与回收站口径（2026-12-29 书房复走）。

旧实现：docs 模式计数不排除 trashed_at，笔记进了回收站、书房里
文件夹看着是空的，删文件夹却报「里面还有笔记」；resources 模式
又排除 deleted_at，两模式口径不一致。且若直接放行删除，回收站
笔记恢复后 folder_id 指向已删文件夹，网页书架上会消失。
修法：计数只算未进回收站的；删文件夹时把回收站笔记两表
folder_id 清空，恢复后回「未分类」。
只测源码形状，不连数据库。
"""
import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import routes.folders_routes as fr  # noqa: E402


class TestDeleteFolderTrashed(unittest.TestCase):
    def test_counts_exclude_trashed_both_modes(self):
        src = inspect.getsource(fr.delete_folder)
        self.assertIn("FROM docs WHERE user_id=%s AND trashed_at IS NULL AND folder_id=%s", src)
        self.assertIn("trashed_at IS NULL", src.split("FROM resources")[1])

    def test_trashed_notes_unfiled_on_delete(self):
        src = inspect.getsource(fr.delete_folder)
        self.assertIn("UPDATE docs SET folder_id=NULL", src)
        self.assertIn("UPDATE resources SET folder_id=NULL", src)


if __name__ == '__main__':
    unittest.main()
