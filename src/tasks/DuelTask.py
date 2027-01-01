import re
import random
from functools import lru_cache
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from ok.feature.Box import Box, relative_box

from src.tasks.BaseBattleTask import BaseBattleTask

DUEL_RANKS = ["一段", "二段", "三段", "四段", "五段", "六段", "七段", "八段", "九段", "名仕"]


class DuelTask(BaseBattleTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "周常-斗技"
        self.description = "名仕以下挂机，并且至少达到了轮训选式神的模式，自动点击自动上阵第一次打请手动设置好上阵顺序，如果长时间没有玩过斗技，请先手动玩一次斗技，消除弹窗"
        self.rank = 0 #斗技分数
        self.rank_num = 0 #斗技段数
        self.default_config.update({
            "Duel":"一段"
        })
        self.config_type.update({
            "Duel": {
                "type": "drop_down",
                "options": ["一段", "二段", "三段", "四段", "五段", "六段", "七段", "八段", "九段", "名仕"],
            },
        })
        self.config_description.update({
            "Duel":"此参数如果不是一段，那么就会一直挂机打斗技直到到达这个段数",
            "AttackNumber":"如果下方斗技参数是一段，那么就会按照战斗次数来检测打斗技的次数，如果你是每周拿斗技积分换蓝票，很适合用这个参数"
        })

        self.green = {
            1: (0.24, 0.56, 0.26, 0.64),
            2: (0.38, 0.52, 0.40, 0.57),
            3: (0.51, 0.51, 0.53, 0.56),
            4: (0.64, 0.52, 0.66, 0.57),
            5: (0.78, 0.58, 0.80, 0.65),
            6: (0.51, 0.69, 0.53, 0.73),
        }

    # 原始模板按 2560×1440 截取。两个按钮在不同客户端的字号变化不一致。
    _AUTO_BUTTONS = {
        "Duel_Auto_Choose": ("Duel_Auto_Choose_2560x1440_60_244.png",
                             (0, 0.13, 0.08, 0.27), range(98, 105)),
        "Duel_Auto_Battle": ("Duel_Auto_Battle_2560x1440_70_1291.png",
                             (0, 0.74, 0.13, 0.99), (*range(83, 89), 90, 95, 100, 102)),
    }

    @staticmethod
    @lru_cache(maxsize=2)
    def _auto_original(name):
        filename = DuelTask._AUTO_BUTTONS[name][0]
        path = Path(__file__).resolve().parents[2] / "assets" / "templates" / filename
        image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"无法读取斗技模板 {filename}")
        return image

    @staticmethod
    @lru_cache(maxsize=8)
    def _auto_templates(name, width, height):
        original = DuelTask._auto_original(name)
        base = min(width / 2560, height / 1440)
        # 轻微平滑减小缩放插值差异，极小窗口减弱平滑以保留笔画。
        sigma = min(0.85, height / 420)
        templates = []
        for percent in DuelTask._AUTO_BUTTONS[name][2]:
            scale = base * percent / 100
            if min(original.shape[:2]) * scale < 8:
                continue
            method = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
            image = cv2.resize(original, None, fx=scale, fy=scale, interpolation=method)
            templates.append(cv2.GaussianBlur(image, (5, 5), sigma))
        return templates, sigma

    def _auto_button(self, frame, name):
        h, w = frame.shape[:2]
        search = relative_box(w, h, *self._AUTO_BUTTONS[name][1], name="search_" + name)
        area = frame[search.y:search.y + search.height, search.x:search.x + search.width, :3]
        if not area.size:
            return None
        templates, sigma = self._auto_templates(name, w, h)
        area = cv2.GaussianBlur(area, (5, 5), sigma)
        best = None
        for icon in templates:
            ih, iw = icon.shape[:2]
            if ih > area.shape[0] or iw > area.shape[1]:
                continue
            scores = cv2.matchTemplate(area, icon, cv2.TM_CCOEFF_NORMED)
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if score >= 0.8 and (best is None or score > best.confidence):
                best = Box(search.x + x, search.y + y, iw, ih, score, name)
        self.draw_boxes(search.name, [search], "blue")
        self.draw_boxes(name, [best] if best else [], "red")
        return best

    def _enable_duel_auto(self):
        # 匹配对手的耗时不固定。等待期间也检查战斗状态，避免错过直接开战的情况。
        next_ocr = 0

        def detect():
            nonlocal next_ocr
            frame = self.frame
            if frame is None:
                return None
            if check_choose:
                button = self._auto_button(frame, "Duel_Auto_Choose")
                if button:
                    return button
            manual = self._auto_button(frame, "Duel_Auto_Battle")
            if manual:
                return manual
            if monotonic() >= next_ocr:
                h, w = frame.shape[:2]
                if self.ocr(match=re.compile(r"^\s*(自动|普攻|妖术)\s*$"), threshold=0.8,
                            frame=frame, box=relative_box(w, h, 0, 0.85, 0.13, 1)):
                    return "auto"
                next_ocr = monotonic() + 1
            return None

        for check_choose in (True, False):
            found = self.wait_until(detect, time_out=120, settle_time=0.5)
            if not found:
                self.log_warning("斗技等待超时，未确认战斗模式，转入结算检测")
                return False
            if isinstance(found, str):
                self.log_info("斗技已开启自动战斗")
                return True
            is_manual = found.name == "Duel_Auto_Battle"
            action = "手动切换为自动" if is_manual else "自动上阵"
            self.log_info(f"斗技{action}，模板 {found.width}×{found.height}，匹配度 {found.confidence:.3f}")
            self.click_box(found, after_sleep=0.3)
            if is_manual:
                return True

    def _current_rank_idx(self):
        """OCR 检测当前段位，返回段位索引，识别不到返回 -1。"""
        res = self.wait_ocr(match=re.compile("|".join(DUEL_RANKS)),
                            time_out=3,
                            box=self.box_of_screen(0.42, 0.58, 0.58, 0.74),
                            raise_if_not_found=False)
        if res:
            text = "".join(r.name for r in res)
            for i, rank in enumerate(DUEL_RANKS):
                if rank in text:
                    return i
        return -1

    def run(self):
        self.group, self.team = self._parse_preset(self.config["Preset Team"])
        self.is_sleep, self.count_range, self.time_range = self._random_sleep(self.config["RandomSleep"])
        self.in_home_and_back()
        if self.config["Preset Enable"]:
            self.SwitchSoul_by_num(self.group, self.team)

        self.duel_page()
        self.battle()
    def duel_page(self):
        self.into_town()
        if self.wait_click_feature('Duel', threshold=0.8,
                                          time_out=6, box=self.box_of_screen(0.57, 0.16, 0.65, 0.34),
                                          raise_if_not_found=False):
            self.log_warning("进入斗技")
            self.sleep(1)
        else:
            self.log_warning("没找到斗技")
            return False
        self.click_rect_random((0.3, 0.05, 0.7, 0.18))#长时间不进入消除弹窗
    def Find_finish(self, battle_time, success_box='Battle_Success'):
        """
        等待战斗结束并处理结算画面。

        Returns:
            1  战斗成功
            2  战斗失败
            3  超时
        """
        result = 1
        def check():
            nonlocal result
            if self.wait_feature('Battle_Success', threshold=0.9,
                                               box=self.B('success_box'),
                                                raise_if_not_found=False, time_out=1,):
                self.sleep(0.2)
                self.click_rect_random((0.1, 0.1, 0.9, 0.47))
                if res1 := self.find_one('Battle_Success', threshold=0.9,
                                                          box=self.B('success_box')):
                    self.click_rect_random((0.1, 0.1, 0.9, 0.47))
                    self.sleep(0.5)
                    self.log_info("第一次没点到")
                    return True
                else:
                    self.log_info("第一次点到")
                    return True

            if self.wait_feature('Battle_Failure', threshold=0.9,
                                               box=self.B('success_box'),
                                                raise_if_not_found=False, time_out=1,):
                self.sleep(0.2)
                self.click_rect_random((0.1, 0.1, 0.9, 0.47))
                if res1 := self.find_one('Battle_Failure', threshold=0.9,
                                                          box=self.B('success_box')):
                    self.click_rect_random((0.1, 0.1, 0.9, 0.47))
                    self.sleep(0.5)
                    self.log_info("第一次没点到")
                    return True
                else:
                    self.log_info("第一次点到")
                    return True

        if self.wait_until(check, time_out=battle_time, settle_time=0, raise_if_not_found=False):
            return result

        self.log_warning("战斗结束超时")
        return 3
    def battle(self):
        if self.is_sleep:
            self.next_sleep_count = random.randrange(*(self.count_range))
        target = self.config["Duel"]
        target_idx = DUEL_RANKS.index(target) if target in DUEL_RANKS else 0
        self.log_info(f"目标段位:{target}, 模式:{'按次数' if target_idx == 0 else '按段数'}")
        self.count = 1
        while True:
            if target_idx == 0:
                if self.count > self.AttackNumber:
                    break
            else:
                cur_idx = self._current_rank_idx()
                if cur_idx >= target_idx:
                    self.log_info(f"已达到目标段位 {target}，停止斗技")
                    break
            for i in range(3):
                if self.wait_ocr(match=re.compile("斗技"),
                                        time_out=3,
                                        box=self.box_of_screen(0, 0, 0.2, 0.2),
                                        raise_if_not_found=False, ):
                    self.log_info(f"进入战斗准备页面")
                    break
                else:
                    self.click_rect_random((0.44, 0.17, 0.55, 0.27))
                for i in range(5):
                    if not (res:=self.wait_ocr(match=re.compile("|".join(DUEL_RANKS)),
                             time_out=3,
                             box=self.box_of_screen(0.42, 0.58, 0.58, 0.74),
                             raise_if_not_found=False,)):
                        self.click_rect_random((0.24, 0.16, 0.77, 0.32))
                        self.sleep(1)
                        self.log_info("可能有弹窗")
                    self.log_info(f"当前的段位为{res}")
                    break
            self.sleep(1)
            self.click_rect_random((0.92, 0.81, 0.95, 0.88)) #start
            if self._enable_duel_auto() and self.GreenNum != 0:
                self.log_info("进入绿标")
                self.click_rect_random(self.green[self.GreenNum])
            if self.Find_finish(self.BattleTime) != 1:
                self.Back_Home()
                return False
            self.log_info(f"{self.count}次斗技战斗结束")
            self.count += 1
            if self.is_sleep:
                self.log_info(f"会在第{self.next_sleep_count}次休息")
                if self.count >= self.next_sleep_count:
                    self.next_sleep_count = self.count + random.randrange(*(self.count_range))
                    a = random.randrange(*(self.time_range))
                    self.log_info(f"第 {self.count} 次斗技结束,休息{a}秒，下次休息{self.next_sleep_count}")
                    self.sleep(a)
        self.Back_Home()
        return True




