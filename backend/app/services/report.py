"""气象报告领域服务：报告生成、航线影响评估与分发联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReportService(BaseModuleService):
    MODULE = "report"
    ENTITY = "报告单"
    OPERATION_TERM = "签发生效"
    LIST_FIELDS = ["报告类型", "发布单位", "有效时段", "影响范围", "签发人员", "签发日期", "报告状态", "备注说明"]
    REQUIRED_FIELDS = ["报告类型", "发布单位", "有效时段"]
    STATUS_ORDER = ["草稿", "待签发", "已生效", "已废止"]
    ACTION_RULES = {"签发生效": "已生效", "修订内容": "待签发", "废止报告": "已废止"}
    NEGATIVE_ACTIONS = []

    def generate_from_routes(self, route_ids: list[str]) -> dict[str, Any]:
        """基于航线列表生成汇总气象报告。"""
        route_alerts = [
            r for r in store.rows("route_alert")
            if r.get("航线编号") in route_ids
        ]
        route_summary = "; ".join(
            f"{r.get('航线编号','')}({r.get('预警等级','')}/{r.get('预警类型','')})"
            for r in route_alerts
        )
        rows = store.rows(self.MODULE)
        next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        entry = {
            "id": next_id,
            "报告类型": "航线气象报告",
            "发布单位": "气象中心",
            "有效时段": datetime.now().strftime("%Y-%m-%d"),
            "影响范围": f"{len(route_ids)}条航线",
            "签发人员": "自动生成",
            "签发日期": datetime.now().strftime("%Y-%m-%d"),
            "报告状态": "已生效",
            "备注说明": f"航线覆盖:{route_summary}",
            "status": "已生效",
            "pending": False,
            "abnormal": any(r.get("预警等级") in ("红色", "橙色") for r in route_alerts),
        }
        rows.append(entry)
        return entry

    def get_effective_reports(self) -> list[dict[str, Any]]:
        """获取当前有效的报告清单。"""
        return [
            r for r in store.rows(self.MODULE)
            if r.get("status") == "已生效"
        ]

    def auto_expire_old_reports(self, days_old: int = 30) -> int:
        """自动废止超过指定天数的已生效报告。"""
        import datetime as dt
        from datetime import timedelta
        cutoff = dt.date.today() - timedelta(days=days_old)
        count = 0
        for r in store.rows(self.MODULE):
            if r.get("status") != "已生效":
                continue
            try:
                issue_date = dt.date.fromisoformat(r.get("签发日期", "1970-01-01"))
            except (ValueError, TypeError):
                continue
            if issue_date <= cutoff:
                r["status"] = "已废止"
                r["pending"] = False
                count += 1
        return count