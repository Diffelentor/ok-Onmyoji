from src.tasks.BuffBattleTask import BuffBattleTask


class KilingTask(BuffBattleTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "战斗-契灵"
        self.description = "从探索地图进入契灵，点击探查后战斗，并按次数循环"

    def run(self):
        self.in_home_and_back()
        self.count = 1
        self.group, self.team = self._parse_preset(self.config["Preset Team"])
        if self.config["Preset Enable"]:
            self.SwitchSoul_by_num(self.group, self.team)

        while self.count <= self.AttackNumber:
            if not self.kiling_page():
                return False

            if self.count == 1:
                self.log_info("检测是否为自动")
                self.change_auto(self.green, self.GreenNum)
            else:
                self.click_green(self.GreenNum)

            result = self.Find_finish(self.BattleTime)
            if result == 2:
                self.log_warning("战斗失败")
                return False
            if result == 3:
                self.log_warning("战斗超时")
                return False

            self.log_info(f"第 {self.count} 次契灵战斗结束 总共{self.AttackNumber}")
            self.sleep(2)
            self.count += 1
            self.trigger_count += 1

        self.Back_Home()
        return True

    def kiling_page(self):
        # 战斗结算后通常直接回到契灵探查页，后续轮次优先直接探查。
        if self.count > 1 and self.click_probe():
            return True

        self.into_explore()
        if self.config["Buff Enable"] and self.count == 1:
            if not self.open_buff(self.config.get("Buff Enable", [])):
                self.log_info("not open buff")

        if not self.wait_click_feature(
                'Kiling_Entry',
                threshold=0.7,
                box=self.B('bottom'),
                raise_if_not_found=False,
                time_out=6,
                after_sleep=1):
            self.log_warning("找不到契灵入口 Kiling_Entry")
            return False

        return self.click_probe()

    def click_probe(self):
        if not self.wait_click_feature(
                'Kiling_Probe',
                threshold=0.7,
                box=self.box_of_screen(0.02, 0.08, 0.98, 0.92),
                raise_if_not_found=False,
                time_out=6,
                after_sleep=2):
            self.log_warning("找不到探查按钮 Kiling_Probe")
            return False
        return True
