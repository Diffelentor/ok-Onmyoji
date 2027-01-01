from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from ok.feature.Box import relative_box

from src.tasks.BaseOmjTask import BaseOmjTask


class CourtyardTask(BaseOmjTask):
    # 庭院入口会随皮肤和角色位置变化。弹窗和返回只在对应页面查找。
    REGIONS = {
        "entry": (0, 0, 1, 1),
        "complete": (0.5, 0.45, 1, 1),
        "close": (0.45, 0, 1, 0.55),
        "success": (0, 0, 1, 0.55),
        "back": (0, 0, 0.18, 0.2),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "休闲-庭院事务"
        self.description = "从庭院的清单图标进入，点击一键完成，逐个处理领取提示后返回庭院。"

    @staticmethod
    @lru_cache(maxsize=15)
    def _template(key, height):
        path = Path(__file__).resolve().parents[2] / "assets" / "courtyard" / f"{key}.png"
        image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"无法读取庭院事务模板 {key}")
        # 五张原图来自约 960 像素高的游戏画面，按实际截图等比缩放。
        scale = height / 960
        method = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
        icon = cv2.resize(image, None, fx=scale, fy=scale, interpolation=method)
        # 小窗口的清单很小，去掉缩放时容易混入背景的一圈像素。
        return icon[1:-1, 1:-1] if key == "entry" and scale < 0.65 else icon

    def _find(self, key):
        frame = self.frame
        if frame is None:
            return None
        h, w = frame.shape[:2]
        if h < 240 or w < 320:
            return None
        box = relative_box(w, h, *self.REGIONS[key])
        icon = self._template(key, h)
        hit = self.find_one("Courtyard_" + key, box=box, threshold=0.8,
                            frame=frame, template=icon, use_gray_scale=True)
        if hit:
            patch = frame[hit.y:hit.y + hit.height, hit.x:hit.x + hit.width, :3]
            if cv2.absdiff(patch, icon).mean() <= 40:
                return hit
        return None

    def _process_result(self):
        # 背景返回键在弹窗出现时仍可能可见，每处理一个弹窗就重新计时。
        for key, label in (("close", "关闭弹窗"), ("success", "领取成功")):
            button = self._find(key)
            if button:
                self.log_info(f"庭院事务{label}，匹配度 {button.confidence:.3f}")
                self.click_box(button, after_sleep=1)
                return None
        return self._find("back")

    def run(self):
        entry = self.wait_until(lambda: self._find("entry"), time_out=6, settle_time=0.3)
        if not entry:
            self.log_warning("未找到庭院事务清单图标，请从庭院开始")
            return False
        self.click_box(entry, after_sleep=0.6)
        complete = self.wait_until(lambda: self._find("complete"), time_out=8, settle_time=0.3)
        if not complete:
            self.log_warning("未找到一键完成，可能已领取，保留当前页面")
            return False
        self.log_info("庭院事务点击一键完成")
        self.click_box(complete, after_sleep=1)

        back = self.wait_until(self._process_result, time_out=45, settle_time=2)
        if not back:
            self.log_warning("庭院事务弹窗处理超时或未找到返回箭头")
            return False
        self.click_box(back, after_sleep=0.6)
        if not self.wait_until(lambda: self._home_menu_visible() or self._find("entry"),
                               time_out=8, settle_time=0.3):
            self.log_warning("已点击返回，但尚未确认回到庭院")
            return False
        self.log_info("庭院事务完成，已返回庭院")
        return True
