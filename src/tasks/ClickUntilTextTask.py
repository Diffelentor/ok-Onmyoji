from time import monotonic

from ok import BaseTask


class ClickUntilTextTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "其他-循环点击直到出现文字"
        self.description = "请先打开目标界面。按当前画面宽高比例点击，检测区域出现文字即停止。"
        self.default_config.update({
            "点击X": 0.899, "点击Y": 0.465,
            "检测左": 0.233, "检测上": 0.789,
            "检测右": 0.306, "检测下": 0.825,
            "点击间隔(秒)": 7.0, "最大点击次数": 60,
        })

    def run(self):
        c = self.config
        x, y = c["点击X"], c["点击Y"]
        left, top, right, bottom = c["检测左"], c["检测上"], c["检测右"], c["检测下"]
        interval, limit = c["点击间隔(秒)"], c["最大点击次数"]
        if not (0 <= x < 1 and 0 <= y < 1 and 0 <= left < right <= 1
                and 0 <= top < bottom <= 1 and interval > 0 and limit > 0):
            self.log_error("请检查坐标比例、检测范围、点击间隔和次数")
            return

        count = 0
        next_click = 0
        while True:
            frame = self.next_frame()
            if frame is None:
                self.log_error("未获取到游戏画面，停止点击")
                return
            height, width = frame.shape[:2]
            results = self.ocr(left, top, right, bottom, frame=frame)
            for box in results:
                if box.name and box.name.strip():
                    self.log_info(f"检测到文字「{box.name}」，已点击 {count} 次")
                    return

            if monotonic() >= next_click:
                if count >= limit:
                    self.log_warning(f"已点击 {count} 次，未检测到文字，停止点击")
                    return
                px, py = int(width * x), int(height * y)
                count += 1
                next_click = monotonic() + interval
                self.click(px, py, name=f"第 {count} 次 ({width}x{height})")
            remaining = next_click - monotonic()
            if remaining > 0:
                self.sleep(min(0.5, remaining))
