"""设备运维领域服务：站点设备保养、故障报修与仪器校准联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class CapacityService(BaseModuleService):
    MODULE = "capacity"
    ENTITY = "设备"
    OPERATION_TERM = "审批保养"
    LIST_FIELDS = ["设备名称", "所属站点", "上次保养", "保养周期", "故障记录", "维护人员", "设备状态", "备注说明"]
    REQUIRED_FIELDS = ["设备名称", "所属站点", "上次保养"]
    STATUS_ORDER = ["草稿", "待保养", "已保养", "已报废"]
    ACTION_RULES = {"审批保养": "已保养", "报修故障": "草稿", "确认修复": "已保养"}
    NEGATIVE_ACTIONS = ["报修故障"]

    def get_equipment_by_station(self, station_name: str) -> list[dict[str, Any]]:
        """获取指定站点的设备清单。"""
        return [
            r for r in store.rows(self.MODULE)
            if r.get("所属站点") == station_name
        ]

    def check_maintenance_due(self, equipment_id: int) -> dict[str, Any]:
        """检查设备是否到了保养周期。"""
        equipment = self.get_entry(equipment_id)
        if equipment is None:
            return {"equipment_id": equipment_id, "due": False, "reason": "设备不存在"}
        import datetime as dt
        from datetime import timedelta
        try:
            last_maint = dt.date.fromisoformat(equipment.get("上次保养", "1970-01-01"))
        except (ValueError, TypeError):
            return {"equipment_id": equipment_id, "due": True, "reason": "保养日期无效"}
        # 解析保养周期（天）
        cycle_str = equipment.get("保养周期", "90")
        try:
            cycle_days = int(cycle_str) if cycle_str.isdigit() else 90
        except (ValueError, TypeError):
            cycle_days = 90
        next_maint = last_maint + timedelta(days=cycle_days)
        today = dt.date.today()
        due = today >= next_maint
        return {
            "equipment_id": equipment_id,
            "equipment_name": equipment.get("设备名称", ""),
            "last_maintenance": str(last_maint),
            "next_maintenance": str(next_maint),
            "cycle_days": cycle_days,
            "due": due,
            "days_overdue": (today - next_maint).days if due else 0,
        }

    def scan_maintenance_due_equipment(self) -> list[dict[str, Any]]:
        """扫描所有需要保养的设备。"""
        results = []
        for row in store.rows(self.MODULE):
            if row.get("status") not in ("已报废",):
                check = self.check_maintenance_due(row["id"])
                if check.get("due"):
                    results.append(check)
        return results

    def auto_schedule_maintenance(self) -> list[dict[str, Any]]:
        """自动为到期设备创建保养计划（修改状态为待保养）。"""
        due = self.scan_maintenance_due_equipment()
        scheduled = []
        for item in due:
            eq = self.get_entry(item["equipment_id"])
            if eq:
                if eq["status"] not in ("待保养", "已保养"):
                    eq["status"] = "待保养"
                    eq["pending"] = True
                scheduled.append({
                    "equipment_id": item["equipment_id"],
                    "name": item["equipment_name"],
                    "days_overdue": item["days_overdue"],
                })
        return scheduled