#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
知屿 SEO / 分享卡片静态页生成器（2026-12-26 入仓，此前只有服务器一份）。

背景：知屿前端是 Vue SPA，HTML 是个空壳（<div id="app"></div>），
百度爬虫与微信/QQ/Twitter 的分享抓取都不执行 JS，分享链接贴出去
没有标题/简介/封面卡片，整站内容对搜索引擎也等于不存在。

做法：
1. 拉 /api/docs?scope=public&include_series=1 全部公开笔记
   （含合集章节，否则章节分享链接没卡片）与 /api/series 公开合集。
2. 笔记生成 dist/notes/<public_id>.html（分享链接形态，与 App 分享
   出去的 https://www.zhiyur.cn/zhiyu/notes/<public_id> 一致）与
   dist/notes/<slug>.html（旧收录形态保留）；合集生成
   dist/series/<id>.html。页面 = index.html 模板注入
   title/description/OG/Twitter 卡片 + 静态 <article>，
   Vue 挂载后仍是正常 SPA，人访问不受影响。
3. 私密/已删不泄露：只生成公开内容；重生成前清掉 notes/、series/
   下不再公开的旧静态页（转私密/删除后下一次部署即消失）。
4. sitemap.xml / robots.txt / 搜索引擎验证文件一并重建
   （deploy.sh 的 rsync --delete 会清 dist 根目录杂项）。

