# -*- coding: utf-8 -*-
"""存量附件占位笔记补抽（2026-12-29）：docs 上传此前只写
「这是一篇 PDF 笔记。附件已保存…」占位正文。把这类笔记的附件
走导入同一条抽取链（扫描件自动 OCR）补进正文，附件保留。

可重跑：只动仍是占位型的行，补好后不再命中谓词。
补抽前把该行旧 content/extracted_md/format 备份到
backend/backups/placeholder-backfill-<时间>.jsonl；
抽不出来的保留原样并明说，不硬改。

用法（backend 目录）：
    venv/bin/python scripts/backfill_attachment_placeholder.py            # 只报数
    venv/bin/python scripts/backfill_attachment_placeholder.py --id 144 --apply
    venv/bin/python scripts/backfill_attachment_placeholder.py --all --apply
"""
import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn  # noqa: E402

PLACEHOLDER_WHERE = ("content LIKE '这是一篇 %笔记。%' "
                     "AND content LIKE '%附件已保存%'")


def list_placeholder(cur):
    cur.execute(
        "SELECT d.id, d.user_id, d.title, d.format, d.attachment, "
        "d.content, d.extracted_md, d.created_at, u.nickname "
        "FROM docs d LEFT JOIN users u ON u.id = d.user_id "
        "WHERE " + PLACEHOLDER_WHERE.replace('content', 'd.content') +
        " ORDER BY d.id")
    return cur.fetchall()


def backfill_one(cur, row, backup_fh, force=False):
    """补抽一篇；返回 (是否已补, 说明)。抽不出保留原样。"""
    from routes.docs_routes import _attachment_content
    att = (row.get('attachment') or '').strip()
    ext = att.rsplit('.', 1)[-1].lower() if '.' in att else ''
    path = os.path.join(UPLOAD_FOLDER, att)
    if not att or not os.path.isfile(path):
        return False, '附件文件不在盘上（%s），保留原样' % (att or '无附件')
    content, fmt, extracted, meta = _attachment_content(
        ext, path, att, user_id=row['user_id'])
    if fmt != 'md' or not extracted:
        return False, '抽不出正文（%s），保留原样' % meta.get('stage')
    backup_fh.write(json.dumps({
        'id': row['id'], 'user_id': row['user_id'], 'title': row['title'],
        'old_content': row['content'], 'old_extracted_md': row['extracted_md'],
        'old_format': row['format'], 'attachment': att,
        'backed_at': datetime.now().isoformat(),
    }, ensure_ascii=False) + '\n')
    backup_fh.flush()
    # 谓词里的 LIKE % 要转义，否则和 %s 占位符打架（首跑实测两表全失败）
    where = '1=1' if force else PLACEHOLDER_WHERE.replace('%', '%%')
    updated = 0
    for tbl in ('docs', 'resources'):
        try:
            cur.execute(
                "UPDATE %s SET content=%%s, extracted_md=%%s, format='md', "
                "updated_at=NOW() WHERE id=%%s AND %s" % (tbl, where),
                (content, extracted, row['id']))
            updated += cur.rowcount
        except Exception as e:
            print('  %s 更新失败：%s' % (tbl, e))
    if not updated:
        return False, '抽出了 %d 字但写库没命中，保留原样' % len(extracted)
    return True, '已补抽 %d 字（%s，更新 %d 行）' % (
        len(extracted), meta.get('method'), updated)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id', type=int, default=None)
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--force', action='store_true',
                    help='配合 --id：已补抽过的也重抽（如 OCR 质量修复后）')
    args = ap.parse_args()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rows = list_placeholder(cur)
            print('附件占位型笔记共 %d 篇' % len(rows))
            for r in rows:
                print('  id=%s user=%s(%s) %s format=%s att=%s %s' % (
                    r['id'], r['user_id'], r.get('nickname'), r['title'][:40],
                    r['format'], r['attachment'], r['created_at']))
            if not args.apply:
                print('（只报数；补抽加 --id N --apply 或 --all --apply）')
                return
            targets = [r for r in rows
                       if args.all or (args.id is not None and r['id'] == args.id)]
            if args.force and args.id is not None and not targets:
                cur.execute(
                    "SELECT d.id, d.user_id, d.title, d.format, d.attachment, "
                    "d.content, d.extracted_md, d.created_at, u.nickname "
                    "FROM docs d LEFT JOIN users u ON u.id = d.user_id "
                    "WHERE d.id=%s", (args.id,))
                row = cur.fetchone()
                if row:
                    targets = [row]
            if not targets:
                print('没有命中的占位笔记（id=%s）' % args.id)
                return
            backup_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                'backups')
            os.makedirs(backup_dir, exist_ok=True)
            backup_path = os.path.join(
                backup_dir, 'placeholder-backfill-%s.jsonl'
                % datetime.now().strftime('%Y%m%d%H%M%S'))
            with open(backup_path, 'a', encoding='utf-8') as fh:
                for r in targets:
                    ok, msg = backfill_one(cur, r, fh, force=args.force)
                    print('id=%s %s：%s' % (r['id'], r['title'][:40], msg))
                    conn.commit()
            print('旧行备份：%s' % backup_path)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
