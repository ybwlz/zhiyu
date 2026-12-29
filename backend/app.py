# -*- coding: utf-8 -*-
"""知屿后端入口：创建 Flask 应用、注册蓝图、启动前初始化与后台 Agent 线程。

原单文件 app.py 已按功能拆分：
  config.py             全局配置常量
  db.py                 数据库连接与初始化建表
  auth.py               认证/会话/邮箱验证码
  utils.py              纯工具函数（id/slug/知屿币/可见性/通知）
  shared.py             路由间共享业务函数（fetch_doc_visible）
  routes/               各域蓝图（auth/docs/notes/users/social/messages/ai/misc/annotations）
"""
from flask import Flask, jsonify, request, send_from_directory
import os
import threading
import time
from datetime import datetime, timedelta

from config import DB_USER, DB_HOST, DB_NAME, UPLOAD_FOLDER
from db import init_db, get_conn
from resource_read import use_resources
from utils import scrub_sensitive
from notification_prefs import wants as _notif_wants
from routes.auth_routes import bp as auth_bp
from routes.docs_routes import bp as docs_bp
from routes.draft_routes import bp as draft_bp
from routes.memo_routes import bp as memo_bp
from routes.notes_routes import bp as notes_bp
from routes.users_routes import bp as users_bp
from routes.social_routes import bp as social_bp
from routes.messages_routes import bp as messages_bp
from routes.ai_routes import bp as ai_bp
from routes.ai_task_routes import bp as ai_task_bp
from routes.ai_account_routes import bp as ai_account_bp
from routes.ai_settings_routes import bp as ai_settings_bp
from routes.misc_routes import bp as misc_bp
from routes.annotation_routes import bp as annotation_bp
from routes.ink_api_routes import bp as ink_api_bp
from routes.ink_routes import bp as ink_bp
from routes.admin_routes import bp as admin_bp
from routes.review_routes import bp as review_bp
from routes.folders_routes import bp as folders_bp
from routes.tags_routes import bp as tags_bp
from routes.sentence_routes import bp as sentence_bp
from routes.mall_routes import bp as mall_bp
from routes.import_routes import bp as import_bp
from routes.preview_routes import bp as preview_bp
from routes.paper_routes import bp as paper_bp
from routes.ink_import_routes import bp as ink_import_bp
from routes.search_routes import bp as search_bp
from routes.mcp_routes import bp as mcp_bp
from routes.achievement_routes import bp as achievement_bp
from routes.rankings_routes import bp as rankings_bp
from routes.plans_routes import bp as plans_bp
from routes.summary_routes import bp as summary_bp
from routes.question_routes import bp as question_bp
from routes.exam_paper_routes import bp as exam_paper_bp
from routes.rubric_routes import bp as rubric_bp
from routes.pet_routes import bp as pet_bp
from routes.custom_pet_routes import bp as custom_pet_bp
from routes.feedback_routes import bp as feedback_bp
from routes.series_routes import bp as series_bp
from routes.flashcard_routes import bp as flashcard_bp
from routes.uploads_routes import bp as uploads_bp
from routes.recycle_routes import bp as recycle_bp
from routes.deeplink_routes import bp as deeplink_bp
from routes.backup_routes import bp as backup_bp
from routes.crash_routes import bp as crash_bp

app = Flask(__name__)
# CORS：按 Origin 动态校验（正式域名 + 本机/局域网任意端口），见 cors_policy.py
from cors_policy import apply_cors
apply_cors(app)
# 请求体上限（防磁盘/内存耗尽；正常笔记/上传远小于此）
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

for _bp in (auth_bp, docs_bp, draft_bp, memo_bp, notes_bp, users_bp, social_bp, messages_bp, ai_bp, ai_task_bp, ai_account_bp, ai_settings_bp, misc_bp, annotation_bp, ink_api_bp, ink_bp, admin_bp, review_bp, folders_bp, tags_bp, sentence_bp, mall_bp, import_bp, preview_bp, paper_bp, ink_import_bp, search_bp, mcp_bp, achievement_bp, rankings_bp, plans_bp, summary_bp, question_bp, exam_paper_bp, rubric_bp, series_bp, flashcard_bp, pet_bp, custom_pet_bp, feedback_bp, uploads_bp, recycle_bp, deeplink_bp, backup_bp, crash_bp):
    app.register_blueprint(_bp)

