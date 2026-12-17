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
            "跳过不匹配章节": True,
            "问号匹配阈值": "0.75",
        })
        self.config_description.update({
            "UserStatus": "队伍角色：队长创建的队伍，队员加入队伍，单人独自挑战。",
            "Friend 1": "邀请几位就填几位，不邀请请不要填写",
            "Lock Team Enable":"困28的锁阵容为自动轮换，在使用之前请务必设置好自动轮换，任务会自动打开",
            "章数": "要挑战的困难探索章节，支持 1-4,5,8-10 或 2-8.10-25，每章分别挑战 AttackNumber 次。",
            "AttackNumber": "所选每个章节分别挑战的次数。",
            "跳过不匹配章节": "开启后，检查相邻章节奖励槽之间是否识别到问号图；识别到才执行该章节。",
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
        for index, chapter in enumerate(chapters):
            if index > 0 and not single_mode:
                self.in_home_and_back()
                self.sleep(1)

            chapter_name = self._to_chinese_number(chapter)
            self.log_info(f"开始挑战第{chapter_name}章，每章挑战 {self.AttackNumber} 次")
            page_result = self.Exploration_page(
                chapter,
                check_question_gate=self.config.get("跳过不匹配章节", True),
                already_in_explore=single_mode and index > 0,
            )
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
            # OCR 偶尔把“第二十二章”读成“第一十二章”，按纵向升序纠正到下一章。
            if chapter <= highest:
                # 同一行被 OCR 重复返回时不能凭空推导出下一章。
                if chapter == highest:
                    continue
                inferred = highest + 1
                if inferred <= self.CHAPTER_MAX:
                    self.log_warning(
                        f"修正 OCR 章节误读：{result.name} → {self._chapter_label(inferred)}"
                    )
                    chapter = inferred
            if chapter <= highest:
                continue
            entries.append((chapter, result))
            highest = chapter
        if stage:
            self.log_info(f"{stage}可见章节：{[chapter for chapter, _ in entries]}")
        return entries

    def _visible_chapter_numbers(self):
        return [chapter for chapter, _ in self._visible_chapter_entries()]

    def _click_visible_chapter(self, chapter, entries=None):
        if entries is None:
            entries = self._visible_chapter_entries()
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
        self._swipe(start_x, start_y, end_x, end_y, self.SCROLL_DURATION)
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
            f"({end[0]:.3f}, {end[1]:.3f})，时长 {self.SCROLL_DURATION:.2f}s"
        )
        self._swipe(
            start[0], start[1], end[0], end[1], self.SCROLL_DURATION
        )
        self.sleep(self.SWIPE_SETTLE_SECONDS)

    def _position_chapter_pair(self, chapter):
        if chapter >= self.CHAPTER_MAX:
            return None
        target = self._chapter_label(chapter)
        next_target = self._chapter_label(chapter + 1)
        last_visible = None
        unchanged = 0

        for attempt in range(self.CHAPTER_MAX_SWIPES):
            entries = self._visible_chapter_entries(
                f"定位 {target}/{next_target} 第 {attempt + 1} 次"
            )
            visible = [number for number, _ in entries]
            by_chapter = {number: box for number, box in entries}
            if chapter in by_chapter and chapter + 1 in by_chapter:
                return entries
            if not visible:
                self.log_warning(f"右侧窗口未识别到章节，无法定位 {target}/{next_target}")
                return None

            if tuple(visible) == last_visible:
                unchanged += 1
            else:
                unchanged = 0
            last_visible = tuple(visible)
            if unchanged >= 3:
                self.log_warning(f"{target}/{next_target} 连续滑动仍无法同屏")
                return None

            if chapter not in by_chapter:
                if chapter < min(visible):
                    self._scroll_chapter_list(toward_larger=False)
                elif chapter > max(visible):
                    self._scroll_chapter_list(toward_larger=True)
                else:
                    # 章节落在识别范围内，通常是相邻章节滚动到了边缘或 OCR 漏识别。
                    # 朝目标所在一侧小幅微调，让目标与下一章重新同屏。
                    midpoint = (min(visible) + max(visible)) / 2
                    self._scroll_small_step(toward_larger=chapter >= midpoint)
            else:
                self._scroll_small_step(toward_larger=True)
        self.log_warning(f"{target}/{next_target} 超过最大滑动次数仍无法同屏")
        return None

    def _question_icon_between(self, chapter, entries=None):
        if entries is None:
            entries = self._visible_chapter_entries()
        by_chapter = {number: box for number, box in entries}
        current_box = by_chapter.get(chapter)
        next_box = by_chapter.get(chapter + 1)
        if current_box is None or next_box is None:
            self.log_warning(
                f"{self._chapter_label(chapter)}/"
                f"{self._chapter_label(chapter + 1)} 未同时出现在识别框，无法判定"
            )
            return False
        try:
            threshold = float(self.config.get("问号匹配阈值", "0.75"))
        except (TypeError, ValueError):
            threshold = 0.75
        threshold = max(0.1, min(threshold, 1.0))
        window_box = self._chapter_box()
        gap_top = current_box.y + current_box.height // 2
        gap_bottom = next_box.y + next_box.height // 2
        if gap_bottom - gap_top < 2:
            self.log_warning(
                f"{self._chapter_label(chapter)}/"
                f"{self._chapter_label(chapter + 1)} 间距过小，无法判定"
            )
            return False
        gap_box = Box(
            window_box.x,
            gap_top,
            window_box.width,
            gap_bottom - gap_top,
        )
        match = self.find_one(
            "Exploration_Question",
            threshold=0.0,
            box=gap_box,
        )
        confidence = float(match.confidence) if match else 0.0
        if confidence >= threshold:
            self.log_info(
                f"{self._chapter_label(chapter)} 与 "
                f"{self._chapter_label(chapter + 1)} 奖励槽识别到问号图"
                f"（置信度 {confidence:.3f}），允许执行"
            )
            return True
        self.log_info(
            f"{self._chapter_label(chapter)} 与 "
            f"{self._chapter_label(chapter + 1)} 奖励槽未识别到问号图"
            f"（最高置信度 {confidence:.3f}，阈值 {threshold:.2f}），跳过该章节"
        )
        return False

    @staticmethod
    def _chapter_distance(chapter, visible):
        if chapter < min(visible):
            return min(visible) - chapter
        if chapter > max(visible):
            return chapter - max(visible)
        return 0

    def _select_chapter(self, chapter):
        target_label = self._chapter_label(chapter)
        unchanged_steps = 0
        last_visible = None
        last_distance = None

        for step in range(self.CHAPTER_MAX_SWIPES + 1):
            if self._click_visible_chapter(chapter):
                self.sleep(1)
                return True

            visible = self._visible_chapter_numbers()
            if not visible:
                self.log_warning(f"右侧章节窗口未识别到列表，目标：{target_label}")
                return False

            distance = self._chapter_distance(chapter, visible)
            if last_visible == tuple(visible):
                unchanged_steps += 1
            else:
                unchanged_steps = 0

            if last_distance is not None:
                if distance < last_distance:
                    self.log_info(f"识别到的章节已向目标 {target_label} 靠近，继续当前方向")
                elif distance > last_distance:
                    self.log_info(f"识别到的章节远离目标 {target_label}，下一步重新判断方向")
            last_visible = tuple(visible)
            last_distance = distance

            if unchanged_steps >= 2:
                self.log_warning(f"章节列表已到边界，未找到 {target_label}，可见章节：{visible}")
                return False

            if chapter < min(visible):
                toward_larger = False
            elif chapter > max(visible):
                toward_larger = True
            else:
                # 目标编号位于当前可见范围，但 OCR 没有直接命中，稍等后再试一次。
                self.sleep(0.5)
                if self._click_visible_chapter(chapter):
                    self.sleep(1)
                    return True
                toward_larger = chapter >= (min(visible) + max(visible)) / 2

            self.log_info(f"当前可见章节 {visible}，目标 {target_label}")
            if step == self.CHAPTER_MAX_SWIPES:
                break
            self._scroll_chapter_list(toward_larger)

        self.log_warning(f"滑动 {self.CHAPTER_MAX_SWIPES} 次后仍未找到 {target_label}")
        return False

    def _claim_finish_treasures(self):
        reward_box = self.B('full')
        if not self.wait_feature(
            'Exploration_Finish_Treasure',
            threshold=0.8,
            time_out=5,
            box=reward_box,
            raise_if_not_found=False,
        ):
            return False

        self.log_info("检测到章节奖励宝箱，开始逐个领取")
        clicked_centers = []
        claimed = 0
        idle_checks = 0
        while claimed < 12 and idle_checks < 4:
            treasures = self.find_feature(
                'Exploration_Finish_Treasure',
                threshold=0.8,
                box=reward_box,
            ) or []
            target = None
            for treasure in treasures:
                center = (
                    treasure.x + treasure.width // 2,
                    treasure.y + treasure.height // 2,
                )
                attempts = sum(
                    count
                    for clicked, count in clicked_centers
                    if abs(center[0] - clicked[0]) <= 20
                    and abs(center[1] - clicked[1]) <= 20
                )
                if attempts < 2:
                    target = (treasure, center, attempts)
                    break

            if target is None:
                idle_checks += 1
                self.sleep(0.5)
                continue

            idle_checks = 0
            treasure, center, attempts = target
            self.click_rect_random(treasure, after_sleep=1)
            clicked_centers.append((center, 1))
            if attempts == 0:
                claimed += 1
                self.log_info(f"已点击章节奖励宝箱，第 {claimed} 个")
            self.sleep(0.5)

        if claimed:
            self.log_info(f"本章奖励领取完成，共点击 {claimed} 个宝箱")
        else:
            self.log_warning("检测到宝箱但未能点击领取")
        return True

    def _is_in_exploration_interface(self):
        if self._visible_chapter_entries():
            return True
        return bool(
            self.ocr(
                match=re.compile(r"主线|玩法"),
                box=self.box_of_screen(0.80, 0.20, 0.995, 0.32),
                threshold=0.3,
            )
        )

    def _ensure_in_exploration_interface(self, max_backs=3):
        if self._is_in_exploration_interface():
            self.log_info("当前已在探索界面，无需返回")
            return True

        confirm_box = self.box_of_screen(0.53, 0.5, 0.68, 0.62)
        for attempt in range(1, max_backs + 1):
            self.log_info(f"当前不在探索界面，执行第 {attempt} 次返回")
            if not self.wait_click_feature(
                'Back',
                threshold=0.7,
                box=self.B('Back'),
                raise_if_not_found=False,
                time_out=3,
                after_sleep=1,
            ):
                if self.ocr_and_click(
                    "确认|确定",
                    1,
                    time_out=1,
                    box=confirm_box,
                ):
                    self.log_info("确认离开当前页面")
                    if self.wait_until(
                        self._is_in_exploration_interface,
                        time_out=3,
                        settle_time=0,
                        raise_if_not_found=False,
                    ):
                        self.log_info("已返回探索界面")
                        return True
                    continue
                self.log_warning("找不到 Back，无法返回探索界面")
                return False

            if self._is_in_exploration_interface():
                self.log_info(f"已返回探索界面，共返回 {attempt} 次")
                return True

            if self.ocr_and_click(
                "确认|确定",
                1,
                time_out=1,
                box=confirm_box,
            ):
                self.log_info("确认离开当前页面")

            if self.wait_until(
                self._is_in_exploration_interface,
                time_out=3,
                settle_time=0,
                raise_if_not_found=False,
            ):
                self.log_info(f"已返回探索界面，共返回 {attempt} 次")
                return True

        self.log_warning(f"返回 {max_backs} 次后仍未进入探索界面")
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
        if check_question_gate and chapter < self.CHAPTER_MAX:
            entries = self._position_chapter_pair(chapter)
            if entries is None:
                self.log_warning(
                    f"{self._chapter_label(chapter)}/"
                    f"{self._chapter_label(chapter + 1)} 无法同屏判定，跳过该章节"
                )
                return "skip"
            if not self._question_icon_between(chapter, entries):
                return "skip"
            if not self._click_visible_chapter(chapter, entries):
                self.log_warning(f"问号判定通过，但点击 {self._chapter_label(chapter)} 失败")
                return False
            self.sleep(1)
        else:
            if check_question_gate and chapter == self.CHAPTER_MAX:
                self.log_info(
                    f"{self._chapter_label(chapter)} 没有下一章，"
                    "不参与相邻章节问号图判定"
                )
            if not self._select_chapter(chapter):
                self.log_info(f"找不到{self._chapter_label(chapter)}")
                return False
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
            if self.wait_click_feature('Exploration_Final_Battle', threshold=0.9,
                                    box=self.B('full'),
                                    raise_if_not_found=False, time_out=3, after_sleep=2):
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
            if self.wait_click_feature('Exploration_Final_Battle', threshold=0.9,
                                       box=self.B('full'),
                                       raise_if_not_found=False, time_out=3, after_sleep=2):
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

    def Alone_battle(self, return_home=True):
        #当没有发现任何宝物的时候 直接就返回到探索页面 发现宝物也是回到探索页面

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
                                            raise_if_not_found=False, time_out=2, after_sleep=0.5)):
                    self.log_info("第一次没点到")
                    self.log_info("进入战斗")
                    if self.count == 1:
                        self.log_info("检测是否为自动")
                        self.change_auto(self.green,self.GreenNum)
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
                        self.change_auto(self.green,self.GreenNum)
                    self.Find_finish(self.BattleTime)
                    self.log_info(
                        f"第 {self.count} 次战斗结束 总共{self.AttackNumber} 第 {self.trigger_count} 次战斗")
                    self.count += 1
                    self.trigger_count += 1
                    self.sleep(3)  # 等等队友
            else:
                self._swipe(0.76, 0.28,0.27, 0.28,1)  # 走一步
                self.sleep(1)
                self.log_info("移动")

        def final_battle():
            if self.wait_click_feature('Exploration_Final_Battle', threshold=0.7,
                                       box=self.B('full'),
                                       raise_if_not_found=False, time_out=6, after_sleep=2):
                self.Find_finish(self.BattleTime)
                self.log_info(
                    f"第 {self.count} 次战斗结束 总共{self.AttackNumber} 第 {self.trigger_count} 次战斗")
                self.log_info("最后一次战斗结束")
                self.count += 1
                self.trigger_count += 1
                return True
            else:
                return False

        while self.count <= self.AttackNumber:
            self.sleep(2)
            if self.wait_click_ocr(match=re.compile("探索"), time_out=6,
                                       box=self.box_of_screen(0.68, 0.79, 0.93, 0.94)):
                self.log_info('点击探索')
            elif self._select_chapter(self.current_chapter):
                self.log_info(f'回到探索页面 困{self.current_chapter_name}')
                if  self.wait_click_ocr(match=re.compile("探索"), time_out=6,
                                           box=self.box_of_screen(0.68, 0.79, 0.93, 0.94)):
                    self.log_info('点击探索')
            elif self.Back_Home():
                self.Exploration_page()
                if self.wait_click_ocr(match=re.compile("探索"), time_out=6,
                                       box=self.box_of_screen(0.68, 0.79, 0.93, 0.94)):
                    self.log_info('点击探索')
            else:
                return False

            if self.wait_ocr(match=re.compile('轮换'),
                             box=self.box_of_screen(0.09, 0.9, 0.2, 0.97), time_out=10):
                self.sleep(1)
                self.log_info("进入战斗页面")
            if self.count == 1:
                if self.calculate_color_percentage({"b": (200, 255), "g": (200, 255), "r": (200, 255)},
                                                   box=self.box_of_screen(0.09, 0.92, 0.11, 0.95)) > 0.2:
                    self.log_info("自动轮换已经开启")
                else:
                    self.click_relative(0.1, 0.93, after_sleep=0.5)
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
            self.sleep(2)

            if not self._claim_finish_treasures():
                self._select_chapter(self.current_chapter)
        if return_home:
            if self.ocr_and_click("取消", time_out=2,box=self.box_of_screen(0.33, 0.55, 0.48, 0.66)):
                self.Back_Home()
                return True
            return False

        return self._ensure_in_exploration_interface()
