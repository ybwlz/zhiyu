# -*- coding: utf-8 -*-
"""存量手写 OCR 回填（2026-12-12 第一片）：给还没识别/笔画已变的
ink_strokes 逐块识别存 ink_ocr，之后搜索能搜到手写里的字。

用法（backend 目录下）：
    python scripts/ink_ocr_backfill.py            # 只报告待识别块数
    python scripts/ink_ocr_backfill.py --apply    # 本地 tesseract 识别
    python scripts/ink_ocr_backfill.py --apply --vision
        # 先走视觉模型认手写（花 API 钱，认得准），失败回退本地

纪律：逐块 process_ink（哈希缓存，重复跑不重复识别）；单块失败只记
日志不连累其余。退出码 0=跑完，1=有失败项。
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from db import get_conn  # noqa: E402
import ink_ocr  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--vision', action='store_true')
    args = ap.parse_args()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ink_ocr.ensure_ink_ocr_table(cur)
            cur.execute("SELECT id FROM ink_strokes ORDER BY id")
            ids = [r['id'] for r in cur.fetchall()]
            cur.execute("SELECT ink_id, status FROM ink_ocr")
            done = {r['ink_id']: r['status'] for r in cur.fetchall()}
        conn.commit()
    finally:
        conn.close()
    todo = [i for i in ids if i not in done]
    print('手写共 %d 块，已识别 %d 块，待识别 %d 块'
          % (len(ids), len(ids) - len(todo), len(todo)))
    if not args.apply:
        print('只报告未动手；加 --apply 真识别（--vision 走视觉模型）。')
        return 0
    failed = 0
    for ink_id in ids:  # 全量过一遍，哈希没变的 process_ink 直接回缓存
        try:
            r = ink_ocr.process_ink(ink_id, prefer_vision=args.vision)
            if r and r.get('error'):
                failed += 1
                print('ink %s 失败：%s' % (ink_id, r['error']))
        except Exception as e:
            failed += 1
            print('ink %s 异常：%s' % (ink_id, e))
    print('跑完，失败 %d 块。' % failed)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
