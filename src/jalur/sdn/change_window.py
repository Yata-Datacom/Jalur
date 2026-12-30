"""change_window.py — 变更窗口 / 维护模式（Change Windows）。

功能：定义允许执行配置变更的时间窗口，防止在业务高峰期误操作。

使用场景：
  * 生产环境保护：只在凌晨低峰期下发
  * 合规要求：某些变更只能在特定时间执行
  * 团队协作：避免多人同时操作冲突

实现思路：
  1. 定义时间窗口规则（星期几 + 时间段）
  2. 下发前检查当前时间是否在窗口内
  3. 不在窗口则拒绝或排队等待
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time as dt_time, timedelta
from typing import Callable


@dataclass
class ChangeWindow:
    """变更窗口规则。"""
    name: str
    days_of_week: list[int]  # 0=周一, 6=周日
    start_time: str  # "HH:MM" 格式
    end_time: str    # "HH:MM" 格式
    description: str = ""
    
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "days_of_week": self.days_of_week,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "description": self.description,
        }
    
    def is_active(self, dt: datetime | None = None) -> bool:
        """检查指定时间是否在窗口内。

        跨午夜窗口（start > end，如 22:00-06:00）的语义：
        窗口从 start 当天开始、到次日 end 结束。因此判定要看「两个候选日」：
          * dt 落在 [start, 24:00) 且 dt.weekday() ∈ days → 窗口当天已开
          * dt 落在 [00:00, end] 且 (dt-1天).weekday() ∈ days → 窗口前一天开的、还没关
        """
        if dt is None:
            dt = datetime.now()

        current_time = dt.time()
        start = self._parse_time(self.start_time)
        end = self._parse_time(self.end_time)

        if start > end:
            # 跨午夜：当天时段 [start, 24:00) 或 次日凌晨时段 [00:00, end]
            if current_time >= start:
                return dt.weekday() in self.days_of_week
            if current_time <= end:
                # 凌晨属于「前一天开的窗口」：检查昨天的星期几
                yesterday = (dt - timedelta(days=1)).weekday()
                return yesterday in self.days_of_week
            return False

        # 普通窗口：[start, end]，且当天星期几在名单里
        if dt.weekday() not in self.days_of_week:
            return False
        return start <= current_time <= end
    
    @staticmethod
    def _parse_time(time_str: str) -> dt_time:
        """解析 "HH:MM" 格式的时间。"""
        parts = time_str.split(":")
        return dt_time(int(parts[0]), int(parts[1]))


class ChangeWindowManager:
    """变更窗口管理器。"""
    
    def __init__(self):
        self._windows: list[ChangeWindow] = []
    
    def add_window(self, window: ChangeWindow) -> None:
        """添加变更窗口规则。"""
        self._windows.append(window)
    
    def remove_window(self, name: str) -> bool:
        """移除变更窗口规则。"""
        for i, w in enumerate(self._windows):
            if w.name == name:
                del self._windows[i]
                return True
        return False
    
    def list_windows(self) -> list[ChangeWindow]:
        """列出所有窗口规则。"""
        return self._windows.copy()
    
    def is_open(self, dt: datetime | None = None) -> bool:
        """检查当前是否在任何窗口内（任一窗口开放即可）。"""
        if not self._windows:
            return True  # 没有定义窗口 = 随时可变更
        
        return any(w.is_active(dt) for w in self._windows)
    
    def check_and_report(self, dt: datetime | None = None) -> tuple[bool, str]:
        """检查并返回详细报告。
        
        :return: (是否允许, 报告文本)
        """
        if dt is None:
            dt = datetime.now()
        
        if not self._windows:
            return True, "无窗口限制，随时可变更"
        
        if self.is_open(dt):
            active_windows = [w.name for w in self._windows if w.is_active(dt)]
            return True, f"当前在变更窗口内：{', '.join(active_windows)}"
        
        # 不在窗口内，计算下次开放时间
        next_open = self._next_open_time(dt)
        return False, f"当前不在变更窗口内，下次开放：{next_open}"
    
    def _next_open_time(self, dt: datetime) -> str:
        """计算下次窗口开放时间。"""
        from datetime import timedelta
        
        # 简化实现：检查未来 7 天
        for day_offset in range(8):
            check_dt = dt + timedelta(days=day_offset)
            for w in self._windows:
                if check_dt.weekday() in w.days_of_week:
                    start = ChangeWindow._parse_time(w.start_time)
                    start_dt = check_dt.replace(hour=start.hour, minute=start.minute, 
                                               second=0, microsecond=0)
                    if start_dt > dt:
                        return start_dt.strftime("%Y-%m-%d %H:%M")
        
        return "未知"


# 预定义常用窗口
PRESET_WINDOWS = {
    "凌晨低峰": ChangeWindow(
        name="凌晨低峰",
        days_of_week=[0, 1, 2, 3, 4],  # 周一到周五
        start_time="02:00",
        end_time="06:00",
        description="工作日凌晨低峰期"
    ),
    "周末全天": ChangeWindow(
        name="周末全天",
        days_of_week=[5, 6],  # 周六周日
        start_time="00:00",
        end_time="23:59",
        description="周末全天可变更"
    ),
    "夜间窗口": ChangeWindow(
        name="夜间窗口",
        days_of_week=[0, 1, 2, 3, 4, 5, 6],  # 每天
        start_time="22:00",
        end_time="06:00",
        description="每天夜间（跨午夜）"
    ),
}


def create_default_manager() -> ChangeWindowManager:
    """创建带默认窗口的管理器。"""
    manager = ChangeWindowManager()
    # 默认不启用任何窗口（随时可变更）
    # 用户可以根据需要添加：
    # manager.add_window(PRESET_WINDOWS["凌晨低峰"])
    return manager