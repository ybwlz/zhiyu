# -*- coding: utf-8 -*-
"""SEO 静态页即时清理（2026-12-27 遗留组六）。

gen_seo 只在部署时重建：笔记转私密/删除/被下架后，dist/notes/
下旧静态页（含标题+正文）会一直留到下一次部署才消失，期间
爬虫与任何人直达链接都能读到已转私密的内容。这里在状态变更
成功后立刻删掉对应静态页；sitemap/列表页的旧条目等下次部署
重建（链接点开已是 SPA 空壳+接口拒绝，不再泄露正文）。

dist 路径与 gen_seo 同口径：环境变量 ZHIYU_DIST，默认生产路径。
本机开发/测试无此目录时静默跳过，绝不阻断主流程。
"""
import os
import re

_SAFE_KEY = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]*$')


def _dist(dist=None):
    return dist or os.environ.get('ZHIYU_DIST',
                                  '/www/wwwroot/zhiyu/dist')


def _purge(subdir, key, dist=None):
    key = str(key or '').strip()
    if not _SAFE_KEY.match(key):
        return False
    path = os.path.join(_dist(dist), subdir, key + '.html')
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def purge_note_static(public_id=None, slug=None, dist=None):
    """删笔记的 public_id 与 slug 两份静态页（任一可空）。"""
    done = False
    for key in (public_id, slug):
        if key:
            done = _purge('notes', key, dist) or done
    return done


def purge_series_static(series_id, dist=None):
    return _purge('series', series_id, dist)


def doc_static_keys(cur, doc_id):
    """变更前取笔记的 public_id/slug（两列只在 docs 表）。
    取不到回 (None, None)，不阻断主流程。"""
    try:
        cur.execute("SELECT public_id, slug FROM docs WHERE id=%s",
                    (doc_id,))
        row = cur.fetchone() or {}
        return row.get('public_id'), row.get('slug')
    except Exception:
        return None, None
