# -*- coding: utf-8 -*-
"""网页设置/消息/宠物对照 App 走查（2026-12-29，390+1280 mock 截图实证）。
① 会话置顶/免打扰菜单：Esc 关不掉（遮罩拦住全屏），键盘用户也开不了
   （只有右键/长按），置顶静音对键盘等于不存在。
② 设置搜索搜「宠物」没有结果，设置主页也没有宠物入口（App 宠物主页
   有性格/喂养，网页只能靠浮层长按进）。
③ 隐私「谁能给我发私信」：账号没加载出来时开关都禁用了、它还能改；
   保存中可连改；失败回滚到 auth 里的旧值而不是改前的值；
   1280 下标签折成「谁能给我发私/信」。
④ 设置子页写错段名（如 /settings/foobar）是整页空白、没出路。
⑤ 宠物浮层长按菜单：Esc 只在浮层聚焦时有效，鼠标长按后按 Esc 关不掉。
跑法：python3 -m pytest tests/test_web_walk5_1229.py -v（无需 DB）
"""
import os, re, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f: return f.read()

class ConvMenuKeyboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.src = read('doctmanage','src','views','Messages.vue')
    def test_esc_closes_conv_menu(self):
        self.assertRegex(self.src, r"Escape[\s\S]{0,200}convMenu = null|convMenu[\s\S]{0,200}Escape")
    def test_keyboard_can_open_conv_menu(self):
        # Shift+F10 / Menu 键开置顶静音菜单
        self.assertIn('openConvMenuKey', self.src)

class SettingsPetEntryTest(unittest.TestCase):
    def test_search_finds_pet(self):
        src = read('doctmanage','src','utils','webSettings.js')
        self.assertRegex(src, r"title: '宠物'[^}]*path: '/zhiyu/pet'")
    def test_home_has_pet_entry(self):
        src = read('doctmanage','src','views','Settings.vue')
        self.assertRegex(src, r"key: 'pet'[^}]*path: '/zhiyu/pet'")

class DmPermissionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.src = read('doctmanage','src','views','Settings.vue')
    def test_select_disabled_on_load_error_or_saving(self):
        m = re.search(r'<select[^>]*v-model="privacy\.dm_permission"[^>]*>', self.src)
        self.assertIsNotNone(m)
        self.assertIn(':disabled', m.group(0))
        self.assertIn('accountLoadError', m.group(0))
    def test_rollback_to_value_before_change(self):
        # 不许拿 auth.user 里的旧值当回滚目标（连改两次会回滚过头）
        self.assertNotIn("const dmPrev = (this.auth.user", self.src)
        self.assertIn('dmSaved', self.src)
    def test_label_not_wrapped(self):
        self.assertRegex(self.src, r'\.dm-row[^{]*\{[^}]*flex-wrap:\s*nowrap|\.dm-label[^{]*\{[^}]*white-space:\s*nowrap')

class UnknownSectionTest(unittest.TestCase):
    def test_unknown_section_not_blank(self):
        src = read('doctmanage','src','views','Settings.vue')
        self.assertIn('sectionKnown', src)
        self.assertIn('没有这个设置页', src)

class PetMenuEscTest(unittest.TestCase):
    def test_global_esc_closes_pet_menu(self):
        src = read('doctmanage','src','components','ToolBall.vue')
        # 全局 keydown 里处理 Escape 关菜单，不只靠浮层自身聚焦
        self.assertRegex(src, r"onActivity\(e\) \{[\s\S]{0,400}Escape[\s\S]{0,200}menuOpen = false")

if __name__ == '__main__':
    unittest.main()
