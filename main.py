"""
每日打卡插件 v1.0.0
设计叶枔枖，编写叶克宝。

功能：自定义打卡项目（运动/学习/喝水/任意），记录连续天数，
查看打卡历史，断签提醒。
"""

import json
import os
import shutil
import logging
from datetime import datetime, timezone, timedelta

from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api import AstrBotConfig
from astrbot.api.star import Context, Star, StarTools, register

logger = logging.getLogger("astrbot_plugin_daily_checkin")

# 只响应这个用户：在插件配置 target_user 里填，留空则不限制
TARGET_QQ = ""
# 时区：在插件配置 tz_offset 里改（默认 UTC+8）
LOCAL_TZ = timezone(timedelta(hours=8))


@register("daily_checkin", "叶枔枖 & 叶克宝", "每日打卡插件 v1.0.0 - 设计叶枔枖，编写叶克宝。", "1.0.1")
class DailyCheckin(Star):
    def __init__(self, context: Context, config: AstrBotConfig = None):
        super().__init__(context)
        global TARGET_QQ, LOCAL_TZ
        cfg = config or {}
        TARGET_QQ = str(cfg.get("target_user", "") or "").strip()
        try:
            LOCAL_TZ = timezone(timedelta(hours=float(cfg.get("tz_offset", 8))))
        except (TypeError, ValueError):
            LOCAL_TZ = timezone(timedelta(hours=8))
        self.data_dir = str(StarTools.get_data_dir("astrbot_plugin_daily_checkin"))
        os.makedirs(self.data_dir, exist_ok=True)
        self.data_path = os.path.join(self.data_dir, "checkin_data.json")
        # 旧版本把数据存在插件目录里：插件更新会丢，写文件还会触发热重载。自动搬到 data/plugin_data
        old_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "checkin_data.json")
        if os.path.exists(old_path) and not os.path.exists(self.data_path):
            shutil.copy2(old_path, self.data_path)
        self.data = self._load()

    def _load(self) -> dict:
        if os.path.exists(self.data_path):
            try:
                with open(self.data_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                pass
        return {"projects": {}}

    def _save(self):
        try:
            with open(self.data_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except IOError as e:
            logger.error(f"保存失败: {e}")

    def _today(self) -> str:
        return datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")

    def _parse_date(self, s: str) -> datetime:
        return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=LOCAL_TZ)

    def _check_perm(self, event: AstrMessageEvent) -> bool:
        if not TARGET_QQ:
            return True
        return str(event.get_sender_id()) == TARGET_QQ

    def _calc_streak(self, records: list, today: str) -> int:
        """计算从今天往回数的连续打卡天数"""
        if not records:
            return 0
        sorted_dates = sorted(set(records), reverse=True)
        streak = 0
        check_date = self._parse_date(today)

        # 如果今天还没打卡，从昨天开始算
        if sorted_dates[0] != today:
            check_date -= timedelta(days=1)

        for date_str in sorted_dates:
            d = self._parse_date(date_str)
            if d == check_date:
                streak += 1
                check_date -= timedelta(days=1)
            elif d < check_date:
                break
        return streak

    def _get_total(self, records: list) -> int:
        """总打卡次数"""
        return len(set(records))

    # ═══════════════════════════════════════
    #  /打卡 项目名
    # ═══════════════════════════════════════

    @filter.command("打卡")
    async def checkin(self, event: AstrMessageEvent):
        """打卡指定项目，项目不存在会自动创建"""
        if not self._check_perm(event):
            return

        msg = event.message_str.strip()
        parts = msg.split(maxsplit=1)

        if len(parts) < 2:
            yield event.plain_result(
                "📝 格式：打卡 项目名\n"
                "例：打卡 运动\n"
                "例：打卡 学习\n\n"
                "项目不存在会自动创建～"
            )
            return

        name = parts[1].strip()
        today = self._today()
        projects = self.data["projects"]

        # 自动创建项目
        if name not in projects:
            projects[name] = {"records": [], "created": today}

        # 检查是否已打卡
        if today in projects[name]["records"]:
            streak = self._calc_streak(projects[name]["records"], today)
            yield event.plain_result(
                f"✅ 今天「{name}」已经打过卡啦～\n"
                f"🔥 连续 {streak} 天"
            )
            return

        # 记录打卡
        projects[name]["records"].append(today)
        self._save()

        streak = self._calc_streak(projects[name]["records"], today)
        total = self._get_total(projects[name]["records"])

        # 连续天数彩蛋
        bonus = ""
        if streak == 7:
            bonus = "\n🎉 连续一周！太棒了！"
        elif streak == 30:
            bonus = "\n🏆 连续一个月！了不起！"
        elif streak == 100:
            bonus = "\n👑 连续100天！传奇！"
        elif streak > 0 and streak % 50 == 0:
            bonus = f"\n🎊 连续{streak}天！"

        yield event.plain_result(
            f"✅ 「{name}」打卡成功！\n"
            f"🔥 连续 {streak} 天 · 累计 {total} 次{bonus}"
        )

    # ═══════════════════════════════════════
    #  /打卡记录
    # ═══════════════════════════════════════

    @filter.command("打卡记录")
    async def checkin_status(self, event: AstrMessageEvent):
        """查看所有项目的打卡状态"""
        if not self._check_perm(event):
            return

        projects = self.data.get("projects", {})
        if not projects:
            yield event.plain_result("📋 还没有打卡项目，发「打卡 项目名」开始吧～")
            return

        today = self._today()
        lines = ["📋 打卡记录", "━" * 18]

        for name, proj in projects.items():
            records = proj["records"]
            streak = self._calc_streak(records, today)
            total = self._get_total(records)
            checked_today = today in records

            status = "✅" if checked_today else "⬜"
            lines.append(
                f"{status} {name}  🔥{streak}天 · 累计{total}次"
            )

        # 未打卡提醒
        unchecked = [
            name for name, proj in projects.items()
            if today not in proj["records"]
        ]
        if unchecked:
            lines.append("")
            lines.append(f"⏰ 今天还没打卡：{'、'.join(unchecked)}")

        yield event.plain_result("\n".join(lines))

    # ═══════════════════════════════════════
    #  /删除打卡 项目名
    # ═══════════════════════════════════════

    @filter.command("删除打卡")
    async def delete_project(self, event: AstrMessageEvent):
        """删除一个打卡项目"""
        if not self._check_perm(event):
            return

        msg = event.message_str.strip()
        parts = msg.split(maxsplit=1)

        if len(parts) < 2:
            yield event.plain_result("📝 格式：删除打卡 项目名")
            return

        name = parts[1].strip()
        if name not in self.data["projects"]:
            yield event.plain_result(f"⚠️ 项目「{name}」不存在")
            return

        del self.data["projects"][name]
        self._save()
        yield event.plain_result(f"🗑️ 已删除项目「{name}」及其所有记录")
