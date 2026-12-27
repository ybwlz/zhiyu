# -*- coding: utf-8 -*-
"""语音消息核真（2026-12-28）：后端此前只有 text/file，语音未做。

真路径：录一段（webm 魔数）上传 -> 发好友单聊/群聊 -> 对方历史
拿到 kind=voice+时长+签名播放地址 -> 会话列表/群列表预览
「[语音] X秒」-> 通知 extra 带 kind/duration 不漏内容 ->
陌生人无签名 403、不能换签、非好友不能发、非群成员不能发 ->
撤回后占位且旧签名链接也播不了、清空后旧签名也播不了 ->
格式/大小/时长上限明说。本地 MariaDB，跑完清理自建数据与文件。
"""
import io
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402

WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 400
OGG = b'OggS' + b'\x00' * 400
GARBAGE = b'not audio at all' + b'\x00' * 100


def seed(names):
    sfx = secrets.token_hex(4)
    out = {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for n in names:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname) "
                    "VALUES (%s,'x',%s)",
                    ('voice-%s-%s' % (n, sfx), '语音' + n))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token,user_id,expires_at) "
                    "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                out[n] = (uid, tok)
            # a-b 好友；c 陌生人；d 群成员外的人
            cur.execute(
                "INSERT INTO friendships (user_id,friend_id,status) "
                "VALUES (%s,%s,'accepted')", (out['a'][0], out['b'][0]))
        conn.commit()
    finally:
        conn.close()
    return out


class VoiceMessagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.c = app.test_client()
        cls.u = seed(['a', 'b', 'c', 'd'])
        cls.rels = []

    @classmethod
    def tearDownClass(cls):
        uids = [v[0] for v in cls.u.values()]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ph = ','.join(['%s'] * len(uids))
                cur.execute(
                    "DELETE FROM message_reads WHERE user_id IN (%s)" % ph,
                    uids)
                cur.execute(
                    "DELETE FROM group_messages WHERE sender_id IN (%s)" % ph,
                    uids)
                cur.execute(
                    "DELETE FROM chat_group_members WHERE user_id IN (%s)"
                    % ph, uids)
                cur.execute(
                    "DELETE FROM chat_groups WHERE owner_id IN (%s)" % ph,
                    uids)
                cur.execute(
                    "DELETE FROM friendships WHERE user_id IN (%s) "
                    "OR friend_id IN (%s)" % (ph, ph), uids + uids)
                cur.execute(
                    "DELETE FROM messages WHERE sender_id IN (%s) "
                    "OR receiver_id IN (%s)" % (ph, ph), uids + uids)
                cur.execute(
                    "DELETE FROM notifications WHERE user_id IN (%s) "
                    "OR actor_id IN (%s)" % (ph, ph), uids + uids)
                cur.execute(
                    "DELETE FROM files WHERE owner_user_id IN (%s)" % ph,
                    uids)
                cur.execute(
                    "DELETE FROM user_quota WHERE user_id IN (%s)" % ph,
                    uids)
                cur.execute(
                    "DELETE FROM tokens WHERE user_id IN (%s)" % ph, uids)
                cur.execute(
                    "DELETE FROM users WHERE id IN (%s)" % ph, uids)
            conn.commit()
        finally:
            conn.close()
        for rel in cls.rels:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, rel))
            except OSError:
                pass

    def h(self, n):
        return {'Authorization': 'Bearer ' + self.u[n][1]}

    def upload_voice(self, who='a', data=WEBM, name='voice.webm',
                     duration='12', mime='audio/webm'):
        r = self.c.post(
            '/api/messages/upload',
            data={'file': (io.BytesIO(data), name, mime),
                  'kind': 'voice', 'duration': duration},
            headers=self.h(who), content_type='multipart/form-data')
        if r.status_code == 200:
            url = r.get_json()['url'].split('?')[0]
            self.rels.append(url[len('/uploads/'):])
        return r

    def test_upload_limits_and_magic(self):
        # 正常 webm：回时长/大小/签名地址
        r = self.upload_voice()
        self.assertEqual(r.status_code, 200, r.get_json())
        meta = r.get_json()
        self.assertEqual(meta['duration'], 12)
        self.assertTrue(meta['url'].split('?')[0].endswith('.webm'))
        self.assertIn('sig=', meta['url'])
        # 假音频（后缀对、内容不对）拒，明说
        r = self.upload_voice(data=GARBAGE)
        self.assertEqual(r.status_code, 400)
        self.assertIn('语音', r.get_json()['error'])
        # 时长超 60 / 太短 / 没给：明说上限
        for dur in ('61', '0', ''):
            r = self.upload_voice(duration=dur)
            self.assertEqual(r.status_code, 400, dur)
            self.assertIn('60', r.get_json()['error'])
        # 超 5MB 明说
        big = WEBM + b'\x00' * (5 * 1024 * 1024)
        r = self.upload_voice(data=big)
        self.assertEqual(r.status_code, 400)
        self.assertIn('5MB', r.get_json()['error'])
        # ogg 内容 .webm 名：按内容存 .ogg（同图片口径）
        r = self.upload_voice(data=OGG, duration='3')
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()['url'].split('?')[0].endswith('.ogg'))

    def test_direct_voice_flow_preview_notify_recall(self):
        meta = self.upload_voice(duration='8').get_json()
        att = {k: meta[k] for k in ('url', 'name', 'size', 'mime',
                                    'duration')}
        # 非好友不能发语音（c -> b）
        meta_c = self.upload_voice(who='c', data=WEBM + b'c',
                                   duration='5').get_json()
        r = self.c.post('/api/messages', headers=self.h('c'), json={
            'to_user_id': self.u['b'][0], 'kind': 'voice',
            'attachment': {k: meta_c[k] for k in
                           ('url', 'name', 'size', 'mime', 'duration')}})
        self.assertEqual(r.status_code, 403, r.get_json())
        self.assertIn('好友', r.get_json()['error'])
        # 转发别人的语音不行（b 拿 a 的附件发给 a）
        r = self.c.post('/api/messages', headers=self.h('b'), json={
            'to_user_id': self.u['a'][0], 'kind': 'voice',
            'attachment': att})
        self.assertEqual(r.status_code, 403, r.get_json())
        # 好友正常发
        r = self.c.post('/api/messages', headers=self.h('a'), json={
            'to_user_id': self.u['b'][0], 'kind': 'voice',
            'attachment': att})
        self.assertEqual(r.status_code, 200, r.get_json())
        mid = r.get_json()['id']
        # 对方历史：kind/时长/签名地址齐，content 是预览文案
        r = self.c.get('/api/messages?with=%d' % self.u['a'][0],
                       headers=self.h('b'))
        msgs = [m for m in r.get_json()['messages'] if m['id'] == mid]
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual(m['kind'], 'voice')
        self.assertEqual(m['content'], '[语音] 8秒')
        self.assertEqual(m['attachment']['duration'], 8)
        signed = m['attachment']['url']
        self.assertIn('sig=', signed)
        # 带签名能播（200），无签名陌生人 403、不能换签
        self.assertEqual(self.c.get(signed).status_code, 200)
        bare = signed.split('?')[0]
        self.assertEqual(
            self.c.get(bare, headers=self.h('c')).status_code, 403)
        r = self.c.post('/api/uploads/sign', headers=self.h('c'),
                        json={'urls': [bare]})
        self.assertEqual(r.get_json()['signed'], {})
        # 接收方能换签（签名过期后重播的路）
        r = self.c.post('/api/uploads/sign', headers=self.h('b'),
                        json={'urls': [bare]})
        self.assertIn(bare, r.get_json()['signed'])
        # 会话列表预览显 [语音] 8秒，不漏文件名/地址
        r = self.c.get('/api/messages/conversations', headers=self.h('b'))
        row = [x for x in r.get_json()['list']
               if x['peer']['id'] == self.u['a'][0]][0]
        self.assertEqual(row['last'], '[语音] 8秒')
        self.assertGreaterEqual(row['unread'], 0)
        # 通知 extra 带 kind/duration（文案显 [语音] X秒，不带内容）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT extra FROM notifications WHERE user_id=%s "
                    "AND actor_id=%s AND type='message' "
                    "ORDER BY id DESC LIMIT 1",
                    (self.u['b'][0], self.u['a'][0]))
                extra = json.loads(cur.fetchone()['extra'] or '{}')
        finally:
            conn.close()
        self.assertEqual(extra.get('kind'), 'voice')
        self.assertEqual(extra.get('duration'), 8)
        # 撤回：占位 + 旧签名链接立刻播不了 + 参与方无签名也播不了
        r = self.c.post('/api/messages/%d/recall' % mid,
                        headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.c.get('/api/messages?with=%d' % self.u['a'][0],
                       headers=self.h('b'))
        m = [x for x in r.get_json()['messages'] if x['id'] == mid][0]
        self.assertEqual(m['kind'], 'recalled')
        self.assertIsNone(m['attachment'])
        self.assertEqual(self.c.get(signed).status_code, 403)
        self.assertEqual(
            self.c.get(bare, headers=self.h('b')).status_code, 403)
        r = self.c.post('/api/uploads/sign', headers=self.h('b'),
                        json={'urls': [bare]})
        self.assertEqual(r.get_json()['signed'], {})

    def test_group_voice_and_clear_revokes(self):
        # 建群 a+b（好友），d 非成员
        r = self.c.post('/api/groups', headers=self.h('a'), json={
            'name': '语音测试群', 'member_ids': [self.u['b'][0]]})
        self.assertEqual(r.status_code, 200, r.get_json())
        gid = r.get_json()['id']
        meta = self.upload_voice(data=WEBM + b'g', duration='6').get_json()
        att = {k: meta[k] for k in ('url', 'name', 'size', 'mime',
                                    'duration')}
        # 非群成员不能发
        meta_d = self.upload_voice(who='d', data=WEBM + b'd',
                                   duration='4').get_json()
        r = self.c.post('/api/groups/%d/messages' % gid,
                        headers=self.h('d'), json={
                            'kind': 'voice',
                            'attachment': {k: meta_d[k] for k in
                                           ('url', 'name', 'size',
                                            'mime', 'duration')}})
        self.assertEqual(r.status_code, 403)
        # 成员发，群列表预览 [语音] 6秒
        r = self.c.post('/api/groups/%d/messages' % gid,
                        headers=self.h('a'),
                        json={'kind': 'voice', 'attachment': att})
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.c.get('/api/groups', headers=self.h('b'))
        row = [g for g in r.get_json() if g['id'] == gid][0]
        self.assertEqual(row['last_content'], '[语音] 6秒')
        self.assertEqual(row['unread_count'], 1)
        r = self.c.get('/api/groups/%d/messages' % gid,
                       headers=self.h('b'))
        m = [x for x in r.get_json()['messages']
             if x['kind'] == 'voice'][0]
        signed = m['attachment']['url']
        self.assertEqual(self.c.get(signed).status_code, 200)
        # 非成员拉不到历史、换不了签
        self.assertEqual(
            self.c.get('/api/groups/%d/messages' % gid,
                       headers=self.h('d')).status_code, 403)
        bare = signed.split('?')[0]
        r = self.c.post('/api/uploads/sign', headers=self.h('d'),
                        json={'urls': [bare]})
        self.assertEqual(r.get_json()['signed'], {})
        # 清空群记录后旧签名播不了
        r = self.c.post('/api/groups/%d/messages/clear' % gid,
                        headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.c.get(signed).status_code, 403)

    def test_send_validation(self):
        meta = self.upload_voice(data=WEBM + b'v', duration='9').get_json()
        att = {k: meta[k] for k in ('url', 'name', 'size', 'mime',
                                    'duration')}
        # 时长篡改超限 / 缺失拒
        for bad in (61, 0, None, 'x'):
            a2 = dict(att, duration=bad)
            r = self.c.post('/api/messages', headers=self.h('a'), json={
                'to_user_id': self.u['b'][0], 'kind': 'voice',
                'attachment': a2})
            self.assertEqual(r.status_code, 400, bad)
        # 外链附件拒
        a2 = dict(att, url='https://evil.example/x.webm')
        r = self.c.post('/api/messages', headers=self.h('a'), json={
            'to_user_id': self.u['b'][0], 'kind': 'voice',
            'attachment': a2})
        self.assertEqual(r.status_code, 400)


if __name__ == '__main__':
    unittest.main()
