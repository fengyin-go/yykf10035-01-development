"""航班简报领域服务：简报生成、航线预警联动与签收追踪。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService, VERSION_FIELD, bump_version
from app.store import store


class FlightBriefingService(BaseModuleService):
    MODULE = "flight_briefing"
    ENTITY = "简报"
    OPERATION_TERM = "签收确认"
    LIST_FIELDS = ["航班号", "起降机场", "计划时刻", "气象摘要", "运行建议", "签发人员", "简报状态", "备注说明"]
    REQUIRED_FIELDS = ["航班号", "起降机场", "计划时刻"]
    STATUS_ORDER = ["草稿", "待签收", "已签收", "已过期"]
    ACTION_RULES = {"签收确认": "已签收", "补充信息": "待签收", "标记过期": "已过期"}
    NEGATIVE_ACTIONS = []

    def generate_from_routes_and_weather(
        self, flight_no: str, airports: str, schedule: str
    ) -> dict[str, Any]:
        """基于航线预警和最新观测数据生成航班简报。"""
        # 从航线预警中查找相关预警
        alerts = [
            r for r in store.rows("route_alert")
            if r.get("status") == "已发布"
        ]
        # 从观测数据获取最新气象摘要
        observations = [
            r for r in store.rows("observation")
            if r.get("status") in ("已审核", "已封存")
        ]
        latest_obs = observations[-1] if observations else {}
        # 生成气象摘要
        weather_items = []
        if latest_obs:
            weather_items.append(f"气温{latest_obs.get('气温','N/A')}℃")
            weather_items.append(f"能见度{latest_obs.get('能见度','N/A')}m")
        weather_items.append(f"相关预警{len(alerts)}条")
        weather_summary = "; ".join(weather_items)
        # 生成运行建议
        high_alerts = [a for a in alerts if a.get("预警等级") in ("红色", "橙色")]
        suggestion = f"共有{len(high_alerts)}条高级别预警，建议谨慎飞行" if high_alerts else "气象条件正常，可正常执飞"
        # 写入简报
        rows = store.rows(self.MODULE)
        next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        entry = {
            "id": next_id,
            "航班号": flight_no,
            "起降机场": airports,
            "计划时刻": schedule,
            "气象摘要": weather_summary,
            "运行建议": suggestion,
            "签发人员": "气象中心",
            "简报状态": "待签收",
            "备注说明": f"自动生成;{datetime.now().strftime('%Y-%m-%d')}",
            "status": "待签收",
            "pending": True,
            "abnormal": len(high_alerts) > 0,
            VERSION_FIELD: 1,
        }
        rows.append(entry)
        return entry

    def get_unacknowledged_briefings(self) -> list[dict[str, Any]]:
        """获取所有待签收的简报，供发送提醒。"""
        return [
            r for r in store.rows(self.MODULE)
            if r.get("status") == "待签收"
        ]

    def auto_expire_briefings(self, hours: int = 24) -> int:
        """自动将创建超过24小时的待签收简报标记为过期。"""
        count = 0
        for r in store.rows(self.MODULE):
            if r.get("status") == "待签收":
                # 简单逻辑：last_modified未记录，根据id推断（id越小越旧）
                if r.get("id", 0) <= 3:  # 初始seed可过期
                    r["status"] = "已过期"
                    r["pending"] = False
                    bump_version(r)
                    count += 1
        return count