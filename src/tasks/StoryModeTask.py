import re
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from src.tasks.BaseBattleTask import BaseBattleTask


class StoryModeTask(BaseBattleTask):
    # 确认框也包含“跳过”字样，优先匹配完整按钮。
    BUTTONS = (
        ("confirm", "确认跳过"),
        ("skip", "跳过"),
        ("eye", "眼睛图标"),
        ("next", "推进剧情"),
        ("question", "剧情问号"),
        ("dialogue", "对话省略号"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "战斗-剧情模式"
        self.description = "从当前画面开始，自动推进和跳过剧情，优先挑战首领，再挑战普通怪，处理准备、自动战斗和结算。手动停止任务。"
        self.default_config = {"检测间隔(秒)": 0.5, "剧情匹配阈值": 0.85, "战败后停止": True}
        self.config_description = {
            "检测间隔(秒)": "每次检测后的等待时间，最短 0.2 秒",
            "剧情匹配阈值": "剧情图标的最低相似度，范围 0.70 至 1.00",
            "战败后停止": "关闭失败结算后停止，避免反复挑战",
        }
        self._templates = {}
        self._last_click = {}
        self._entry_attempts = 0
        self._entry_retry_at = 0
        self._phase = "剧情"

    def _load_templates(self):
        folder = Path(__file__).resolve().parents[2] / "assets" / "story_mode"
        for key, _ in self.BUTTONS:
            data = (folder / f"{key}.png").read_bytes()
            mat = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if mat is None:
                raise ValueError(f"无法读取剧情模板 {key}")
            self._templates[key] = mat

    @staticmethod
    def _small_icon_score(gray, template, x, y):
        # 半像素复核只放大候选区域，去掉容易混入背景的边缘。
        ih, iw = template.shape
        region = gray[max(0, y - 1):y + ih + 1, max(0, x - 1):x + iw + 1]
        detail = cv2.resize(region, None, fx=2, fy=2)
        target = cv2.resize(template, None, fx=2, fy=2)[2:-2, 2:-2]
        return cv2.minMaxLoc(cv2.matchTemplate(detail, target, cv2.TM_CCOEFF_NORMED))[1]

    def _button_candidate(self, frame, gray, key, icon, small):
        ih, iw = icon.shape[:2]
        template = cv2.cvtColor(icon, cv2.COLOR_BGR2GRAY)
        scores = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
        # 省略号可能同时出现多处。排除不合格的峰值后继续看下一处。
        for _ in range(8 if key == "dialogue" else 1):
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if score < (0.65 if small else self._threshold):
                break
            if key == "dialogue":
                scores[max(0, y - ih // 2):y + ih // 2 + 1,
                       max(0, x - iw // 2):x + iw // 2 + 1] = -1
                # 剧情是暗底白点，浅色聊天气泡的点比底色暗。
                patch = gray[y:y + ih, x:x + iw]
                dots = template >= 150
                if not dots.any() or patch[dots].mean() - patch[~dots].mean() < 55:
                    continue
            if small and score < self._threshold:
                score = self._small_icon_score(gray, template, x, y)
            if score < self._threshold:
                continue
            crop = frame[y:y + ih, x:x + iw, :3]
            if cv2.absdiff(crop, icon).mean() > (32 if small else 45):
                continue
            if key == "question":
                # 剧情问号为白色，章节“妖怪发现”的金色问号形状近似。
                bright = crop[crop.mean(axis=2) > 145]
                if not bright.size or np.ptp(bright.mean(axis=0)) > 35:
                    continue
            return x + iw // 2, y + ih // 2, score
        return None

    def _story_button(self, frame):
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        # 这组图采自约 800 像素高的窗口。小于半尺寸时只用实际比例和原图，
        # 避免继续缩小后将其他文字识别为“跳过”。
        scales = {1.0, h / 800}
        scales.update(h / base for base in (900, 1080) if h / base >= 0.5)
        for key, label in self.BUTTONS:
            original = self._templates[key]
            best = None
            for scale in sorted(scales, key=lambda s: abs(s - 1)):
                if scale > 3 or min(original.shape[:2]) * scale < 6:
                    continue
                small = scale < 0.5
                method = cv2.INTER_AREA if small else cv2.INTER_LINEAR
                icon = cv2.resize(original, None, fx=scale, fy=scale, interpolation=method)
                ih, iw = icon.shape[:2]
                if ih > h or iw > w:
                    continue
                hit = self._button_candidate(frame, gray, key, icon, small)
                if hit and (best is None or hit[2] > best[3]):
                    best = (label, *hit)
            if best:
                return best
        return None

    def _set_phase(self, phase):
        if phase != self._phase:
            self._phase = phase
            if phase != "等待开战":
                self._entry_attempts = 0
                self._entry_retry_at = 0
            self.log_info(f"剧情模式进入{phase}阶段")

    def _click_once(self, name, callback, cooldown=1.2):
        now = monotonic()
        if now - self._last_click.get(name, -100) >= cooldown:
            self._last_click[name] = now
            self.log_info(f"剧情模式点击{name}")
            callback()

    def _try_battle_entry(self, frame):
        # 沿用主线的全屏搜索顺序和阈值。等待开战时仍逐帧检测准备和结算。
        if monotonic() < self._entry_retry_at:
            return
        full = self.B("full")
        boss = self.find_one("Exploration_Final_Battle", box=full, threshold=0.65, frame=frame)
        target = boss or self.find_one("Exploration_Battle", box=full, threshold=0.7, frame=frame)
        if not target:
            if self._phase == "等待开战":
                self._set_phase("剧情")
            return
        if self._entry_attempts >= 3:
            return

        self._set_phase("等待开战")
        self._entry_attempts += 1
        label = "首领" if boss else "普通"
        self.log_info(f"剧情模式点击{label}战斗入口 ({self._entry_attempts}/3)")
        self.click_box(target, after_sleep=0)
        self._entry_retry_at = monotonic() + 5

    def _step(self, frame):
        def feature(name, box, threshold):
            return self.find_one(name, box=box, threshold=threshold, frame=frame)

        failure = feature("Battle_Failure", self.B("Battle_Failure"), 0.9)
        if failure:
            self._set_phase("战败")
            self._click_once("战败结算", lambda: self.click_box(failure, after_sleep=0.5))
            return not self.config["战败后停止"]
        if feature("Battle_Success", self.B("Battle_Success_Soul"), 0.9):
            self._set_phase("结算")
            self._click_once("胜利结算", lambda: self.click_battle_blank(after_sleep=0.5))
            return True
        finish = feature("Battle_Finish", self.B("Battle_Finish"), 0.8)
        if finish:
            self._set_phase("结算")
            self._click_once("奖励结算", lambda: self.click_box(finish, after_sleep=0.5))
            return True

        ready_box = self.box_of_screen(0.84, 0.71, 0.99, 0.97)
        ready = feature("Ready_Ocr", ready_box, 0.78)
        if not ready and self._phase != "战斗":
            labels = self.ocr(match=re.compile(r"^\s*准\s*备\s*$"), box=ready_box,
                              frame=frame, threshold=0.8)
            ready = labels[0] if labels else None
        if ready:
            self._set_phase("准备")
            self._click_once("准备", lambda: self.click_box(ready, after_sleep=0), 2)
            return True

        mode_box = self.box_of_screen(0.0, 0.85, 0.13, 1.0)
        manual = feature("Duel_Auto_Battle", mode_box, 0.85)
        modes = []
        if not manual:
            modes = self.ocr(match=re.compile(r"^\s*(手动|自动|普攻|妖术)\s*$"),
                             box=mode_box, frame=frame, threshold=0.7)
            manual = next((box for box in modes if box.name.strip() == "手动"), None)
            if modes and not manual:
                self._set_phase("战斗")
        if manual:
            self._set_phase("战斗")
            self._click_once("手动切换为自动", lambda: self.click_box(manual, after_sleep=0), 3)
            return True

        if self._phase in ("战斗", "结算", "准备") and not modes:
            if self.ocr(match=re.compile("点击.*(屏幕|继续)|轻触.*继续"),
                        box=self.box_of_screen(0.3, 0.83, 0.7, 1), frame=frame):
                self._set_phase("结算")
                self._click_once("结算继续", lambda: self.click_battle_blank(after_sleep=0.5))
                return True

        button = self._story_button(frame)
        if button:
            self._set_phase("剧情")
            label, x, y, score = button
            self._click_once(label, lambda: self.click(x, y, name=f"{label} {score:.3f}"),
                             0.8 if label == "对话省略号" else 1.2)
        elif not modes:
            self._try_battle_entry(frame)
        return True

    def run(self):
        self._load_templates()
        self._phase = "剧情"
        self._last_click.clear()
        self._entry_attempts = 0
        self._entry_retry_at = 0
        try:
            interval = float(self.config["检测间隔(秒)"])
            self._threshold = float(self.config["剧情匹配阈值"])
        except (ValueError, TypeError):
            self.log_error("检测间隔和剧情匹配阈值必须是数字")
            return False
        if not (0.2 <= interval <= 60 and 0.70 <= self._threshold <= 1.0):
            self.log_error("请检查检测间隔和剧情匹配阈值")
            return False
        self.log_info("剧情模式已开始，等待剧情按钮、战斗入口或战斗画面")
        while True:
            frame = self.next_frame()
            if frame is None:
                self.log_warning("无法获取游戏画面，停止剧情模式")
                return False
            if not self._step(frame):
                self.log_warning("战败，已停止剧情模式")
                return False
            self.sleep(interval)
