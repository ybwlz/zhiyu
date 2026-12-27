# -*- coding: utf-8 -*-
"""徽章卸下/重戴 + 管理员扣币 + 全站币流水查询（2026-12-27）。
跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest tests/test_badge_coin_1227.py -v
"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


class BadgeCoinTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []
        cls.admin_id, cls.admin_h, _ = cls._mk('admin')
        cls.mod_id, cls.mod_h, _ = cls._mk('moderator', perms='["notes"]')
        cls.coinmod_id, cls.coinmod_h, _ = cls._mk('moderator', perms='["coins"]')

    @classmethod
    def _mk(cls, role='user', points=0, perms=None):
        name = 'bc-' + secrets.token_hex(4); tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname,role,admin_perms,points)"
                            " VALUES (%s,'x',%s,%s,%s,%s)", (name, name, role, perms, points))
                uid = cur.lastrowid
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally: conn.close()
        cls.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}, name

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    for t in ('user_items', 'mall_orders', 'point_logs', 'tokens', 'notifications'):
                        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM notifications WHERE actor_id=%s", (uid,))
                    cur.execute("DELETE FROM admin_logs WHERE admin_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally: conn.close()

    def _badge(self, uid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT badge, points FROM users WHERE id=%s", (uid,))
                return cur.fetchone()
        finally: conn.close()

    def test_badge_unequip_idempotent_own_only_and_reequip(self):
        uid, h, _ = self._mk(points=1000)
        other, oh, _ = self._mk(points=0)
        r = self.client.post('/api/mall/buy', json={'goods_id': 3, 'idempotency_key': 'b1'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self._badge(uid)['badge'], 'scholar')
        home = self.client.get('/api/mall/home', headers=h).get_json()
        g = [x for x in home['goods'] if x['id'] == 3][0]
        self.assertTrue(g['owned']); self.assertTrue(g['equipped'])
        self.assertEqual(home.get('badge'), 'scholar')
        # 未登录 401；别人卸只卸自己（无徽章幂等成功），不影响我
        self.assertEqual(self.client.post('/api/mall/badge/unequip').status_code, 401)
        r = self.client.post('/api/mall/badge/unequip', json={}, headers=oh)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self._badge(uid)['badge'], 'scholar')
        # 卸下：展示同步（home/my-items），拥有保留
        r = self.client.post('/api/mall/badge/unequip', json={}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIsNone(r.get_json().get('badge'))
        self.assertIsNone(self._badge(uid)['badge'])
        home = self.client.get('/api/mall/home', headers=h).get_json()
        g = [x for x in home['goods'] if x['id'] == 3][0]
        self.assertTrue(g['owned']); self.assertFalse(g['equipped'])
        items = self.client.get('/api/mall/my-items', headers=h).get_json()
        it = [x for x in items['items'] if x['sku'] == 'badge:scholar'][0]
        self.assertFalse(it['equipped']); self.assertIsNone(items.get('badge'))
        # 幂等再卸
        r = self.client.post('/api/mall/badge/unequip', json={}, headers=h)
        self.assertEqual(r.status_code, 200)
        # 重戴不花钱；没拥有的人戴不了
        bal = self._badge(uid)['points']
        r = self.client.post('/api/mall/equip', json={'sku': 'badge:scholar'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self._badge(uid)['badge'], 'scholar')
        self.assertEqual(self._badge(uid)['points'], bal)
        r = self.client.post('/api/mall/equip', json={'sku': 'badge:scholar'}, headers=oh)
        self.assertEqual(r.status_code, 403)

    def test_admin_deduct_rules(self):
        uid, h, name = self._mk(points=300)
        # 未登录 401、无 coins 权限 403
        self.assertEqual(self.client.post('/api/admin/coins/deduct',
                         json={'user_id': uid, 'amount': 10, 'note': 'x'}).status_code, 401)
        r = self.client.post('/api/admin/coins/deduct',
                             json={'user_id': uid, 'amount': 10, 'note': 'x'}, headers=self.mod_h)
        self.assertEqual(r.status_code, 403)
        # 备注必填、正整数
        for body in ({'user_id': uid, 'amount': 10},
                      {'user_id': uid, 'amount': 10, 'note': '  '},
                      {'user_id': uid, 'amount': 0, 'note': 'x'},
                      {'user_id': uid, 'amount': -5, 'note': 'x'},
                      {'user_id': uid, 'amount': 1.5, 'note': 'x'},
                      {'user_id': uid, 'amount': True, 'note': 'x'},
                      {'user_id': uid, 'amount': 100001, 'note': 'x'}):
            r = self.client.post('/api/admin/coins/deduct', json=body, headers=self.coinmod_h)
            self.assertEqual(r.status_code, 400, (body, r.get_json()))
        self.assertEqual(self._badge(uid)['points'], 300)
        # 余额不足明说、不负数、不记流水
        r = self.client.post('/api/admin/coins/deduct',
                             json={'user_id': uid, 'amount': 301, 'note': '刷币回收'}, headers=self.coinmod_h)
        self.assertEqual(r.status_code, 400)
        self.assertIn('300', r.get_json()['error'])
        self.assertEqual(self._badge(uid)['points'], 300)
        # 站长保护：不能扣 admin
        r = self.client.post('/api/admin/coins/deduct',
                             json={'user_id': self.admin_id, 'amount': 1, 'note': 'x'}, headers=self.coinmod_h)
        self.assertEqual(r.status_code, 403, r.get_json())
        # 正常扣：余额/流水/日志/通知/用户账单口径
        r = self.client.post('/api/admin/coins/deduct',
                             json={'user_id': uid, 'amount': 120, 'note': '刷币回收'}, headers=self.coinmod_h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json().get('balance'), 180)
        self.assertEqual(self._badge(uid)['points'], 180)
        bills = self.client.get('/api/mall/bills', headers=h).get_json()
        self.assertEqual(bills['bills'][0]['delta'], -120)
        self.assertEqual(bills['bills'][0]['label'], '管理员扣除')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM admin_logs WHERE admin_id=%s AND action='deduct_coins'"
                            " AND target_id=%s AND detail LIKE %s", (self.coinmod_id, str(uid), '%刷币回收%'))
                self.assertEqual(cur.fetchone()['c'], 1)
                cur.execute("SELECT extra FROM notifications WHERE user_id=%s AND type='admin_coins'", (uid,))
                extra = cur.fetchone()['extra']
                self.assertIn('deduct', extra); self.assertIn('刷币回收', extra)
        finally: conn.close()

    def test_admin_coin_logs_all_types_filter_page(self):
        uid, h, name = self._mk(points=0)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for delta, reason in ((10, 'checkin'), (-500, 'exchange_badge'),
                                      (50, 'admin_grant'), (-20, 'admin_deduct')):
                    cur.execute("INSERT INTO point_logs (user_id,delta,reason) VALUES (%s,%s,%s)",
                                (uid, delta, reason))
            conn.commit()
        finally: conn.close()
        # 未登录 401、无 coins 403
        self.assertEqual(self.client.get('/api/admin/coins/logs').status_code, 401)
        self.assertEqual(self.client.get('/api/admin/coins/logs', headers=self.mod_h).status_code, 403)
        # 全站（按用户搜）：四类都在，带中文 label
        r = self.client.get('/api/admin/coins/logs?q=' + name, headers=self.coinmod_h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['total'], 4)
        labels = {i['reason']: i['label'] for i in r.get_json()['items']}
        self.assertEqual(labels['admin_deduct'], '管理员扣除')
        self.assertEqual(labels['checkin'], '每日签到')
        # 按类型
        r = self.client.get('/api/admin/coins/logs?q=%s&reason=admin_deduct' % name,
                            headers=self.coinmod_h)
        self.assertEqual(r.get_json()['total'], 1)
        self.assertEqual(r.get_json()['items'][0]['delta'], -20)
        # 按 user_id + 分页（后台分页 size 下限 10，造 12 条验第二页）
        uid2, _, _ = self._mk(points=0)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for _i in range(12):
                    cur.execute("INSERT INTO point_logs (user_id,delta,reason)"
                                " VALUES (%s,1,'checkin')", (uid2,))
            conn.commit()
        finally: conn.close()
        r = self.client.get('/api/admin/coins/logs?user_id=%d&page=2&size=10' % uid2,
                            headers=self.coinmod_h)
        self.assertEqual(r.get_json()['total'], 12)
        self.assertEqual(len(r.get_json()['items']), 2)
        self.assertEqual(r.get_json()['page'], 2)


if __name__ == '__main__':
    unittest.main()
