from src.feature_boxes import BOX
from src.tasks.BaseOmjTask import BaseOmjTask
from src.tasks.UtilizeTask import UtilizeTask


class DailyTask(BaseOmjTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "日常-签到"
        self.description = "签到，黑蛋"

    @staticmethod
    def _double_span(start, end):
        span = end - start
        low = start - span / 2
        if span >= 0.5:
            # 大范围按画面边界截断，避免把半屏弹窗检测直接铺满全屏。
            return max(0, low), min(1, end + span / 2)
        low = min(max(0, low), 1 - 2 * span)
        return round(low, 6), round(low + 2 * span, 6)

    def box_of_screen(self, x, y, to_x=1.0, to_y=1.0, width=0.0, height=0.0,
                      name=None, hcenter=False, vcenter=False, confidence=1.0):
        # 只影响签到实例。保留框架用显式宽高绘制的鼠标标记。
        if not width and not height:
            x, to_x = self._double_span(x, to_x)
            y, to_y = self._double_span(y, to_y)
        return super().box_of_screen(x, y, to_x, to_y, width, height,
                                     name, hcenter, vcenter, confidence)

    def B(self, name):
        if name == "Home_Sign":
            # 清单已在区域表中按两种庭院布局定位并放大，不能重复扩大。
            return super().box_of_screen(*BOX[name])
        return super().B(name)

    def run(self):
        if not self.in_home_and_back() and not self._home_menu_visible():
            self.log_warning("签到前无法确认庭院")
            return False
        sign_ok = self.Sign()
        if not sign_ok:
            # 已领过时清单入口可能消失。只在庭院菜单稳定可见时继续独立的后续步骤。
            if not self.wait_until(self._home_menu_visible, time_out=3, settle_time=0.5):
                self.log_warning("未确认已退出清单，停止结界和商店操作")
                return False
            self.log_warning("清单领取结果未确认，已在庭院，继续结界和商店")

        # 复用当前实例的寄养配置，执行器仍由签到控制，停止任务时一起停止。
        utilize = self.get_task_by_class(UtilizeTask)
        realm_ok = False
        if utilize is None:
            self.log_warning("未加载日常-寄养，跳过结界")
        elif not (utilize.config.get("KekkaiActivation") or utilize.config.get("KekkaiUtilize")):
            self.log_info("挂卡和寄养均未开启，跳过结界")
            realm_ok = True
        else:
            self.log_info("按日常-寄养配置处理结界")
            realm_ok = utilize.run_configured_kekkai()
            if not realm_ok:
                self.log_warning("结界步骤未全部完成，返回庭院后继续商店")
            if not self._home_menu_visible() and not self.Back_Home():
                self.log_warning("结界后无法返回庭院，停止进入商店")
                return False

        shop_ok = self.Gift_Shop_Sign()
        return sign_ok and realm_ok and shop_ok

    def Sign(self):
        """完成清单并确认退出到庭院。"""
        if not self.wait_click_feature('Home_Sign', threshold=0.7, box=self.B('Home_Sign'),
                                       raise_if_not_found=False, time_out=6, after_sleep=1):
            self.log_warning("找不到签到入口 Home_Sign")
            return False
        self.log_info("进入签到页面")
        if self.wait_click_feature('Sign_Button', threshold=0.7, box=self.B('Sign_Button'),
                                   raise_if_not_found=False, time_out=5, after_sleep=1):
            self.log_info("已点击一键完成")
            texts = self.wait_ocr(match='确认', box=self.B('ocr_confirm_dialog'),
                                  threshold=0.8, time_out=1)
            if texts:
                self.click_box(texts[0])
        else:
            self.log_info("未找到一键完成，可能已领取，尝试退出清单")

        back = self.wait_until(self._sign_result, time_out=40, settle_time=1)
        if not back:
            self.log_warning("清单弹窗处理超时或找不到返回按钮")
            return False
        self.click_box(back, after_sleep=1)
        if not self.wait_until(self._home_menu_visible, time_out=4, settle_time=0.3):
            if not self.in_home_and_back():
                self.log_warning("清单退出后未能确认庭院")
                return False
        self.log_info("已退出清单，返回庭院")
        return True

    def _sign_result(self):
        # 弹窗后面也能看到返回按钮。每帧优先处理一个弹窗，再等返回按钮稳定出现。
        for key in ('Daily_Sign_Success', 'Sign_Daily_Skip', 'Daily_New_Cancel', 'Battle_Finish'):
            box = self.box_of_screen(0.3, 0.3, 0.8, 0.8) if key == 'Battle_Finish' else self.B(key)
            if hit := self.find_one(key, threshold=0.7, box=box):
                self.click_box(hit, after_sleep=1)
                return None
        for text, region in (('跳过', 'ocr_skip_topright'), ('成功', 'Daily_Sign_Success')):
            if texts := self.ocr(box=self.B(region), match=text):
                self.click_box(texts[0], after_sleep=1)
                return None
        return self.find_one('Home_Button', threshold=0.7, box=self.B('Home_Button'))

    def _find_home_store(self):
        # 旧版招财猫在部分庭院皮肤中只有约 0.60。弱匹配必须与左邻阴阳寮同时出现。
        store = self.find_one('Home_Store', threshold=0.56, box=self.B('Home_Store'))
        if not store or store.confidence >= 0.7:
            return store
        lodge = self.find_one('YinYang_Lodge', threshold=0.78, box=self.B('YinYang_Lodge'))
        if lodge:
            sx, sy = store.center()
            lx, ly = lodge.center()
            if 0.13 * self.height <= sx - lx <= 0.18 * self.height and abs(sy - ly) < 0.07 * self.height:
                return store
        return None

    def Gift_Shop_Sign(self):
        """确认进入商店后领取每日免费礼包。"""
        store = self.wait_until(self._find_home_store, time_out=6, settle_time=0.4)
        if not store:
            self.log_warning("未识别到庭院商店入口，未领取礼包")
            return False
        self.log_info(f"点击商店，匹配度 {store.confidence:.3f}")
        self.click_box(store, after_sleep=1)
        if not self.wait_feature(['Gift_Store', 'Grocery_Store'], box=self.B('Gift_Store'),
                                 threshold=0.75, time_out=6, raise_if_not_found=False):
            self.log_warning("点击商店后未确认进入，停止领取礼包")
            return False

        claimed = self._claim_daily_gift()
        if not self.wait_click_feature('Home_Button', threshold=0.7, box=self.B('Home_Button'),
                                       raise_if_not_found=False, time_out=4, after_sleep=1):
            if not self.Back_Home():
                return False
        if claimed:
            self.log_info("礼包屋签到完成", notify=True)
        return claimed

    def _claim_daily_gift(self):
        if not self.wait_click_feature('Gift_Store', threshold=0.75, box=self.B('Gift_Store'),
                                       raise_if_not_found=False, time_out=2, after_sleep=1):
            if not self.ocr_and_click('礼包', box=self.B('Gift_Store')):
                self.log_warning("商店中未找到礼包屋")
                return False
        for key in ('Gift_Daily', 'Gift_Daily_Finish'):
            if not self.wait_click_feature(key, threshold=0.7, box=self.B(key),
                                           raise_if_not_found=False, time_out=6, after_sleep=1):
                self.log_warning(f"未找到 {key}，无法确认领取，可能已领取")
                return False

        reward = self.box_of_screen(0.35, 0.24, 0.65, 0.37)
        if not self.wait_feature('Gift_Finish', box=reward, threshold=0.75,
                                 time_out=3, raise_if_not_found=False):
            if not self.ocr_and_click(['获得', '奖励'], box=reward,
                                      time_out=2, raise_if_not_found=False):
                self.log_warning("未确认获得奖励")
                return False
        self.click_relative(0.2, 0.2, after_sleep=0.5)
        return True

    # ---------- 测试辅助方法 ----------

    def find_home_sign(self):
        """测试用：在当前帧中匹配 Home_Sign 模板"""
        return self.find_one('Home_Sign', threshold=0.6, box=self.B('Home_Sign'))
