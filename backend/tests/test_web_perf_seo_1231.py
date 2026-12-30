# -*- coding: utf-8 -*-
"""SEO 静态页守卫（2026-12-31 首屏性能+SEO 复核）：
笔记/合集/官网页 title/description/canonical/OG/Twitter 齐全且唯一，
sitemap 带 lastmod 且无重复，robots 挡私有页，404.html 生成（noindex）。
"""
import importlib.util
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

_spec = importlib.util.spec_from_file_location(
    'gen_seo', os.path.join(os.path.dirname(__file__), '..', '..',
                            'scripts', 'gen_seo.py'))
gen_seo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen_seo)

TEMPLATE = ('<!DOCTYPE html><html lang="zh-CN"><head><title>知屿</title>'
            '<meta name="description" content="通用">'
            '<meta property="og:title" content="通用">'
            '</head><body><div id="app"></div></body></html>')

DOCS = [{
    'title': '测试笔记', 'author_nickname': '作者甲',
    'created_at': '2026-12-01 10:00:00', 'updated_at': '2026-12-20 10:00:00',
    'public_id': 'abc123', 'slug': 'test-note', 'visibility': 'public',
    'content': '# 标题\n正文内容用于描述生成。', 'cover': None,
}, {
    'title': '私密笔记', 'public_id': 'secret1', 'slug': None,
    'visibility': 'private', 'content': '不该出现', 'cover': None,
}]
SERIES = [{
    'id': 7, 'title': '测试合集', 'description': '合集描述',
    'chapter_count': 3, 'cover': None, 'updated_at': '2026-12-21 09:00:00',
}]


def _generate(tmp_path):
    (tmp_path / 'index.html').write_text(TEMPLATE, encoding='utf-8')
    gen_seo.generate(str(tmp_path), DOCS, SERIES)
    return tmp_path


def _assert_head(page, canonical):
    for needle in ('<title>', 'name="description"', 'rel="canonical"',
                   'property="og:title"', 'property="og:description"',
                   'property="og:image"', 'property="og:url"',
                   'name="twitter:card"', 'name="twitter:title"'):
        assert needle in page, needle
    assert page.count('rel="canonical"') == 1
    assert page.count('property="og:title"') == 1, 'OG 不许两份并存'
    assert 'href="%s"' % canonical in page


def test_note_and_series_pages_head_complete(tmp_path):
    dist = _generate(tmp_path)
    note = (dist / 'notes' / 'abc123.html').read_text(encoding='utf-8')
    _assert_head(note, 'https://www.zhiyur.cn/zhiyu/notes/abc123')
    assert '测试笔记' in note and '正文内容' in note
    assert not (dist / 'notes' / 'secret1.html').exists(), '私密不生成'
    series = (dist / 'series' / '7.html').read_text(encoding='utf-8')
    _assert_head(series, 'https://www.zhiyur.cn/zhiyu/series/7')
    home = (dist / 'index.html').read_text(encoding='utf-8')
    _assert_head(home, 'https://www.zhiyur.cn/')
    download = (dist / 'download.html').read_text(encoding='utf-8')
    _assert_head(download, 'https://www.zhiyur.cn/download')


def test_sitemap_lastmod_and_no_duplicates(tmp_path):
    dist = _generate(tmp_path)
    sitemap = (dist / 'sitemap.xml').read_text(encoding='utf-8')
    locs = re.findall(r'<loc>([^<]+)</loc>', sitemap)
    assert len(locs) == len(set(locs)), 'sitemap 不许重复 URL'
    assert 'https://www.zhiyur.cn/zhiyu/notes/abc123' in locs
    assert 'secret1' not in sitemap
    assert '<lastmod>2026-12-20</lastmod>' in sitemap, '笔记带更新日期'
    assert '<lastmod>2026-12-21</lastmod>' in sitemap, '合集带更新日期'


def test_robots_and_404_page(tmp_path):
    dist = _generate(tmp_path)
    robots = (dist / 'robots.txt').read_text(encoding='utf-8')
    for needle in ('Disallow: /api/', 'Disallow: /login',
                   'Disallow: /zhiyu/admin',
                   'Sitemap: https://www.zhiyur.cn/sitemap.xml'):
        assert needle in robots, needle
    page404 = (dist / '404.html').read_text(encoding='utf-8')
    assert 'noindex' in page404, '404 页不许被收录'
    assert '404' in page404