官网页（功能/下载/指南/更新日志/联系/条款/隐私）、首页与
广场/合集列表页同样预渲染静态摘要（2026-12-27 遗留组六）：
此前只有笔记/合集详情有卡片，官网各页共用空壳标题，sitemap
里的 /zhiyu/notes、/zhiyu/series 还因同名目录直达 301→403。
这是部署时静态预渲染、不是完整 SSR：内容在每次部署时刷新，
笔记转私密/删除由后端 seo_static 即时删静态页，正文编辑的
静态副本等下次部署更新。
配合 nginx `try_files $uri $uri.html $uri/ /zhiyu/index.html`。
部署 hook 每次发布后跑服务器上 /www/wwwroot/zhiyu/scripts/gen_seo.py，
改本文件后须同步到服务器那份（见 DEPLOY.md）。
"""
import html
import json
import os
import re
import urllib.parse
import urllib.request

SITE = 'https://www.zhiyur.cn'
BASE = '/zhiyu'
DIST = os.environ.get('ZHIYU_DIST', '/www/wwwroot/zhiyu/dist')
API_BASE = os.environ.get('ZHIYU_API_BASE', 'http://127.0.0.1:5000')
MAX_CHARS = 3000  # 单篇正文最多放这么多字，够搜索引擎判断主题
DEFAULT_IMAGE = SITE + '/shots/shot-learn.jpg'


def fetch_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'zhiyu-seo/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))


def md_to_html(md):
    """极简 Markdown → HTML：标题、引用、段落。够爬虫读，不求排版好看。"""
    md = md or ''
    in_code = False
    out = []
    for raw in md.split('\n'):
        line = raw.strip()
        if line.startswith('```'):
            in_code = not in_code
            continue
        if in_code or not line:
            continue
        if line.startswith('#'):
            level = min(3, len(line) - len(line.lstrip('#')))
            text = line.lstrip('#').strip()
            out.append('<h%d>%s</h%d>' % (level, html.escape(text), level))
        elif line.startswith('>'):
            out.append('<blockquote>%s</blockquote>' % html.escape(line.lstrip('> ').strip()))
        elif re.match(r'^[-*+]\s+', line):
            out.append('<p>· %s</p>' % html.escape(re.sub(r'^[-*+]\s+', '', line)))
        else:
            out.append('<p>%s</p>' % html.escape(line))
    return '\n'.join(out)


def _abs_url(url):
    """封面补成绝对地址；签名参数剥掉（公开封面不该带 exp/sig）。"""
    url = (url or '').strip()
    if not url:
        return DEFAULT_IMAGE
    url = url.split('?')[0]
    if url.startswith('http://') or url.startswith('https://'):
        return url
    return SITE + ('/' if not url.startswith('/') else '') + url


def _head_extra(title, desc, canonical, image, og_type):
    esc = html.escape
    return (
        '<meta name="description" content="%s">'
        '<meta property="og:site_name" content="知屿">'
        '<meta property="og:type" content="%s">'
        '<meta property="og:title" content="%s">'
        '<meta property="og:description" content="%s">'
        '<meta property="og:image" content="%s">'
        '<meta property="og:url" content="%s">'
        '<meta name="twitter:card" content="summary_large_image">'
        '<meta name="twitter:title" content="%s">'
        '<meta name="twitter:description" content="%s">'
        '<meta name="twitter:image" content="%s">'
        '<link rel="canonical" href="%s">'
    ) % (esc(desc), og_type, esc(title), esc(desc), esc(image),
         esc(canonical), esc(title), esc(desc), esc(image), esc(canonical))


def _inject(template, title, head_extra, static_html):
    # index.html 带官网通用 description/OG，笔记/合集页先剥掉再注入
    # 自己的卡片，防两份 og:title 并存时抓取方取到通用那份。
    page = re.sub(r'\s*<meta (?:name="description"|property="og:[^"]*"'
                  r'|name="twitter:[^"]*")[^>]*>', '', template)
    page = re.sub(r'\s*<link rel="canonical"[^>]*>', '', page)
    full_title = title if '知屿' in title else '%s - 知屿' % title
    page = re.sub(r'<title>[^<]*</title>',
                  '<title>%s</title>' % html.escape(full_title), page, count=1)
    page = page.replace('</head>', head_extra + '\n  </head>', 1)
    # seo-static 标记：首页 index.html 本身被注入后，下次生成先剥掉
    # 旧静态块再当模板，不叠加、不把旧摘要带进别的页面。
    page = page.replace(
        '<div id="app"></div>',
        '<div id="app"><!--seo-static-->%s<!--/seo-static--></div>'
        % static_html, 1)
    return page


def build_note_page(template, doc):
    title = (doc.get('title') or '无标题').strip()
    author = (doc.get('author_nickname') or '').strip()
    created = (doc.get('created_at') or '')[:10]
    key = doc.get('public_id') or doc.get('slug')
    canonical = '%s%s/notes/%s' % (SITE, BASE, urllib.parse.quote(str(key)))

    plain = re.sub(r'\s+', ' ', re.sub(r'[#>*`\-]', ' ', doc.get('content') or '')).strip()
    desc = plain[:110] or ('在知屿阅读《%s》' % title)

    body = md_to_html((doc.get('content') or '')[:MAX_CHARS])
    static = (
        '<article style="max-width:820px;margin:40px auto;padding:0 24px;'
        "font:16px/1.85 -apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;"
        'color:#1f2328">'
        '<h1 style="font-size:26px;line-height:1.4;margin:0 0 10px">%s</h1>'
        '<p style="color:#8a8f98;font-size:13px;margin:0 0 28px">作者：%s · %s</p>'
        '%s'
        '</article>'
    ) % (html.escape(title), html.escape(author), html.escape(created), body)

    head = _head_extra(title, desc, canonical, _abs_url(doc.get('cover')),
                       'article')
    return _inject(template, title, head, static), canonical


def build_series_page(template, series):
    title = (series.get('title') or '未命名合集').strip()
    canonical = '%s%s/series/%s' % (SITE, BASE, series.get('id'))
    desc = (series.get('description') or '').strip()
    if not desc:
        count = series.get('chapter_count') or 0
        desc = '《%s》共 %s 篇，在知屿整本阅读' % (title, count) if count \
            else '在知屿阅读合集《%s》' % title
    desc = desc[:110]
    static = (
        '<article style="max-width:820px;margin:40px auto;padding:0 24px;'
        "font:16px/1.85 -apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;"
        'color:#1f2328">'
        '<h1 style="font-size:26px;line-height:1.4;margin:0 0 10px">%s</h1>'
        '<p>%s</p>'
        '</article>'
    ) % (html.escape(title), html.escape(desc))
    head = _head_extra(title, desc, canonical, _abs_url(series.get('cover')),
                       'website')
    return _inject(template, title, head, static), canonical


def _article(title, inner_html):
    return (
        '<article style="max-width:820px;margin:40px auto;padding:0 24px;'
        "font:16px/1.85 -apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;"
        'color:#1f2328">'
        '<h1 style="font-size:26px;line-height:1.4;margin:0 0 16px">%s</h1>'
        '%s</article>'
    ) % (html.escape(title), inner_html)


def build_static_page(template, title, desc, canonical, paragraphs):
    inner = ''.join('<p>%s</p>' % html.escape(t) for t in paragraphs)
    head = _head_extra(title, desc, canonical, DEFAULT_IMAGE, 'website')
    return _inject(template, title, head, _article(title, inner))


# 官网页预渲染文案：标题与 router PAGE_TITLES、各页真实定位一致；
# 联系页不写明文邮箱（反馈 contact 明文口径不动）。
OFFICIAL_PAGES = [
    ('features', '功能', '知屿的功能：笔记与合集、闪卡复习、AI 基于你的笔记作答、多端同步。',
     ['为“记得住”而做的事：把笔记、合集、闪卡与复习装在一起，'
      '公式代码随手记，AI 只基于你的笔记作答，复习到了自动提醒。',
      '网页打开即用，Windows 与 Android 客户端多端同步同一套账号与云端知识库。']),
    ('download', '下载', '下载知屿：网页版打开即用，Windows 与 Android 客户端更适合长期学习。',
     ['下载知屿：同一套账号与云端知识库，网页打开即用，客户端更适合长期学习。',
      'Windows 安装版与绿色免安装 zip、Android APK 都在本页下载，'
      '版本号与校验和以服务器最新发布为准。']),
    ('guide', '使用指南', '知屿使用引导：快速开始三步与进阶玩法。',
     ['使用引导：快速开始只要三步——建笔记、按科目整理、开始复习。',
      '进阶玩法包括合集整本阅读、闪卡间隔复习、AI 基于笔记出题与总结。']),
    ('changelog', '更新日志', '知屿更新日志：每个版本的改动记录。',
     ['更新日志：知屿每个版本的改动都记在这里，最新版本在最上面。']),
    ('contact', '联系我们', '联系知屿：意见反馈与常见问题。',
     ['联系我们：使用中遇到问题或有建议，可以通过应用内的意见反馈告诉我们，'
      '也可以先看看本页的常见问题。']),
    ('terms', '服务条款', '知屿服务条款。',
     ['知屿服务条款：使用知屿即表示你同意本页所列的服务条款。']),
    ('privacy', '隐私政策', '知屿隐私政策：我们如何处理你的数据。',
     ['知屿隐私政策：本页说明我们收集哪些数据、如何使用与保护，'
      '以及你对自己数据的权利。']),
]

HOME_DESC = '知屿是把笔记、合集、闪卡与复习装在一起的个人知识库：网页打开即用，Windows 与 Android 客户端多端同步。'
HOME_PARAGRAPHS = [
    '为考研与自学者做的个人知识库——按科目成岛，公式代码随手记，'
    'AI 只基于你的笔记作答，复习到了自动提醒。',
    '把散落的笔记、截图与灵感，汇成一座属于自己的知识岛。'
    '网页、Windows、Android 多端同步。',
]


def _excerpt(text, limit=80):
    plain = re.sub(r'\s+', ' ', re.sub(r'[#>*`\-]', ' ', text or '')).strip()
    return plain[:limit]


def build_notes_index(template, docs):
    items = []
    for doc in docs[:100]:
        key = doc.get('public_id') or doc.get('slug')
        title = (doc.get('title') or '无标题').strip()
        author = (doc.get('author_nickname') or '').strip()
        items.append(
            '<li><a href="%s%s/notes/%s">%s</a>%s<p>%s</p></li>' % (
                SITE, BASE, urllib.parse.quote(str(key)),
                html.escape(title),
                (' · ' + html.escape(author)) if author else '',
                html.escape(_excerpt(doc.get('content')))))
    inner = ('<p>大家公开分享的笔记都在这里，点标题整篇阅读。</p>'
             '<ul>%s</ul>' % ''.join(items))
    canonical = '%s%s/notes' % (SITE, BASE)
    head = _head_extra('笔记广场', '知屿笔记广场：大家公开分享的笔记。',
                       canonical, DEFAULT_IMAGE, 'website')
    return _inject(template, '笔记广场', head, _article('笔记广场', inner))


def build_series_index(template, series_list):
    items = []
    for series in series_list[:100]:
        title = (series.get('title') or '未命名合集').strip()
        desc = (series.get('description') or '').strip()
        count = series.get('chapter_count') or 0
        items.append(
            '<li><a href="%s%s/series/%s">%s</a>%s<p>%s</p></li>' % (
                SITE, BASE, series.get('id'), html.escape(title),
                (' · 共 %s 篇' % count) if count else '',
                html.escape(desc[:80])))
    inner = ('<p>同一主题的一批文章攒成一本书，点开按目录逐篇读。</p>'
             '<ul>%s</ul>' % ''.join(items))
    canonical = '%s%s/series' % (SITE, BASE)
    head = _head_extra('合集', '知屿合集：成套的公开笔记整本阅读。',
                       canonical, DEFAULT_IMAGE, 'website')
    return _inject(template, '合集', head, _article('合集', inner))


def _lastmod(row):
    """sitemap lastmod：updated_at/created_at 的日期部分（YYYY-MM-DD），
    非法值回 ''（不写 lastmod，不编造日期）。"""
    for field in ('updated_at', 'created_at'):
        raw = row.get(field)
        # 合集接口回 epoch 秒（int），笔记回 'YYYY-MM-DD HH:MM:SS'
        if isinstance(raw, (int, float)) and raw > 10 ** 9:
            import datetime
            return datetime.datetime.fromtimestamp(
                raw, datetime.timezone.utc).strftime('%Y-%m-%d')
        v = str(raw or '')[:10]
        if re.match(r'^\d{4}-\d{2}-\d{2}$', v):
            return v
    return ''


def _write_pages(dist, subdir, pages):
    """pages: {文件名: 内容}。先清旧 .html 再写——转私密/已删的
    旧静态页不许留着继续泄露标题正文。"""
    target = os.path.join(dist, subdir)
    os.makedirs(target, exist_ok=True)
    for name in os.listdir(target):
        if name.endswith('.html') and name not in pages:
            os.remove(os.path.join(target, name))
    for name, content in pages.items():
        with open(os.path.join(target, name), 'w', encoding='utf-8') as f:
            f.write(content)


def generate(dist, docs, series_list):
    with open(os.path.join(dist, 'index.html'), encoding='utf-8') as f:
        template = f.read()
    # 上一轮注入过首页静态块时先剥掉，模板回到空壳再生成
    template = re.sub(r'<!--seo-static-->.*?<!--/seo-static-->', '',
                      template, flags=re.S)

    urls = []
    note_pages = {}
    public_docs = []
    for doc in docs:
        # 防御：调用方万一混进非公开行，绝不生成
        if doc.get('visibility') not in (None, 'public'):
            continue
        if not doc.get('title'):
            continue
        keys = [k for k in (doc.get('public_id'), doc.get('slug')) if k]
        if not keys:
            continue
        page, canonical = build_note_page(template, doc)
        for key in keys:
            note_pages['%s.html' % key] = page
        urls.append((canonical, _lastmod(doc)))
        public_docs.append(doc)
    # 广场列表页 index：没有它 /zhiyu/notes 直达会 301 到目录再 403
    note_pages['index.html'] = build_notes_index(template, public_docs)
    _write_pages(dist, 'notes', note_pages)

    series_pages = {}
    public_series = []
    for series in series_list:
        if not series.get('id') or not series.get('title'):
            continue
        # 隐藏合集不生成（接口本就不回，防御混入）
        if series.get('hidden'):
            continue
        page, canonical = build_series_page(template, series)
        series_pages['%s.html' % series['id']] = page
        urls.append((canonical, _lastmod(series)))
        public_series.append(series)
    series_pages['index.html'] = build_series_index(template, public_series)
    _write_pages(dist, 'series', series_pages)

    # 官网页 + 首页静态摘要（爬虫/分享抓取不执行 JS 也能读）
    for name, title, desc, paragraphs in OFFICIAL_PAGES:
        page = build_static_page(template, title, desc,
                                 '%s/%s' % (SITE, name), paragraphs)
        with open(os.path.join(dist, name + '.html'), 'w',
                  encoding='utf-8') as f:
            f.write(page)
    home = build_static_page(template, '知屿 · 个人知识库', HOME_DESC,
                             SITE + '/', HOME_PARAGRAPHS)
    with open(os.path.join(dist, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(home)

    # 官网页（根路径层）与应用公开页都进 sitemap；此前只有 /zhiyu/*
    static_urls = [SITE + '/', SITE + '/features', SITE + '/download',
                   SITE + '/guide', SITE + '/changelog', SITE + '/contact',
                   SITE + '/terms', SITE + '/privacy',
                   '%s%s/' % (SITE, BASE), '%s%s/docs' % (SITE, BASE),
                   '%s%s/notes' % (SITE, BASE), '%s%s/series' % (SITE, BASE)]
    # 同一 canonical 只进一次（接口万一回重复行，sitemap 不重复报）
    seen = set()
    uniq_urls = []
    for u, lastmod in [(u, '') for u in static_urls] + urls:
        if u not in seen:
            seen.add(u)
            uniq_urls.append((u, lastmod))
    entries = ''.join(
        '  <url><loc>%s</loc>%s</url>\n' % (
            html.escape(u),
            '<lastmod>%s</lastmod>' % lastmod if lastmod else '')
        for u, lastmod in uniq_urls)
    sitemap = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
               '%s</urlset>\n' % entries)
    with open(os.path.join(dist, 'sitemap.xml'), 'w', encoding='utf-8') as f:
        f.write(sitemap)

    # 搜索引擎站长验证文件（百度/必应会要求长期保留）
    verify_files = {
        'baidu_verify_codeva-d46Tixpn1a.html': '6ab673e2628063d5fd764ffb867c37df',
    }
    for fname, content in verify_files.items():
        with open(os.path.join(dist, fname), 'w', encoding='utf-8') as f:
            f.write(content)

    # 404 页：完整 SPA 壳 + noindex，标题写明 404。nginx 配
    # error_page 404 /404.html 后未知路径回真 404（此前 SPA 回退
    # 一律 200，软 404 伤收录）；没配时行为与现在一致。
    page404 = build_static_page(
        template, '404 · 页面不存在',
        '你找的页面不存在，可能已被删除或链接有误。',
        SITE + '/404', ['你找的页面不存在，可能已被删除或链接有误。',
                        '可以回首页或去笔记广场逛逛。'])
    page404 = page404.replace(
        '</head>', '<meta name="robots" content="noindex">\n  </head>', 1)
    with open(os.path.join(dist, '404.html'), 'w', encoding='utf-8') as f:
        f.write(page404)

    # 私有页不给爬：管理后台两种入口、登录、设置与应用内需登录页
    # （此前只挡 admin-panel，/zhiyu/admin 与 /login 照样被收录）
    robots = ('User-agent: *\nAllow: /\nDisallow: /api/\n'
              'Disallow: /zhiyu/admin-panel\nDisallow: /zhiyu/admin\n'
              'Disallow: /login\nDisallow: /zhiyu/settings\n'
              'Disallow: /zhiyu/messages\nDisallow: /zhiyu/edit\n'
              '\nSitemap: %s/sitemap.xml\n' % SITE)
    with open(os.path.join(dist, 'robots.txt'), 'w', encoding='utf-8') as f:
        f.write(robots)

    return len(note_pages), len(series_pages), len(uniq_urls)


def parse_series_response(data):
    """线上 /api/series 回 {data:{items,has_more}}，兼容裸 {items}。"""
    payload = data.get('data') if isinstance(data, dict) else None
    if not isinstance(payload, dict):
        payload = data if isinstance(data, dict) else {}
    return payload.get('items') or [], bool(payload.get('has_more'))


def fetch_all_series():
    items = []
    page = 1
    while True:
        data = fetch_json('%s/api/series?limit=100&page=%d' % (API_BASE, page))
        batch, has_more = parse_series_response(data)
        items.extend(batch)
        if not has_more or not batch:
            return items
        page += 1


def main():
    docs = fetch_json(API_BASE + '/api/docs?scope=public&include_series=1')
    if not isinstance(docs, list):
        raise SystemExit('接口返回不是列表：%r' % (docs,))
    try:
        series_list = fetch_all_series()
    except Exception as e:
        print('[gen_seo] 合集拉取失败，本次只生成笔记页：', e)
        series_list = []
    notes, series_count, url_count = generate(DIST, docs, series_list)
    print('生成完成：%d 个笔记静态页、%d 个合集静态页，sitemap 共 %d 条 URL'
          % (notes, series_count, url_count))


if __name__ == '__main__':
    main()
