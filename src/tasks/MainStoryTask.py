import re

from ok.feature.Box import Box
from src.tasks.BuffBattleTask import BuffBattleTask


class MainStoryTask(BuffBattleTask):
    CHAPTER_WINDOW = (0.824, 0.219, 0.989, 0.767)
    SCROLL_START_RATIO = (0.5, 1 / 3)
    SCROLL_END_RATIO = (0.5, 2 / 3)
    NUDGE_START_RATIO = (0.5, 0.45)
    NUDGE_END_RATIO = (0.5, 0.55)
    SCROLL_DURATION = 2.0
    NUDGE_DURATION = 3.0
    SWIPE_SETTLE_SECONDS = 2.5
    CHAPTER_MAX = 28
    CHAPTER_MAX_SWIPES = 20
    CHINESE_DIGITS = "零一二三四五六七八九"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.name = "战斗-主线"
        self.current_chapter = 28
        self.current_chapter_name = self._to_chinese_number(self.current_chapter)
        self.default_config.update({
            "UserStatus": "队长",
            "Friend 1": "",
            "Friend 2": "",
            "FindMode": "好友",
            "章数": "28",
            "单人按整轮挑战": False,
            "跳过不匹配章节": True,
            "问号匹配阈值": "0.75",
        })
        self.config_description.update({
            "UserStatus": "队伍角色：队长创建的队伍，队员加入队伍，单人独自挑战。",
            "Friend 1": "邀请几位就填几位，不邀请请不要填写",
            "Lock Team Enable":"困28的锁阵容为自动轮换，在使用之前请务必设置好自动轮换，任务会自动打开",
            "章数": "要挑战的困难探索章节，支持 1-4,5,8-10 或 2-8.10-25，按章号升序挑战。",
            "AttackNumber": "默认按每章战斗次数计数。开启单人整轮模式后，此值表示完整轮数。",
            "单人按整轮挑战": "单人模式按顺序通关所选章节后再开始下一轮。若要挑战全部章节，请关闭跳过不匹配章节。",
            "跳过不匹配章节": "开启后只挑战奖励槽有问号的章节，包含第28章。",
            "问号匹配阈值": "问号图模板匹配置信度，默认 0.75。",

        })
        self.config_type.update({
            "UserStatus": {
                "type": "drop_down",
                "options": ["队长", "队员", "单人"],
            },
            "FindMode": {
                "type": "drop_down",
                "options": ["好友", "跨区", "寮友"],
            },
        })
    def run(self):
        self.in_home_and_back()
        if self.config["Preset Enable"]:
            self.group, self.team = self._parse_preset(self.config["Preset Team"])
            self.SwitchSoul_by_num(self.group, self.team)

        if self.config["UserStatus"] == "队员":
            if not self.wait_click_feature('Home_Explore', threshold=0.7,
                                           box=self.B('Home_Explore'),
                                           raise_if_not_found=False, time_out=6, after_sleep=1):
                self.log_warning("找不到探索 Home_Sign")

            if self.open_buff(self.config.get("Buff Enable", [])):
                self.log_info("open buff")
            else:
                self.log_info("not open buff")

            self.log_info("进入战斗")
            if self.Member_battle():
                return True
            else:
                return False

        try:
            chapters = self._parse_chapter_spec(self.config.get("章数", "28"))
        except ValueError as error:
            self.log_warning(f"章数配置错误: {error}")
            return False

        single_mode = self.config["UserStatus"] == "单人"
        by_round = single_mode and self.config.get("单人按整轮挑战", False)
        rounds = self.AttackNumber if by_round else 1
        if rounds < 1:
            self.log_warning("轮数必须大于零")
            return False
        for index in range(rounds * len(chapters)):
            current_round, position = divmod(index, len(chapters))
            chapter = chapters[position]
            if index > 0 and not single_mode:
                self.in_home_and_back()
                self.sleep(1)

            chapter_name = self._to_chinese_number(chapter)
            if index > 0 and single_mode and not self._ensure_in_exploration_interface():
                if by_round:
                    self.log_warning(f"第{chapter_name}章开始前无法恢复探索界面，停止本轮")
                    return False
                self.log_warning(f"第{chapter_name}章开始前无法恢复探索界面，跳过该章节")
                continue
            if by_round:
                self.log_info(f"第 {current_round + 1}/{rounds} 轮，开始挑战第{chapter_name}章")
            else:
                self.log_info(f"开始挑战第{chapter_name}章，每章挑战 {self.AttackNumber} 次")
            in_explore = single_mode and index > 0
            for attempt in range(2):
                page_result = self.Exploration_page(
                    chapter,
                    check_question_gate=self.config.get("跳过不匹配章节", True),
                    already_in_explore=in_explore,
                )
                if (page_result and page_result != "unlocated") or not single_mode or attempt or not self._ensure_in_exploration_interface():
                    break
                in_explore = True
            if page_result == "unlocated":
                self.log_warning(f"第{chapter_name}章定位失败，跳过，问号状态未知")
                continue
            if page_result == "skip":
                self.log_warning(f"第{chapter_name}章未通过问号图检查，跳过")
                continue
            if not page_result:
                self.log_warning("Exploration_page 失败")
                return False

            if self.config["UserStatus"] == "队长":
                if not self.Leader_page():
                    self.log_warning("Leader_page 失败")
                    return False
                if not self.Invitation():
                    self.log_warning("Invitation 失败")
                    return False
                if not self.Leader_battle():
                    return False
            elif self.config["UserStatus"] == "单人":
                if not self.Alone_battle(return_home=False):
                    self.log_warning(f"第{chapter_name}章单人战斗失败")
                    return False
                if index + 1 == rounds * len(chapters) and not self._ensure_in_exploration_interface():
                    self.log_warning(f"第{chapter_name}章已完成，未能返回探索列表")
                    return False

        return True

    @classmethod
    def _to_chinese_number(cls, number):
        if number <= 0 or number >= 100:
            raise ValueError(f"章节编号超出范围: {number}")
        if number < 10:
            return cls.CHINESE_DIGITS[number]
        if number == 10:
            return "十"
        if number < 20:
            return "十" + cls.CHINESE_DIGITS[number % 10]
        tens, ones = divmod(number, 10)
        return cls.CHINESE_DIGITS[tens] + "十" + (cls.CHINESE_DIGITS[ones] if ones else "")

    @classmethod
    def _chapter_label(cls, number):
        return f"第{cls._to_chinese_number(number)}章"

    @classmethod
    def _parse_chapter_spec(cls, spec):
        text = str(spec if spec is not None else "").strip()
        if not text:
            text = "28"
        for source, target in (
            ("，", ","),
            (".", ","),
            ("。", ","),
            ("·", ","),
            ("•", ","),
            ("、", ","),
            ("；", ","),
            (";", ","),
            ("～", "-"),
            ("~", "-"),
            ("—", "-"),
            ("－", "-"),
        ):
            text = text.replace(source, target)

        chapters = set()
        for part in text.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                bounds = [value.strip() for value in part.split("-")]
                if len(bounds) != 2 or not all(bounds):
                    raise ValueError(f"无效区间: {part}")
                start, end = map(int, bounds)
                if start < 1 or end < 1 or start > cls.CHAPTER_MAX or end > cls.CHAPTER_MAX:
                    raise ValueError(f"章节必须在 1-{cls.CHAPTER_MAX} 之间: {part}")
                step = 1 if start <= end else -1
                chapters.update(range(start, end + step, step))
            else:
                chapter = int(part)
                if chapter < 1 or chapter > cls.CHAPTER_MAX:
                    raise ValueError(f"章节必须在 1-{cls.CHAPTER_MAX} 之间: {part}")
                chapters.add(chapter)
        if not chapters:
            raise ValueError("没有有效的章节")
        return sorted(chapters)

    def _chapter_box(self):
        return self.box_of_screen(*self.CHAPTER_WINDOW)

    def _chapter_window_point(self, relative_x, relative_y):
        box = self._chapter_box()
        frame_height, frame_width = self.frame.shape[:2]
        x = (box.x + box.width * relative_x) / frame_width
        y = (box.y + box.height * relative_y) / frame_height
        return x, y

    def _scroll_points(self):
        forward_start = self._chapter_window_point(*self.SCROLL_START_RATIO)
        forward_end = self._chapter_window_point(*self.SCROLL_END_RATIO)
        return forward_start, forward_end

    def _nudge_points(self):
        forward_start = self._chapter_window_point(*self.NUDGE_START_RATIO)
        forward_end = self._chapter_window_point(*self.NUDGE_END_RATIO)
        return forward_start, forward_end

    def _chapter_ocr_pattern(self, chapter=None):
        if chapter is None:
            return re.compile(r"第\s*[一二三四五六七八九十]+\s*章")
        chars = r"\s*".join(re.escape(char) for char in self._to_chinese_number(chapter))
        return re.compile(rf"第\s*{chars}\s*章")

    @classmethod
    def _parse_chinese_chapter_number(cls, text):
        compact = re.sub(r"\s+", "", str(text))
        match = re.search(r"第([一二三四五六七八九十]+)章", compact)
        if not match:
            return None
        value = match.group(1)
        if "十" in value:
            tens_text, ones_text = value.split("十", 1)
            tens = cls.CHINESE_DIGITS.index(tens_text[-1]) if tens_text else 1
            ones = cls.CHINESE_DIGITS.index(ones_text[-1]) if ones_text else 0
            return tens * 10 + ones
        if len(value) == 1 and value in cls.CHINESE_DIGITS:
            return cls.CHINESE_DIGITS.index(value)
        return None

    def _visible_chapter_entries(self, stage=None):
        results = self.ocr(
            match=self._chapter_ocr_pattern(),
            box=self._chapter_box(),
            threshold=0.3,
        )
        entries = []
        highest = 0
        for result in sorted(results, key=lambda box: box.y):
            chapter = self._parse_chinese_chapter_number(result.name)
            if chapter is None or chapter > self.CHAPTER_MAX:
                continue
            if chapter <= highest:
                continue
            entries.append((chapter, result))
            highest = chapter
        if stage:
            self.log_info(f"{stage}可见章节：{[chapter for chapter, _ in entries]}")
        return entries

    def _click_visible_chapter(self, chapter, entries):
        result = next((box for number, box in entries if number == chapter), None)
        if result is None:
            return False
        self.click_rect_random(result, after_sleep=1)
        self.log_info(
            f"识别并点击 {self._chapter_label(chapter)}：{result.name}"
        )
        self.current_chapter = chapter
        self.current_chapter_name = self._to_chinese_number(chapter)
        return True

    def _scroll_chapter_list(self, toward_larger):
        forward_start, forward_end = self._scroll_points()
        if toward_larger:
            # 反向拖动使右侧列表朝更大章节滚动。
            start_x, start_y = forward_end
            end_x, end_y = forward_start
            direction = "向更大章节滚动"
        else:
            # 正向拖动使右侧列表朝更小章节滚动。
            start_x, start_y = forward_start
            end_x, end_y = forward_end
            direction = "向更小章节滚动"
        self.log_info(
            f"{direction}：({start_x:.3f}, {start_y:.3f}) -> "
            f"({end_x:.3f}, {end_y:.3f})，时长 {self.SCROLL_DURATION:.2f}s"
        )
        self._chapter_swipe((start_x, start_y), (end_x, end_y), self.SCROLL_DURATION)
        # 手势消息结束不等于游戏列表惯性动画结束，等待稳定后再 OCR。
        self.sleep(self.SWIPE_SETTLE_SECONDS)

    def _scroll_small_step(self, toward_larger):
        forward_start, forward_end = self._nudge_points()
        if toward_larger:
            start, end = forward_end, forward_start
            label = "小幅向大号滑动"
        else:
            start, end = forward_start, forward_end
            label = "小幅向小号滑动"
        self.log_info(
            f"{label}：({start[0]:.3f}, {start[1]:.3f}) -> "
            f"({end[0]:.3f}, {end[1]:.3f})，时长 {self.NUDGE_DURATION:.2f}s"
        )
        self._chapter_swipe(start, end, self.NUDGE_DURATION)
        self.sleep(self.SWIPE_SETTLE_SECONDS)

    def _chapter_sample(self, chapter):
        if self.next_frame() is None:
            return {}
        rows = dict(self._visible_chapter_entries())
        if chapter not in rows:
            # 只读标题列，避开奖励宝箱及页签。不能按相邻编号推测点击位置。
            labels = self.ocr(match=self._chapter_ocr_pattern(),
                              box=self.box_of_screen(0.824, 0.29, 0.94, 0.767),
                              threshold=0.3)
            for label in labels:
                number = self._parse_chinese_chapter_number(label.name)
                if number and number <= self.CHAPTER_MAX:
                    rows[number] = label
        return rows

    def _chapter_swipe(self, start, end, duration):
        interaction = self.executor.interaction
        if type(interaction).__name__ != "PostMessageInteraction":
            self._swipe(*start, *end, duration)
        else:
            # 当前 ok 的 PostMessage.swipe 把每 100ms 的运动压缩为 10ms。
            # 按实际经过时间插值，仅调整章节列表，不影响战斗地图。
            from time import monotonic, sleep
            from win32con import MK_LBUTTON

            h, w = self.frame.shape[:2]
            x, y = int(start[0] * w), int(start[1] * h)
            dx, dy = int(end[0] * w) - x, int(end[1] * h) - y
            interaction.move(x, y)
            interaction.mouse_down(x, y)
            try:
                started = monotonic()
                while True:
                    self.executor.check_enabled()
                    ratio = min(1.0, (monotonic() - started) / duration)
                    interaction.move(x + round(dx * ratio), y + round(dy * ratio), down_btn=MK_LBUTTON)
                    if ratio >= 1:
                        break
                    sleep(0.02)
            finally:
                interaction.mouse_up()

    def _reward_box(self, chapter, rows):
        # 800 高画面一行约 118px，标题中心以下约 26–81px 为该行奖励。
        window = self._chapter_box()
        height = self.frame.shape[0]
        title = rows[chapter]
        center = title.y + title.height // 2
        pitch = height * 0.147
        neighbor = rows.get(chapter + 1)
        if neighbor:
            spacing = neighbor.y + neighbor.height // 2 - center
            if height * 0.13 <= spacing <= height * 0.16:
                pitch = spacing
        top = center + round(pitch * 0.16)
        bottom = center + round(pitch * 0.73)
        if top < height * 0.29 or bottom > window.y + window.height:
            return None
        return Box(window.x, top, window.width, bottom - top)

    def _check_reward(self, chapter, rows):
        try:
            threshold = float(self.config.get("问号匹配阈值", "0.75"))
        except (TypeError, ValueError):
            threshold = 0.75
        threshold = max(0.1, min(threshold, 1.0))
        scores = []
        first_y = rows[chapter].y
        for sample in range(3):
            if sample:
                self.sleep(0.3)
                rows = self._chapter_sample(chapter)
            title = rows.get(chapter)
            if not title or abs(title.y - first_y) > self.frame.shape[0] * 0.012:
                return None
            box = self._reward_box(chapter, rows)
            if box is None:
                return None
            # ok 将 0 解释为默认阈值 0.8，先取峰值，再应用用户设置。
            match = self.find_one("Exploration_Question", threshold=0.001, box=box)
            scores.append(float(match.confidence) if match else 0.0)
        best = max(scores)
        self.log_info(f"{self._chapter_label(chapter)} 问号三帧分数 "
                      f"{[round(s, 3) for s in scores]}，阈值 {threshold:.2f}")
        return rows if best >= threshold else "skip"

    def _scroll_plan(self, chapter, rows, check_question_gate):
        if not rows:
            return None
        if chapter in rows:
            if check_question_gate and self._reward_box(chapter, rows) is None:
                return True, True
            return None
        low, high = min(rows), max(rows)
        return chapter >= (low + high) / 2, low < chapter < high

    def _select_chapter(self, chapter, check_question_gate=False):
        label = self._chapter_label(chapter)
        last_position = None
        unchanged = 0
        for step in range(self.CHAPTER_MAX_SWIPES + 1):
            samples = []
            for index in range(3):
                if index:
                    self.sleep(0.3)
                rows = self._chapter_sample(chapter)
                samples.append(rows)
                if chapter in rows and not self._scroll_plan(chapter, rows, check_question_gate):
                    break
            plan = self._scroll_plan(chapter, rows, check_question_gate)
            if plan:
                # 至少两帧给出相同方向，滑动前再独立确认一次。
                self.sleep(0.5)
                rows = self._chapter_sample(chapter)
                if self._scroll_plan(chapter, rows, check_question_gate) != plan:
                    plan = None
                elif sum(self._scroll_plan(chapter, s, check_question_gate) == plan
                         for s in samples) < 2:
                    continue
            if not rows:
                self.log_warning(f"{label} 章节列表未稳定识别，暂不滑动")
                if step >= 2:
                    return False
                continue
            if not plan:
                if chapter not in rows:
                    continue
                if check_question_gate:
                    checked = self._check_reward(chapter, rows)
                    if checked == "skip":
                        return "skip"
                    if not checked:
                        self.log_info(f"{label} 奖励槽位置不稳定，重新定位")
                        continue
                    rows = checked
                if self._click_visible_chapter(chapter, list(rows.items())):
                    self.sleep(1)
                    return True
                continue
            position = tuple(sorted((n, round(b.y / self.frame.shape[0], 2)) for n, b in rows.items()))
            unchanged = unchanged + 1 if position == last_position else 0
            last_position = position
            if unchanged >= 3 or step == self.CHAPTER_MAX_SWIPES:
                break
            larger, small = plan
            self.log_info(f"定位 {label}，可见章节 {sorted(rows)}，复核后滑动")
            if small:
                self._scroll_small_step(larger)
            else:
                self._scroll_chapter_list(larger)
        self.log_warning(f"{label} 定位失败，未能完成判定")
        return False

    def _exploration_toolbar_visible(self):
        # 部分图标会被活动标记遮挡，任意两个独立入口即可确认探索底栏。
        bottom = self.B("bottom")
        hits = 0
        for name in ("Exploration_Hero", "Exploration_Soul", "Exploration_Awake", "Exploration_Delegation"):
            if self.find_one(name, box=bottom, threshold=0.85):
                hits += 1
                if hits == 2:
                    return True
        return False

    def _is_in_exploration_interface(self):
        return self._exploration_toolbar_visible() or len(self._visible_chapter_entries()) >= 2

    def _exploration_action(self):
        # 探索列表本身也有 Back。必须在决定点击的这一帧复核底栏与章节文字。
        if self._is_in_exploration_interface():
            return "map", None

        for name, box in (("Home_Explore", self.B("Home_Explore")),
                          ("Fox_Home_Explore", self.box_of_screen(0.55, 0.27, 0.63, 0.44))):
            entrance = self.find_one(name, threshold=0.75, box=box)
            if entrance:
                return "home", entrance

        back = self.find_one("Back", threshold=0.7, box=self.B("Back"))
        if back and self.ocr(match=re.compile("探索|组队"),
                             box=self.box_of_screen(0.68, 0.79, 0.94, 0.95)):
            return "detail", back
        if back and self._story_map_visible():
            return "chapter", back
        return None

    def _ensure_in_exploration_interface(self, max_backs=3):
        for attempt in range(1, max_backs + 1):
            action = self.wait_until(self._exploration_action, time_out=4, settle_time=0.4)
            if not action:
                self.log_warning(f"暂未识别探索页、庭院或章节页面，等待重试 ({attempt}/{max_backs})")
                continue
            page, button = action
            if page == "map":
                self.log_info("已确认探索列表，继续主线")
                return True
            if page == "home":
                self.log_info("已回到庭院，重新进入探索")
            else:
                self.log_info("从章节详情返回探索" if page == "detail" else "从章节地图返回探索")
            self.click_box(button, after_sleep=1)
            if page == "chapter" and self.wait_ocr(
                match=re.compile("退出|离开"), box=self.box_of_screen(0.25, 0.3, 0.75, 0.55),
                time_out=2,
            ):
                self.ocr_and_click("确认|确定", 1, time_out=1,
                                   box=self.box_of_screen(0.53, 0.5, 0.68, 0.62))
            if self.wait_until(self._is_in_exploration_interface, time_out=4, settle_time=0.4):
                self.log_info(f"已恢复探索列表，第 {attempt} 次尝试")
                return True

        self.log_warning(f"尝试 {max_backs} 次仍未确认探索列表，保留当前画面")
        self.screenshot("主线探索恢复失败")
        return False

    def Exploration_page(
        self,
        chapter=None,
        check_question_gate=False,
        already_in_explore=False,
    ):
        if chapter is None:
            chapter = self.current_chapter
        self.current_chapter = chapter
        self.current_chapter_name = self._to_chinese_number(chapter)
        if not already_in_explore:
            self.into_explore()
            if self.open_buff(self.config.get("Buff Enable", [])):
                self.log_info("open buff")
            else:
                self.log_info("not open buff")
        selected = self._select_chapter(chapter, check_question_gate)
        if selected == "skip":
            return "skip"
        if not selected:
            self.log_warning(f"{self._chapter_label(chapter)} 定位失败，无法确认奖励槽")
            return "unlocated" if check_question_gate else False
        if  (text:=self.ocr_and_click(['困难'],1,box=self.box_of_screen(0.01, 0.25, 0.13, 0.51))):
            return True
        else:
            self.log_info('找不到困难')
            return False

    def Leader_page(self):
        if not (text:=self.ocr_and_click(['组队'],1,box=self.box_of_screen(0.68, 0.79, 0.93, 0.94))):
            self.log_info(f"OCR: {text}")
            self.log_info('找不到组队')


        if text:=self.ocr_and_click(['不公开','仅邀请',],box=self.box_of_screen(0.3457, 0.5653, 0.5074, 0.6243)):
            self.log_info(f"OCR: {text}")
            self.click_relative(0.68,0.80,after_sleep=1)
        if text:=self.ocr_and_click('创建',box=self.box_of_screen(0.45, 0.68, 0.55, 0.74)):#困28创建
            self.log_info(f"OCR: {text}")
            self.click_relative(0.68,0.80,after_sleep=1)
            return True
        else:
            return False
        

    
    def Invitation(self):#完成了 应该从点击挑战开始重新思考
        if text := self.wait_ocr(['协战', '队伍'],
                                  box=self.box_of_screen(0, 0, 0.17, 0.1), time_out=6,):
            self.log_info(f"OCR: {text}")
        if self._invite_one(self.config["Friend 1"], (0.83, 0.34), (0.73, 0.09, 0.94, 0.24),
                            findmode=self.config.get("FindMode"),base_tabs=["好友", "跨区", "寮友"]):
            return True
            
           
    def Leader_battle(self):
        self.log_info("进入leader_battle")
        self.count = 1

        def battle():
            # if self.wait_until(
            #         condition=lambda: self.wait_ocr(match='妖术|普攻', box=self.box_of_screen(0.5, 0.9, 1, 1),
            #                                         time_out=3),
            #         pre_action=lambda: self.wait_click_feature('Exploration_Battle', threshold=0.7,
            #                                                    box=self.box_of_screen(0.16, 0.22, 1.0, 0.88),
            #                                                    raise_if_not_found=False, time_out=3, after_sleep=0.5),
            #         raise_if_not_found=False):
            if (self.wait_click_feature('Exploration_Battle', threshold=0.7,
                                        box=self.B('full'),
                                        raise_if_not_found=False, time_out=3, after_sleep=0.5)):
                if (self.wait_click_feature('Exploration_Battle', threshold=0.7,
                                            box=self.B('full'),
                                            raise_if_not_found=False, time_out=1, after_sleep=0.5)):
                    self.log_info("第一次没点到")
                    self.log_info("进入战斗")
                    if self.count == 1:
                        self.log_info("检测是否为自动")
                        self.change_auto(self.green, self.GreenNum)
                    self.Find_finish(self.BattleTime)
                    self.log_info(
                        f"第 {self.count} 次战斗结束 总共{self.AttackNumber} 第 {self.trigger_count} 次战斗")
                    self.count += 1
                    self.trigger_count += 1
                    self.sleep(3)  # 等等队友
                else:
                    self.log_info("第一次点到")
                    self.log_info("进入战斗")
                    if self.count == 1:
                        self.log_info("检测是否为自动")
                        self.change_auto(self.green, self.GreenNum)
                    self.Find_finish(self.BattleTime)
                    self.log_info(
                        f"第 {self.count} 次战斗结束 总共{self.AttackNumber} 第 {self.trigger_count} 次战斗")
                    self.count += 1
                    self.trigger_count += 1
                    self.sleep(3)  # 等等队友
            else:
                self._swipe(0.76, 0.28, 0.27, 0.28, 1)  # 走一步
                self.sleep(1)
                self.log_info("移动")
        def final_battle():
            if self.wait_click_feature('Exploration_Final_Battle', threshold=0.65,
                                    box=self.B('full'),
                                    raise_if_not_found=False, time_out=3, after_sleep=2,
                                    settle_time=0):
                res = self.Find_finish(self.BattleTime)
                if res == 2:
                    self.log_warning("战斗失败！！")
                    return False
                elif res == 3:
                    self.log_warning("战斗超时！！")
                    return False
                self.log_info(f"第 {self.count} 次战斗结束 总共{self.AttackNumber} 第 {self.trigger_count} 次战斗")
                self.log_info("最后一次战斗结束")
                self.count+=1
                self.trigger_count+=1
                return True
            else:
                return False

        while self.count <= self.AttackNumber:
            if self.wait_ocr(match=re.compile(self.config["Friend 1"]),
                             time_out=30,
                             raise_if_not_found=False,
                             box=self.box_of_screen(0.73, 0.09, 0.94, 0.24)):
                self.sleep(1)
                self.log_info("队友进入战斗")
                self.click_relative(0.95,0.90,after_sleep=0.5)
                self.log_info("点击挑战进入battle")
            if self.wait_ocr(match=re.compile('轮换'),
                            box=self.box_of_screen(0.09, 0.9, 0.2, 0.97), time_out=10):
                self.sleep(1)
                self.log_info("进入战斗页面")
            if self.count == 1:
                if self.calculate_color_percentage({"b": (200, 255), "g": (200, 255), "r": (200, 255)}, 
                                                box=self.box_of_screen(0.09, 0.92, 0.11, 0.95)) > 0.2:
                    self.log_info("自动轮换已经开启")
                else:
                    self.click_relative(0.1,0.93,after_sleep=0.5)
                    self.log_info("打开自动轮换")
            for _ in range(3):
                battle()
            self._swipe(0.76, 0.28, 0.27, 0.28, 1)
            if not self.wait_until(
            final_battle,
            time_out=600, settle_time=0,
            pre_action=battle,
            raise_if_not_found=False,
            ):
                return False
            self.sleep(3)

            if self._claim_finish_treasures():
                if not self.wait_click_feature('Back', threshold=0.7,
                                               box=self.B('Back'),
                                               raise_if_not_found=False, time_out=5, after_sleep=1):
                    self.log_warning("找不到Back")
                if self.ocr_and_click("确认", 1, box=self.box_of_screen(0.53, 0.5, 0.68, 0.62)):
                    self.log_info("点击确认")

            if self.count <= self.AttackNumber:
                if self.ocr_and_click(["邀请", "继续"], box=self.box_of_screen(0.34, 0.39, 0.67, 0.66)):
                    self.ocr_and_click("确定", box=self.box_of_screen(0.34, 0.39, 0.67, 0.66))
                else:
                    break


        if self.ocr_and_click("取消",box=self.box_of_screen(0.33, 0.55, 0.48, 0.66)):
            self.Back_Home()
            return True
        else:
            return False

    def Member_battle(self):

        def battle():
            self.log_info("进入battle")
            res = self.Find_finish(self.BattleTime)
            if res == 1:
                self.log_info(
                    f"第 {self.count} 次战斗结束 总共{self.AttackNumber} 第 {self.trigger_count} 次战斗")
                self.count += 1
                self.trigger_count += 1
                return True
            elif res == 2:
                self.log_warning("战斗失败！！")
                return False
            elif res == 3:
                self.log_warning("战斗超时！！")
                return False
        def final_battle():
            if self.wait_click_feature('Exploration_Final_Battle', threshold=0.65,
                                       box=self.B('full'),
                                       raise_if_not_found=False, time_out=3, after_sleep=2,
                                       settle_time=0):
                self.log_info("找到了")
                res = self.Find_finish(self.BattleTime)
                if res == 2:
                    self.log_warning("战斗失败！！")
                    return False
                elif res == 3:
                    self.log_warning("战斗超时！！")
                    return False
                self.log_info(f"第 {self.count} 次战斗结束 总共{self.AttackNumber} 第 {self.trigger_count} 次战斗")
                self.log_info("最后一次战斗结束")
                self.count+=1
                self.trigger_count+=1
                return True
            else:
                self.log_info("mei找到了")
                return False
            # if self.wait_feature('Exploration_Finish_Treasure', threshold=0.7,
            #                      box=self.box_of_screen(0.16, 0.22, 1.0, 0.88),
            #                      raise_if_not_found=False, time_out=3, ):

            # elif self.wait_feature('Exploration_Finish_Treasure', threshold=0.7,
            #                         box=self.box_of_screen(0.16, 0.22, 1.0, 0.88),time_out=6,):
            #     if not self.wait_click_feature('Back', threshold=0.7,
            #                                    box=self.B('Back'),
            #                                    raise_if_not_found=False, time_out=5, after_sleep=1):
            #         self.log_warning("找不到Back")
            #         return False
            #     self.ocr_and_click("确认", 1, box=self.box_of_screen(0.53, 0.5, 0.68, 0.62))
            #     return True
            # elif self.In_Home():
            #     return True
            # else:
            #     return False
        self.count = 1
        while self.count <= self.AttackNumber:
            self.log_info("等待邀请")
            if self.wait_click_feature('Invitation_Confirm', threshold=0.7,
                                       box=self.B('Invitation_Confirm'),
                                       raise_if_not_found=False, time_out=300, after_sleep=1):
                self.log_info("进入组队页面")
                if self.wait_ocr(match=re.compile('轮换'),
                                 box=self.box_of_screen(0.09, 0.9, 0.2, 0.97), time_out=30):
                    self.log_info("进入战斗页面")
                if self.count == 1:
                    if self.calculate_color_percentage({"b": (200, 255), "g": (200, 255), "r": (200, 255)},
                                                       box=self.box_of_screen(0.09, 0.92, 0.11, 0.95)) > 0.2:
                        self.log_info("自动轮换已经开启")
                    else:
                        self.click_relative(0.1, 0.93, after_sleep=0.5)
                        self.log_info("打开自动轮换")

                for _ in range(2):
                    if not battle():
                        return False
                if not self.wait_until(final_battle,
                                    time_out=600, settle_time=0,
                                    pre_action=battle,
                                    raise_if_not_found=False,
                                    ):
                    return False
                if self.wait_click_feature('Back', threshold=0.7,
                                           box=self.B('Back'),
                                           raise_if_not_found=False, time_out=4, after_sleep=1):
                    self.log_info("找到Back")
                    self.wait_click_ocr(match=re.compile("确认"),
                                        time_out=3,
                                        box=self.box_of_screen(0.53, 0.5, 0.68, 0.62),
                                        raise_if_not_found=False,)
                else:
                    self.log_warning("找不到Back")
            else:
                self.log_warning("等待邀请超时")
                return False
        if self.Back_Home():
            return True
        else:
            return False

    def _story_map_visible(self):
        return bool(self.ocr(match=re.compile("轮换"), box=self.box_of_screen(0.09, 0.9, 0.2, 0.97)))

    def _enter_story_map(self):
        explore = self.box_of_screen(0.68, 0.79, 0.93, 0.94)
        for attempt in range(1, 4):
            if attempt > 1 and self._story_map_visible():
                return True
            button = self.wait_ocr(match=re.compile("探索"), box=explore, time_out=3)
            if not button:
                if self._story_map_visible():
                    return True
                if not self._is_in_exploration_interface():
                    self.log_warning(f"第 {attempt} 次未识别到探索按钮或章节列表")
                    continue
                if self._select_chapter(self.current_chapter, self.config.get("跳过不匹配章节", True)) is not True:
                    continue
                if not self.ocr_and_click(["困难"], 1, box=self.box_of_screen(0.01, 0.25, 0.13, 0.51)):
                    continue
                button = self.wait_ocr(match=re.compile("探索"), box=explore, time_out=4)
                if not button:
                    continue
            self.click_box(button[0], after_sleep=1)
            if self.wait_until(self._story_map_visible, time_out=8, settle_time=0):
                self.log_info("已确认进入章节地图")
                return True
            self.log_warning(f"第 {attempt} 次点击探索后未识别到轮换，重新检查页面")
        self.log_warning("未确认进入章节地图，停止找怪")
        return False

    def _clear_story_map(self):
        misses = 0
        retries = 0
        while misses < 6:
            boss = self.wait_feature("Exploration_Final_Battle", threshold=0.65,
                                     box=self.B("full"), time_out=1, settle_time=0)
            target = boss or self.wait_feature("Exploration_Battle", threshold=0.7,
                                               box=self.B("full"), time_out=2, settle_time=0)
            if not target:
                if not self.wait_until(self._story_map_visible, time_out=3, settle_time=0):
                    self.log_warning("找不到战斗图标且地图标志消失，停止滑动")
                    return False
                start, end = (0.76, 0.27) if misses < 3 else (0.27, 0.76)
                self._swipe(start, 0.28, end, 0.28, 1)
                misses += 1
                self.sleep(1)
                continue

            self.click_box(target, after_sleep=1)
            if not self.wait_until(lambda: not self._story_map_visible(), time_out=5, settle_time=0.5):
                retries += 1
                self.log_warning(f"点击后仍在地图，重新定位战斗图标 ({retries}/3)")
                if retries >= 3:
                    return False
                continue
            if self.count == 1:
                self.change_auto(self.green, self.GreenNum)
            result = self.Find_finish(self.BattleTime)
            if result != 1:
                self.log_warning("战斗失败，停止本章" if result == 2 else "战斗结算超时，停止本章")
                return False
            self.log_info(f"第 {self.count} 次战斗胜利，总计第 {self.trigger_count} 次战斗")
            self.count += 1
            self.trigger_count += 1
            if boss:
                self.log_info("最后一次战斗结束")
                return True
            misses = retries = 0
            self.sleep(3)
        self.log_warning("双向搜索后仍未识别到战斗图标")
        return False

    def Alone_battle(self, return_home=True):
        self.count = 1
        limit = 1 if self.config.get("单人按整轮挑战", False) else self.AttackNumber
        while self.count <= limit:
            self.sleep(2)
            if not self._enter_story_map():
                return False
            if self.count == 1:
                white = {"b": (200, 255), "g": (200, 255), "r": (200, 255)}
                if self.calculate_color_percentage(white, box=self.box_of_screen(0.09, 0.92, 0.11, 0.95)) <= 0.2:
                    self.click_relative(0.1, 0.93, after_sleep=0.5)
                    self.log_info("打开自动轮换")
            if not self._clear_story_map():
                return False
            self.sleep(2)
            self._claim_finish_treasures()

        if return_home:
            if self.ocr_and_click("取消", time_out=2,box=self.box_of_screen(0.33, 0.55, 0.48, 0.66)):
                self.Back_Home()
                return True
            return False

        # 章间恢复由 run 在下一章开始前统一处理，避免连续检查两次后误点返回。
        return True
