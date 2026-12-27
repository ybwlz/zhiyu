# -*- coding: utf-8 -*-
"""整本/整库导出打包共用件（2026-12-27）：合集整本导出与整库只读备份
都打包成 zip（目录 + 分篇 Markdown + 合并版），站内图片跟随进 images/，
失效图片留占位说明，不让一张图拖死整包。"""
import os
import re

from config import UPLOAD_FOLDER

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f：？＂＊／＼＜＞｜]')
_SITE_IMG_MD_RE = re.compile(r'!\[([^\]]*)\]\((?:/uploads/|uploads/)([^)\s]+)\)')
_SITE_IMG_HTML_RE = re.compile(
    r'<img\b[^>]*?\bsrc=["\'](?:/uploads/|uploads/)([^"\']+)["\'][^>]*?>', re.I)


def safe_name(title, fallback='未命名', limit=60):
    clean = _BAD_CHARS.sub('', title or '').strip()
    clean = re.sub(r'[. ]+$', '', clean[:limit].strip())
    return clean or fallback


def _local_upload(rel):
    rel = rel.split('?')[0].split('#')[0]
    path = os.path.normpath(os.path.join(UPLOAD_FOLDER, rel))
    root = os.path.normpath(UPLOAD_FOLDER)
    if path.startswith(root + os.sep) and os.path.isfile(path):
        return path
    return None


class ImageCollector:
    """把正文里的站内图片收集进 zip 的 images/，正文引用改相对路径。"""

    def __init__(self):
        self.files = {}          # arcname -> 本地路径
        self._by_rel = {}        # uploads 相对路径 -> arcname

    def _arcname(self, rel):
        rel = rel.split('?')[0].split('#')[0]
        if rel in self._by_rel:
            return self._by_rel[rel]
        local = _local_upload(rel)
        if not local:
            return None
        base = safe_name(os.path.splitext(os.path.basename(rel))[0], '图片', 40)
        ext = os.path.splitext(rel)[1].lower() or '.png'
        arc = 'images/%s%s' % (base, ext)
        n = 2
        while arc in self.files:
            arc = 'images/%s（%d）%s' % (base, n, ext)
            n += 1
        self.files[arc] = local
        self._by_rel[rel] = arc
        return arc

    def rewrite(self, content):
        def _md(m):
            arc = self._arcname(m.group(2))
            if arc:
                return '![%s](%s)' % (m.group(1), arc)
            return '> ［图片「%s」已失效，未能带进导出文件］' % (m.group(1) or '未命名')

        def _html(m):
            arc = self._arcname(m.group(1))
            if arc:
                return '<img src="%s">' % arc
            return '<p>［图片已失效，未能带进导出文件］</p>'

        text = _SITE_IMG_MD_RE.sub(_md, content or '')
        return _SITE_IMG_HTML_RE.sub(_html, text)

    def add_cover(self, cover):
        """封面是站内图片时带进包根目录，返回包内文件名或 None。"""
        if not cover:
            return None
        m = re.match(r'^(?:/uploads/|uploads/)([^?\s]+)', cover)
        if not m:
            return None
        local = _local_upload(m.group(1))
        if not local:
            return None
        ext = os.path.splitext(m.group(1))[1].lower() or '.png'
        arc = '封面' + ext
        self.files[arc] = local
        return arc

    def add_named(self, cover, arc_base):
        """封面带进包内指定位置（整库备份每篇/每合集一张，不撞名）。
        返回包内文件名或 None（外链/失效）。"""
        if not cover:
            return None
        m = re.match(r'^(?:/uploads/|uploads/)([^?\s]+)', cover)
        if not m:
            return None
        local = _local_upload(m.group(1))
        if not local:
            return None
        ext = os.path.splitext(m.group(1))[1].lower() or '.png'
        arc = arc_base + ext
        self.files[arc] = local
        return arc

    def write_into(self, zf):
        for arc, local in self.files.items():
            zf.write(local, arc)
