# -*- coding: utf-8 -*-
"""用 UTF-8 正确写入多日「每日一问」种子。"""
import sys
sys.path.insert(0, r"C:\Users\50534\Desktop\桌面整理\文件夹归档\项目代码\document\documentplatform\backend")
from datetime import date, timedelta
from db import get_conn

QUESTIONS = [
    ("你今天最想搞懂的一个知识点是什么？", "一句话说清楚，评论区互相抄作业。"),
    ("复习时最容易走神的时刻是什么？", "怎么把自己拉回来的？"),
    ("如果只能保留一个笔记习惯，你会留哪个？", "比如：只记大纲 / 只记错处 / 只记金句。"),
    ("最近一次「突然懂了」是什么内容？", "当时卡在哪，又怎么通的？"),
    ("你更怕忘，还是更怕记错？", "说说你的取舍。"),
    ("手机上的碎片时间，你一般拿来干嘛？", "真的用来学习了吗？"),
    ("给学弟学妹一句踩坑建议", "少走弯路的那种。"),
]

conn = get_conn()
try:
    with conn.cursor() as cur:
        # 清掉乱码旧题
        cur.execute("DELETE FROM daily_questions")
        cur.execute("DELETE FROM question_answers")
        cur.execute("DELETE FROM question_answer_likes")
        today = date.today()
        for i, (title, body) in enumerate(QUESTIONS):
            qd = today - timedelta(days=len(QUESTIONS) - 1 - i)
            cur.execute(
                "INSERT INTO daily_questions (qdate, title, body, created_by) VALUES (%s,%s,%s,5)",
                (str(qd), title, body),
            )
            print(qd, title)
    conn.commit()
    print("OK", len(QUESTIONS))
finally:
    conn.close()
