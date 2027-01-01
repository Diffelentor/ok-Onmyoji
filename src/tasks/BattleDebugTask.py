from src.tasks.BaseBattleTask import BaseBattleTask


class BattleDebugTask(BaseBattleTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "战斗-调试战斗"
        self.description = "先打开挑战界面并设好自动战斗。胜利结算后重复点击触发点，战败或超时停止。"
        self.default_config = {
            "触发点X": 0.925,
            "触发点Y": 0.863,
            "AttackNumber": "2",
            "BattleTime": "180",
            "结算后等待(秒)": 2.0,
        }
        self.config_description = {
            "触发点X": "相对于画面宽度的比例",
            "触发点Y": "相对于画面高度的比例",
            "AttackNumber": "总战斗场数，包含首次点击",
            "BattleTime": "单场等待结算的最长时间（秒）",
            "结算后等待(秒)": "结算后等待界面恢复，再触发下一场",
        }

    def run(self):
        try:
            total, timeout = self.AttackNumber, self.BattleTime
            x, y = float(self.config["触发点X"]), float(self.config["触发点Y"])
            delay = float(self.config["结算后等待(秒)"])
            if not (total > 0 and timeout > 0 and 0 <= x < 1 and 0 <= y < 1 and 0 <= delay < float("inf")):
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            self.log_error("请检查触发点比例、战斗场数、超时和等待时间")
            return False

        for index in range(1, total + 1):
            frame = self.next_frame()
            if frame is None:
                self.log_error("未获取到游戏画面，停止触发")
                return False
            height, width = frame.shape[:2]
            px, py = int(width * x), int(height * y)
            self.log_info(f"第 {index}/{total} 场，触发点 ({px}, {py})，画面 {width}×{height}")
            self.click(px, py, name="调试战斗", after_sleep=1)
            result = self.Find_finish(timeout)
            if result != 1:
                reason = "战败" if result == 2 else "未确认结算"
                self.log_warning(f"第 {index} 场{reason}，停止触发")
                return False
            self.log_info(f"第 {index}/{total} 场胜利，结算完成")
            if index < total:
                self.sleep(delay)
        return True
