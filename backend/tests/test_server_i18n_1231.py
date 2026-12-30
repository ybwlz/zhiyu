# -*- coding: utf-8 -*-
"""服务端下发文案双语（2026-12-31）：商品/宠物/成就/AI 模型/导航样式等
静态目录下发 *_en 英文字段，前端英文模式优先选 *_en、中文模式原样。
中文口径不变（原字段一字不动），新增字段向后兼容（App 不读不受影响）。
用户自创内容（自定义宠物名、管理员改过的商品名）不译：*_en 为空回退原文。
纯目录断言，不连数据库。"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CJK = re.compile(r'[一-鿿]')


def assert_en(case, zh, en, what):
    case.assertTrue(zh, f'{what} 中文原文为空')
    case.assertTrue(en, f'{what} 缺英文: {zh!r}')
    case.assertIsNone(CJK.search(en), f'{what} 英文含中文: {en!r}')


class MallCatalogI18nTest(unittest.TestCase):
    def test_goods_name_desc_en(self):
        from routes.mall_routes import CATALOG
        self.assertGreaterEqual(len(CATALOG), 13)
        for g in CATALOG:
            assert_en(self, g['name'], g.get('name_en'), f"商品{g['id']} name")
            assert_en(self, g['desc'], g.get('desc_en'), f"商品{g['id']} desc")

    def test_nav_style_goods_en(self):
        from routes.mall_routes import CATALOG
        nav = [g for g in CATALOG if g['type'] == 'nav_style']
        self.assertEqual(len(nav), 4)
        for g in nav:
            self.assertIn('Nav bar', g['name_en'])

    def test_reason_labels_en(self):
        from routes.mall_routes import REASON_LABELS, REASON_LABELS_EN
        for k, zh in REASON_LABELS.items():
            assert_en(self, zh, REASON_LABELS_EN.get(k), f'账单标签 {k}')

    def test_admin_renamed_goods_not_translated(self):
        # 管理员改过的商品名是用户内容：name_en 必须清空，不许张冠李戴
        from routes.mall_routes import _goods_from_db, CATALOG

        class Cur:
            def execute(self, *a):
                pass

            def fetchall(self):
                base = CATALOG[0]
                return [{'id': base['id'], 'name': '管理员改的名字',
                         'desc': base['desc'], 'cost': 1, 'type': base['type'],
                         'value': 0, 'icon': '', 'image': None,
                         'sku': base['sku']}]

            def fetchone(self):
                return {'c': 1}

        goods = _goods_from_db(Cur())
        self.assertEqual(goods[0]['name'], '管理员改的名字')
        self.assertFalse(goods[0].get('name_en'))
        # 没改的 desc 仍带英文
        self.assertTrue(goods[0].get('desc_en'))


class PetCatalogI18nTest(unittest.TestCase):
    def test_pets_en(self):
        from routes.pet_routes import PET_CATALOG
        self.assertEqual(len(PET_CATALOG), 6)
        for c in PET_CATALOG:
            assert_en(self, c['default_name'], c.get('default_name_en'),
                      f"宠物 {c['species']} default_name")
            assert_en(self, c['kind'], c.get('kind_en'),
                      f"宠物 {c['species']} kind")

    def test_personality_presets_en(self):
        from routes.pet_routes import PERSONALITY_PRESETS
        for p in PERSONALITY_PRESETS:
            assert_en(self, p['label'], p.get('label_en'), f"性格 {p['id']}")
            assert_en(self, p['desc'], p.get('desc_en'), f"性格说明 {p['id']}")

    def test_mood_and_feed_labels_en(self):
        from routes.pet_routes import mood_of, feed_log_label_en
        for state in ({'mood': 90}, {'mood': 50}, {'mood': 10}):
            m = mood_of(state)
            assert_en(self, m['label'], m.get('label_en'), '心情 label')
            assert_en(self, m['desc'], m.get('desc_en'), '心情 desc')
        for source, ref in (('checkin', ''), ('focus', ''), ('plan', ''),
                            ('interact', 'x:tap'), ('interact', 'x:sleep')):
            en = feed_log_label_en(source, ref)
            self.assertTrue(en and not CJK.search(en),
                            f'喂养标签 {source}/{ref}: {en!r}')


class AchievementI18nTest(unittest.TestCase):
    def test_achievements_en(self):
        from achievements import ACHIEVEMENTS, TIER_LABELS, TIER_LABELS_EN
        self.assertGreaterEqual(len(ACHIEVEMENTS), 12)
        for a in ACHIEVEMENTS:
            assert_en(self, a['name'], a.get('name_en'), f"成就 {a['key']}")
            assert_en(self, a['description'], a.get('description_en'),
                      f"成就说明 {a['key']}")
            # 单位英文可为空串（如「个」），但字段必须下发
            self.assertIn('unit_en', a)
            self.assertIsNone(CJK.search(a['unit_en']))
        for tier, zh in TIER_LABELS.items():
            assert_en(self, zh, TIER_LABELS_EN.get(tier), f'档位 {tier}')

    def test_level_title_en(self):
        from utils import level_for_score
        for score in (0, 100, 300, 600, 1000):
            lv = level_for_score(score)
            assert_en(self, lv['title'], lv.get('title_en'),
                      f"等级 {lv['level']}")


class AiModelI18nTest(unittest.TestCase):
    def test_models_en(self):
        from ai_user_settings import AI_MODELS, CAPABILITY_LABELS, \
            CAPABILITY_LABELS_EN
        for m in AI_MODELS:
            assert_en(self, m['name'], m.get('name_en'), f"模型 {m['id']}")
            assert_en(self, m['desc'], m.get('desc_en'), f"模型说明 {m['id']}")
        for k, zh in CAPABILITY_LABELS.items():
            assert_en(self, zh, CAPABILITY_LABELS_EN.get(k), f'能力 {k}')


if __name__ == '__main__':
    unittest.main()
