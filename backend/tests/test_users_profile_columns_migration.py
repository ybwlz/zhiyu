# -*- coding: utf-8 -*-
"""users 个人资料三列（gender/birthday/region）全新库可用性。

背景：三列由 routes/users_routes.py 的资料读写在用（GET /api/users/<uid>、
PUT /api/user/profile），生产库已有；但 db.py 的 init_db 建表与幂等补列
循环里没有这三列，唯一的迁移记录 20261130_profile_fields.sql 用裸
ADD COLUMN、重复执行报 1060、不幂等。只跑 init_db 的全新库会缺列、
profile 接口直接报错。本测试在隔离的临时库里走一遍文档化的建库顺序
「init_db + migrations/ 全部迁移（文件名序）」，断言：
- init_db 后三列尚不存在（复现缺口），全部迁移后三列存在，
  类型与生产一致（varchar(8) / date / varchar(64)）、可空；
- 本批新迁移 20261208 重复执行不报错（幂等）；
- profile 读写接口在全新库上可用（三列能写能读）。

建临时库需要管理员权限：用本机 root 的 unix socket 建库并授权给应用
用户；拿不到管理员连接时整组跳过（不拿开发库 document 冒充全新库）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_users_profile_columns_migration.py -v
"""
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymysql  # noqa: E402

import config  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_DB = 'document_fresh_test'
SOCKET_CANDIDATES = ('/run/mysqld/mysqld.sock', '/var/run/mysqld/mysqld.sock')

_FRESH_SCRIPT = r'''
import glob
import os
import secrets
import sys

sys.path.insert(0, os.getcwd())

from db import init_db, get_conn  # noqa: E402
from app import app  # noqa: E402


def user_cols():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE "
                "FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' "
                "AND COLUMN_NAME IN ('gender','birthday','region')")
            return {r['COLUMN_NAME']: r for r in cur.fetchall()}
    finally:
        conn.close()


def apply_sql(path):
    sql = open(path, encoding='utf-8').read()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # DELIMITER 感知切分：存储过程迁移（如第三片 UNIQUE 索引迁移
            # 20261208_resources_slug_public_id_unique.sql）用 DELIMITER //
            # 包裹过程体，体内的 ';' 不是语句结束符；朴素按 ';' 切分会切碎
            # 过程体。无 DELIMITER 的普通迁移文件行为与旧切分一致。
            delim = ';'
            buf = []

            def _flush():
                body = '\n'.join(
                    l for l in buf
                    if not l.strip().startswith('--')).strip()
                buf.clear()
                if body:
                    cur.execute(body)

            for line in sql.splitlines():
                stripped = line.strip()
                if stripped.upper().startswith('DELIMITER '):
                    _flush()
                    delim = stripped.split(None, 1)[1].strip()
                    continue
                buf.append(line)
                if stripped.endswith(delim):
                    buf[-1] = line[:line.rfind(delim)]
                    _flush()
            _flush()
        conn.commit()
    finally:
        conn.close()


init_db()
before = user_cols()
assert not before, 'init_db 后三列应尚不存在（缺口复现），实际: %r' % (before,)

for f in sorted(glob.glob('migrations/*.sql')):
    apply_sql(f)

cols = user_cols()
expect = {'gender': 'varchar(8)', 'birthday': 'date', 'region': 'varchar(64)'}
for name, typ in expect.items():
    assert name in cols, '缺列 %s' % name
    assert cols[name]['COLUMN_TYPE'] == typ, \
        '%s 类型 %r != %r' % (name, cols[name]['COLUMN_TYPE'], typ)
    assert cols[name]['IS_NULLABLE'] == 'YES', '%s 应可空' % name

# 幂等：本批新迁移重复执行不报错
apply_sql('migrations/20261208_users_profile_columns.sql')
apply_sql('migrations/20261208_users_profile_columns.sql')

# profile 读写：直插用户+token（沿用其他测试的建用户方式）
conn = get_conn()
try:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (username, password_hash, nickname) "
            "VALUES ('freshmig', 'x', '全新库用户')")
        uid = cur.lastrowid
        tok = secrets.token_hex(24)
        cur.execute(
            "INSERT INTO tokens (token, user_id, expires_at) "
            "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
    conn.commit()
finally:
    conn.close()

h = {'Authorization': 'Bearer ' + tok}
client = app.test_client()
r = client.put('/api/user/profile', headers=h, json={
    'gender': '女', 'birthday': '2000-01-02', 'region': '贵州 · 贵阳'})
assert r.status_code == 200, 'PUT profile %s %s' % (r.status_code, r.data[:300])
r = client.get('/api/users/%d' % uid, headers=h)
assert r.status_code == 200, 'GET profile %s %s' % (r.status_code, r.data[:300])
data = r.get_json()
assert data.get('gender') == '女', data
assert data.get('birthday') == '2000-01-02', data
assert data.get('region') == '贵州 · 贵阳', data
print('FRESH_PROFILE_OK')
'''


def _root_conn():
    for sock in SOCKET_CANDIDATES:
        if not os.path.exists(sock):
            continue
        try:
            return pymysql.connect(user='root', unix_socket=sock,
                                   charset='utf8mb4')
        except Exception:
            continue
    return None


class UsersProfileColumnsMigrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = _root_conn()
        if cls.root is None:
            raise unittest.SkipTest(
                '拿不到本机 MariaDB 管理员连接，无法建隔离临时库')
        with cls.root.cursor() as cur:
            cur.execute("DROP DATABASE IF EXISTS `%s`" % TEMP_DB)
            cur.execute(
                "CREATE DATABASE `%s` DEFAULT CHARACTER SET utf8mb4" % TEMP_DB)
            cur.execute(
                "GRANT ALL PRIVILEGES ON `%s`.* TO '%s'@'localhost'"
                % (TEMP_DB, config.DB_USER))
        cls.root.commit()

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, 'root', None) is None:
            return
        try:
            with cls.root.cursor() as cur:
                cur.execute("DROP DATABASE IF EXISTS `%s`" % TEMP_DB)
                cur.execute(
                    "REVOKE ALL PRIVILEGES ON `%s`.* FROM '%s'@'localhost'"
                    % (TEMP_DB, config.DB_USER))
            cls.root.commit()
        finally:
            cls.root.close()

    def test_fresh_db_has_profile_columns_and_endpoints_work(self):
        env = dict(os.environ)
        env['DB_HOST'] = '127.0.0.1'
        env['DB_NAME'] = TEMP_DB
        proc = subprocess.run(
            [sys.executable, '-c', _FRESH_SCRIPT],
            cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
            timeout=900)
        self.assertEqual(
            proc.returncode, 0,
            '全新库子进程失败\nstdout:\n%s\nstderr:\n%s'
            % (proc.stdout[-3000:], proc.stderr[-3000:]))
        self.assertIn('FRESH_PROFILE_OK', proc.stdout)


if __name__ == '__main__':
    unittest.main()
