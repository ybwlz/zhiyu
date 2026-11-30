# -*- coding: utf-8 -*-
"""AI 长期记忆：每用户一行 JSON 的存取入口。

记忆内容结构（约定）：
    {
        "preferences": {},   # 偏好，如 {"tone": "简洁", "language": "zh"}
        "style": "",         # 写作/回答风格描述
        "progress": {},      # 学习进度，如 {"三角函数": "已学完"}
        "facts": [],         # 关于用户的事实列表，如 ["在准备高考数学"]
    }

本模块只实现存取；内容由对话侧（ai_routes.py 的聊天流程）逐步积累，
不在这里做自动抽取。函数只执行 SQL，不提交事务，由调用方 commit。
"""
import json


def get_user_memory(conn, user_id):
    """取用户的长期记忆；无记录返回 {}。"""
    with conn.cursor() as cur:
        cur.execute("SELECT memory FROM user_ai_memory WHERE user_id=%s", (user_id,))
        row = cur.fetchone()
    if not row:
        return {}
    try:
        data = json.loads(row['memory'] or '{}')
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_user_memory(conn, user_id, memory_dict):
    """upsert 用户的长期记忆（整份 JSON 覆盖写）。"""
    if not isinstance(memory_dict, dict):
        raise ValueError('memory must be a dict')
    raw = json.dumps(memory_dict, ensure_ascii=False)
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO user_ai_memory (user_id, memory)
               VALUES (%s, %s)
               ON DUPLICATE KEY UPDATE memory=VALUES(memory)""",
            (user_id, raw))
