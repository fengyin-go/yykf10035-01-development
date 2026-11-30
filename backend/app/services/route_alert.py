"""航线预警领域服务：风险评估、升级与趋势分析联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService, bump_version
from app.store import store


class RouteAlertService(BaseModuleService):
    MODULE = "route_alert"
    ENTITY = "预警单"
    OPERATION_TERM = "确认发布"
    LIST_FIELDS = ["预警编号", "航线编号", "预警类型", "影响航段", "预警等级", "生效时间", "预计解除", "处置状态", "备注说明"]
    REQUIRED_FIELDS = ["航线编号", "预警类型", "影响航段"]
    STATUS_ORDER = ["草稿", "待确认", "已发布", "已解除"]
    # 「升级预警」不走通用状态动作：升级必须携带目标等级，并联动通知其他待核航班、
    # 登记办理中的核验冲突，统一由 escalate_alert_level（跨模块接口）办理。
    ACTION_RULES = {"确认发布": "已发布", "解除预警": "已解除"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "升级预警":
            return None, "预警升级请在航线预警页选择「升级预警」并指定目标等级（联动通知待核航班）"
        return super().run_action(entry_id, action)

    def assess_route_risk(
        self, route_id: str, observations: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """根据气象观测数据评估航线风险等级。"""
        if observations is None:
            observations = [
                r for r in store.rows("observation")
                if r.get("status") in ("已审核", "已封存")
            ]
        risks = {
            "低能见度": 0,  # 能见度<1000m
            "强风": 0,       # 风速>15m/s(简化为数值>15)
            "低温": 0,       # 气温<-20℃
            "低气压": 0,     # 气压<900hPa
        }
        for obs in observations:
            try:
                vis = float(obs.get("能见度", 9999))
                if vis < 1000:
                    risks["低能见度"] += 1
            except (ValueError, TypeError):
                pass
            try:
                wind = float(obs.get("风速风向", 0))
                if wind > 15:
                    risks["强风"] += 1
            except (ValueError, TypeError):
                pass
            try:
                temp = float(obs.get("气温", 0))
                if temp < -20:
                    risks["低温"] += 1
            except (ValueError, TypeError):
                pass
            try:
                pressure = float(obs.get("气压", 9999))
                if 0 < pressure < 900:
                    risks["低气压"] += 1
            except (ValueError, TypeError):
                pass
        total_hits = sum(risks.values())
        if total_hits >= 5:
            level = "红色"
        elif total_hits >= 3:
            level = "橙色"
        elif total_hits >= 1:
            level = "黄色"
        else:
            level = "绿色"
        return {
            "route_id": route_id,
            "risk_level": level,
            "risk_factors": {k: v for k, v in risks.items() if v > 0},
            "total_hits": total_hits,
        }

    def _fanout_alert_change(self, alert: dict[str, Any], old_level: str, new_level: str) -> dict[str, Any]:
        """预警升级后通知同航段、同时段的其他待核航班，并标记办理中的核验冲突。

        - 通知范围：起降机场与预警航线一致、计划时刻落在预警生效窗口内的待签收简报，
          预警仍要送达这些待核航班（包括正在办理起飞核验的 CA810 本班次）。
        - 冲突标记：对仍在「核验中」的起飞核验单写入冲突记录，由签派员在办结时给出结果。
        """
        from app.services.takeoff_check import TakeoffCheckService

        route = str(alert.get("航线编号", ""))
        window_start = str(alert.get("生效时间", ""))
        window_end = str(alert.get("预计解除", ""))
        affected_briefings: list[dict[str, Any]] = []
        for briefing in store.rows("flight_briefing"):
            if briefing.get("status") != "待签收":
                continue
            if str(briefing.get("起降机场", "")) != route:
                continue
            schedule = str(briefing.get("计划时刻", ""))
            if window_start <= schedule <= window_end:
                affected_briefings.append(briefing)

        notif_rows = store.rows("notification")
        next_id = max((int(r.get("id", 0)) for r in notif_rows), default=0) + 1
        notifications: list[dict[str, Any]] = []
        for briefing in affected_briefings:
            notification = {
                "id": next_id,
                "预警内容": (
                    f"预警{alert.get('预警编号', '')}等级由{old_level}升级为{new_level}，"
                    f"涉及航班{briefing.get('航班号', '')}({briefing.get('计划时刻', '')})"
                ),
                "发布范围": "签派中心",
                "发布渠道": "系统通知",
                "发布时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "接收确认": "待确认",
                "撤销条件": "预警解除后撤销",
                "发布状态": "已发布",
                "备注说明": f"升级联动(route_alert#{alert.get('id')};flight_briefing#{briefing.get('id')})",
                "status": "已发布",
                "pending": False,
                "abnormal": True,
            }
            notif_rows.append(notification)
            notifications.append(notification)
            next_id += 1

        conflicts = TakeoffCheckService().mark_alert_conflicts(alert, old_level, new_level)
        return {
            "notified_flights": [
                {"briefing_id": b.get("id"), "航班号": b.get("航班号"), "计划时刻": b.get("计划时刻")}
                for b in affected_briefings
            ],
            "notification_ids": [n["id"] for n in notifications],
            "conflict_checks": conflicts,
        }

    def escalate_alert_level(self, alert_id: int, new_level: str) -> dict[str, Any] | None:
        """升级已有预警等级。"""
        alert = self.get_entry(alert_id)
        if alert is None:
            return None
        current = alert.get("预警等级", "")
        if current == new_level:
            return {"id": alert_id, "old_level": current, "new_level": new_level, "changed": False}
        alert["预警等级"] = new_level
        alert["备注说明"] = f"原等级{current}升级为{new_level};{alert.get('备注说明','')}"
        new_version = bump_version(alert)
        # 同步触发通知：其他待核航班仍要收到升级后的预警，办理中的核验单登记冲突。
        fanout = self._fanout_alert_change(alert, current, new_level)
        # 保留一条升级联动通知，兼容原有链路展示。
        notif_rows = store.rows("notification")
        next_id = max((int(r.get("id", 0)) for r in notif_rows), default=0) + 1
        notif_rows.append({
            "id": next_id,
            "预警内容": f"航线{alert.get('航线编号','')}预警等级由{current}升级为{new_level}",
            "发布范围": "签派中心",
            "发布渠道": "系统通知",
            "发布时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "接收确认": "待确认",
            "撤销条件": "预警解除后撤销",
            "发布状态": "已发布",
            "备注说明": f"升级联动(route_alert#{alert_id})",
            "status": "已发布",
            "pending": False,
            "abnormal": True,
        })
        fanout["summary_notification_id"] = next_id
        return {
            "id": alert_id,
            "old_level": current,
            "new_level": new_level,
            "changed": True,
            "alert_version": new_version,
            **fanout,
        }

    def batch_risk_assessment(self, route_ids: list[str]) -> list[dict[str, Any]]:
        """对多条航线执行批量风险评估，返回风险排序结果。"""
        results = [self.assess_route_risk(rid) for rid in route_ids]
        level_order = {"红色": 4, "橙色": 3, "黄色": 2, "绿色": 1}
        results.sort(key=lambda x: level_order.get(x["risk_level"], 0), reverse=True)
        return results
