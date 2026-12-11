# -*- coding: utf-8 -*-
"""自定义宠物补齐片：已上架公开列表 / catalog 并入 / unlock·adopt
支持 custom_ / 作者自解锁免费（规格 §5）。契约对齐 Flutter
feat/custom-pet-flutter lib/custom_pet.dart + lib/pet.dart 解析：
/api/pet 的 custom_pets 详情数组、catalog 条目 species/locked/
current/unlock_coins、详情 id/default_name/kind/author/description/
final_price/sprites_dir/manifest/is_mine。

跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest
tests/test_custom_pet_public.py -v（本地 MariaDB，账号自建自清）。
"""
import os
import secrets
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
import custom_pets  # noqa: E402
from tests.test_custom_pet import make_package  # noqa: E402


class CustomPetPublicTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(3)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for tag, role in (('author', 'user'), ('other', 'user'),
                                  ('admin', 'admin')):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " email, email_verified, public_id, role, points)"
                        " VALUES (%s,%s,%s,%s,1,%s,%s,0)",
                        (f'cpp-{tag}-{cls.suffix}',
                         generate_password_hash('x'), f'公开{tag}',
                         f'cpp-{tag}-{cls.suffix}@example.com',
                         secrets.token_hex(8), role))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at)"
                        " VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[tag] = {
                        'id': uid,
                        'headers': {'Authorization': 'Bearer ' + tok}}
            conn.commit()
        finally:
            conn.close()
        cls.seq = 0

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ids = tuple(u['id'] for u in cls.users.values())
                cur.execute(
                    "SELECT pet_id FROM custom_pets WHERE author_id IN "
                    "(%s,%s,%s)", ids)
                for r in cur.fetchall():
                    shutil.rmtree(os.path.join(
                        custom_pets.UPLOAD_ROOT, r['pet_id']),
                        ignore_errors=True)
                for uid in ids:
                    for t, col in (('custom_pets', 'author_id'),
                                   ('pet_state', 'user_id'),
                                   ('pet_feed_log', 'user_id'),
                                   ('point_logs', 'user_id'),
                                   ('tokens', 'user_id')):
                        cur.execute(f"DELETE FROM {t} WHERE {col}=%s",
                                    (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def listed_pet(self, price=900):
        type(self).seq += 1
        pid = f"custom_pub{self.suffix}_{self.seq}"
        manifest, sprites = make_package(pid)
        r = custom_pets.submit_package(
            self.users['author']['id'], manifest, sprites)
        self.assertEqual(r['status'], 'pending_review', r)
        r = custom_pets.admin_review(
            self.users['admin']['id'], pid, 'approve', final_price=price)
        self.assertEqual(r['status'], 'listed', r)
        return pid

    def tearDown(self):
        # 待审配额 ≤3：逐测撤回 pending，免得攒满挡住后续提交
        for pid in getattr(self, '_pendings', []):
            custom_pets.withdraw(self.users['author']['id'], pid)
        self._pendings = []

    def pending_pet(self):
        type(self).seq += 1
        pid = f"custom_pub{self.suffix}_{self.seq}"
        manifest, sprites = make_package(pid)
        r = custom_pets.submit_package(
            self.users['author']['id'], manifest, sprites)
        self.assertEqual(r['status'], 'pending_review', r)
        self._pendings = getattr(self, '_pendings', []) + [pid]
        return pid

    # ── 1. 已上架公开列表：非作者也能看到，字段对齐客户端解析 ──
    def test_01_listed_public_for_non_author(self):
        pid = self.listed_pet(price=900)
        pending = self.pending_pet()
        for who, mine in (('other', False), ('author', True)):
            r = self.client.get('/api/custom-pets/listed',
                                headers=self.users[who]['headers'])
            self.assertEqual(r.status_code, 200, r.data)
            pets = {p['id']: p for p in r.get_json()['pets']}
            self.assertIn(pid, pets)
            self.assertNotIn(pending, pets)  # 待审不上公开列表
            p = pets[pid]
            self.assertEqual(p['default_name'], '小雨')
            self.assertEqual(p['kind'], '雨蛙')
            self.assertEqual(p['author'], '测试作者')
            self.assertEqual(p['final_price'], 900)
            self.assertTrue(p['sprites_dir'].startswith(
                f'custom_pets/{pid}/'), p['sprites_dir'])
            self.assertEqual(p['manifest']['personality_display'],
                             '慢热又可靠，雨声里陪你把题想透')
            self.assertIn('idle', p['manifest']['sprites'])
            self.assertIn('idle', p['manifest']['lines'])
            self.assertEqual(p['is_mine'], mine)
            self.assertNotIn('pending_manifest', p)
            self.assertNotIn('@example.com', r.get_data(as_text=True))
        # 未登录 401（与 /api/pet 同口径）
        r = self.client.get('/api/custom-pets/listed')
        self.assertEqual(r.status_code, 401)

    def pet(self, who='other'):
        r = self.client.get('/api/pet', headers=self.users[who]['headers'])
        self.assertEqual(r.status_code, 200, r.data)
        return r.get_json()['pet']

    # ── 2. pet catalog 并入 custom（已上架进目录+custom_pets 详情） ──
    def test_02_catalog_includes_listed_custom(self):
        pid = self.listed_pet(price=1100)
        pending = self.pending_pet()
        p = self.pet('other')
        cat = {c['species']: c for c in p['catalog']}
        self.assertIn('pixel_cat', cat)  # 官方六只照常
        self.assertIn(pid, cat)
        self.assertNotIn(pending, cat)
        entry = cat[pid]
        self.assertEqual(entry['unlock_coins'], 1100)
        self.assertTrue(entry['locked'])   # 未解锁且不进免费池
        self.assertFalse(entry['current'])
        self.assertEqual(entry['default_name'], '小雨')
        details = {c['id']: c for c in p['custom_pets']}
        self.assertIn(pid, details)
        self.assertNotIn(pending, details)
        self.assertEqual(details[pid]['final_price'], 1100)
        self.assertFalse(details[pid]['is_mine'])
        self.assertIn('idle', details[pid]['manifest']['sprites'])
        pa = self.pet('author')
        da = {c['id']: c for c in pa['custom_pets']}
        self.assertTrue(da[pid]['is_mine'])

    def set_points(self, who, points):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET points=%s WHERE id=%s",
                            (points, self.users[who]['id']))
            conn.commit()
        finally:
            conn.close()

    # ── 3. unlock/adopt 支持 custom_（扣币/防重复/余额不足人话） ──
    def test_03_unlock_adopt_custom(self):
        pid = self.listed_pet(price=900)
        h = self.users['other']['headers']
        # 不进初始免费池：没领养官方伙伴不能直接领养自定义
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': pid})
        self.assertIn(r.status_code, (400, 403), r.data)
        self.assertIn('官方', r.get_json()['error'])
        # 先免费领养官方一只
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': 'pixel_cat'})
        self.assertEqual(r.status_code, 200, r.data)
        # 未解锁直接换养：403 带价格
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': pid})
        self.assertEqual(r.status_code, 403, r.data)
        self.assertEqual(r.get_json()['unlock_coins'], 900)
        # 余额不足：人话拒绝、不扣币
        self.set_points('other', 100)
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': pid})
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('知屿币不够', r.get_json()['error'])
        self.assertEqual(self.pet('other')['coins'], 100)
        # 够币解锁：扣定档价、流水一条、重复解锁不重复扣
        self.set_points('other', 2000)
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': pid})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['charged'], 900)
        self.assertEqual(r.get_json()['pet']['coins'], 1100)
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': pid})
        self.assertEqual(r.get_json()['charged'], 0)
        self.assertEqual(self.pet('other')['coins'], 1100)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT delta, reason FROM point_logs WHERE user_id=%s "
                    "AND reason=%s",
                    (self.users['other']['id'], f'pet_unlock:{pid}'))
                rows = cur.fetchall()
        finally:
            conn.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(int(rows[0]['delta']), -900)
        # 解锁后换养成功，默认名/catalog 状态对齐
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': pid})
        self.assertEqual(r.status_code, 200, r.data)
        p = r.get_json()['pet']
        self.assertEqual(p['species'], pid)
        self.assertEqual(p['name'], '小雨')
        entry = {c['species']: c for c in p['catalog']}[pid]
        self.assertFalse(entry['locked'])
        self.assertTrue(entry['current'])
        # 未上架/不存在的 custom_ 一律拒绝
        pending = self.pending_pet()
        for bad in (pending, 'custom_no_such_pet'):
            r = self.client.post('/api/pet/unlock', headers=h,
                                 json={'species': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data))
            r = self.client.post('/api/pet/adopt', headers=h,
                                 json={'species': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data))

    # ── 4. 作者自解锁自己的已上架宠物（规格 §5：自动解锁、免费） ──
    def test_04_author_self_unlock_free(self):
        pid = self.listed_pet(price=1300)
        h = self.users['author']['headers']
        self.set_points('author', 0)
        # 目录里自己的已上架宠物不锁定
        entry = {c['species']: c
                 for c in self.pet('author')['catalog']}[pid]
        self.assertFalse(entry['locked'])
        self.assertEqual(entry['unlock_coins'], 1300)
        # 免费池口径不变：第一只仍须官方伙伴
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': pid})
        self.assertEqual(r.status_code, 403, r.data)
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': 'pixel_moss'})
        self.assertEqual(r.status_code, 200, r.data)
        # 自解锁免费：0 币也成功、不扣币、无扣费流水
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': pid})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['charged'], 0)
        self.assertEqual(self.pet('author')['coins'], 0)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM point_logs WHERE user_id=%s "
                    "AND reason=%s",
                    (self.users['author']['id'], f'pet_unlock:{pid}'))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()
        # 换养自己的宠物成功
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': pid})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['pet']['species'], pid)