@app.before_request
def _json_body_must_be_object():
    # 请求体是 JSON 却不是对象（数组/字符串/数字/布尔）时，各路由
    # data.get(...) 会直接 500。统一在入口回 400 人话；唯一例外是
    # /api/mcp 的 JSON-RPC 批量数组。空体/非法 JSON 解析为 None，
    # 放行给路由按「没传参数」处理。
    if request.path == '/api/mcp' or not request.is_json:
        return None
    body = request.get_json(silent=True)
    if body is not None and not isinstance(body, dict):
        return jsonify({'error': '请求格式不对'}), 400
    return None


# 统一错误口径（2026-12-11 崩溃措施）：接口报错只回人话 JSON，
# 不把原始异常、堆栈、服务器路径透给客户端；细节只进服务器日志。
from werkzeug.exceptions import HTTPException as _HTTPException


@app.errorhandler(_HTTPException)
def _handle_http_error(e):
    if request.path.startswith('/api/'):
        msg = {404: '这个接口不存在', 405: '请求方式不对',
               413: '文件太大了'}.get(e.code, '请求没处理成，稍后再试')
        return jsonify({'error': msg}), e.code
    return e


@app.errorhandler(Exception)
def _handle_unexpected_error(e):
    app.logger.exception('未处理异常 %s %s', request.method, request.path)
    if request.path.startswith('/api/'):
        return jsonify({'error': '服务器开小差了，稍后再试'}), 500
    return '服务器开小差了，稍后再试', 500


# 启动即初始化/迁移数据库：gunicorn 部署时也会执行（此前只在 __main__ 里跑，
# 导致 gunicorn 部署时新表/新列不迁移）。init_db 幂等，失败仅告警不阻塞启动。
try:
    init_db()
except Exception as _e:
    print('[init_db] 数据库初始化/迁移失败：', _e)

@app.after_request
def scrub_sensitive_response(response):
    # 安全红线兜底：所有 JSON 响应剔除密码类字段、邮箱/电话脱敏，
    # 防任何接口序列化漏网（流式响应不碰）。
    try:
        if response.mimetype == 'application/json' and not response.is_streamed:
            data = response.get_json(silent=True)
            if data is not None:
                cleaned = scrub_sensitive(data)
                if cleaned != data:
                    response.set_data(jsonify(cleaned).get_data())
    except Exception:
        pass
    return response


@app.after_request
def add_header(response):
    # 基础安全响应头（防内容嗅探 / 点击劫持）
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Content-Security-Policy', "frame-ancestors 'self'")
    # 缓存口径（2026-12-27 性能批核真修正）：此前只有名单内接口 no-store，
    # 名单外的 /api/messages、/api/notifications、/api/series 等私有动态数据
    # 全落进 public, max-age=600——既可能被共享缓存存下私有数据，浏览器
    # 10 分钟内也不再问服务器（消息/通知看着不更新）。改：/api/ 一律
    # no-store（个别公开接口如 MCP skill 已在路由里自定 Cache-Control，
    # 这里只在没定过时兜底，不覆盖）；上传文件路由自定；其余非 API GET
    # （下载页版本等）短缓存 60 秒。
    if request.method == 'GET' and response.status_code == 200:
        if request.path.startswith('/api/'):
            response.headers.setdefault('Cache-Control', 'no-store')
        elif request.path.startswith('/uploads/'):
            pass  # 上传文件：路由已按公开/私有定好 Cache-Control，不覆盖
        else:
            response.headers.setdefault('Cache-Control', 'public, max-age=60')
    return response

# /uploads/<path> 文件访问在 routes/uploads_routes.py（私有签名校验，
# 2026-12-12 起不再裸奔）；此处不再挂静态路由。
# ═══════════════ AI Agent：每日自动摘要（后台线程） ═══════════════
def agent_daily_summary():
    """每天 00:05 自动聚合昨日社区动态写入 daily_digests（更新日志页展示）。
    gunicorn 多 worker 下靠 MySQL GET_LOCK 保证只执行一份。"""
    while True:
        try:
            now = datetime.now()
            next_run = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
            time.sleep(max(1, (next_run - now).total_seconds()))
            conn = get_conn()
            try:
                with conn.cursor() as lk:
                    lk.execute("SELECT GET_LOCK('zhiyu_daily_summary', 0)")
                    got = lk.fetchone()[0]
                if not got:
                    continue  # 别的 worker 正在生成，本 worker 跳过
                try:
                    with conn.cursor() as cur:
                        # 每日汇总新增公开笔记数（resources 切读：纯元数据）
                        if use_resources():
                            cur.execute("""SELECT COUNT(*) AS c FROM resources
                            WHERE updated_at >= CURDATE() - INTERVAL 1 DAY AND visibility='public' AND deleted_at IS NULL""")
                        else:
                            cur.execute("""SELECT COUNT(*) AS c FROM docs
                            WHERE updated_at >= CURDATE() - INTERVAL 1 DAY AND visibility='public'""")
                        docs = cur.fetchone()['c']
                        cur.execute("""SELECT COUNT(*) AS c FROM note_comments
                            WHERE created_at >= CURDATE() - INTERVAL 1 DAY""")
                        cmts = cur.fetchone()['c']
                        cur.execute("""SELECT COUNT(*) AS c FROM users
                            WHERE created_at >= CURDATE() - INTERVAL 1 DAY""")
                        users = cur.fetchone()['c']
                        cur.execute("""SELECT COUNT(*) AS c FROM note_likes
                            WHERE created_at >= CURDATE() - INTERVAL 1 DAY""")
                        likes = cur.fetchone()['c']
                        summary = (f"昨日社区动态：新增/更新公开笔记 {docs} 篇、新评论 {cmts} 条、"
                                   f"新成员 {users} 人、点赞 {likes} 次。")
                        cur.execute("""INSERT INTO daily_digests (digest_date, summary)
                            VALUES (CURDATE(), %s) ON DUPLICATE KEY UPDATE summary=VALUES(summary)""", (summary,))
                        # 群发每日摘要通知（每个用户一条，仅当天首次）
                        cur.execute("SELECT COUNT(*) AS c FROM notifications WHERE type='digest' AND created_at >= CURDATE()")
                        if cur.fetchone()['c'] == 0:
                            cur.execute("SELECT id FROM users")
                            uids = [r['id'] for r in cur.fetchall()]
                            sent = 0
                            for uid in uids:
                                if not _notif_wants(cur, uid, 'digest'):
                                    continue
                                cur.execute("INSERT INTO notifications (user_id, actor_id, type, doc_id, extra) VALUES (%s, 0, 'digest', NULL, %s)",
                                            (uid, summary)); sent += 1
                            print(f'[Agent] 每日摘要已群发 {sent} 个用户（关掉每日摘要的不发）')
                    conn.commit()
                    print(f'[Agent] 每日摘要已生成: {summary}')
                finally:
                    with conn.cursor() as lk:
                        lk.execute("SELECT RELEASE_LOCK('zhiyu_daily_summary')")
            finally:
                conn.close()
        except Exception as e:
            print('[Agent] 异常:', e)

# 模块级启动每日摘要线程（必须在 __main__ 外：gunicorn 导入 app.py 时 __main__ 不执行，之前放里面导致生产从不启动）
threading.Thread(target=agent_daily_summary, daemon=True).start()

# /api/crash-report 与管理员崩溃报告查看在 routes/crash_routes.py
# （2026-12-28 核真：旧内联实现落盘看不到、无上限无限流，已收口）

if __name__ == '__main__':
    print("DB_USER =", DB_USER, "DB_HOST =", DB_HOST, "DB_NAME =", DB_NAME)
    port = int(os.getenv('PORT', 5000))
    # debug 默认关闭（单进程、不自动重启、不清 token）：需要热重载时设 FLASK_DEBUG=1
    DEBUG = os.getenv('FLASK_DEBUG', '0') == '1'
    app.run(host='0.0.0.0', port=port, debug=DEBUG)

