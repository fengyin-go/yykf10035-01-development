"""人员培训领域服务：培训需求分析、考核追踪与资质管理。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TrainingService(BaseModuleService):
    MODULE = "training"
    ENTITY = "培训记录"
    OPERATION_TERM = "确认培训"
    LIST_FIELDS = ["培训主题", "培训对象", "培训日期", "培训时长", "考核结果", "讲师姓名", "培训状态", "备注说明"]
    REQUIRED_FIELDS = ["培训主题", "培训对象", "培训日期"]
    STATUS_ORDER = ["草稿", "待确认", "已完成", "需重修"]
    ACTION_RULES = {"确认培训": "已完成", "安排重修": "草稿", "关闭记录": "已完成"}
    NEGATIVE_ACTIONS = ["安排重修"]

    def evaluate_training_gap(self, staff_name: str) -> dict[str, Any]:
        """评估人员培训缺口：检查是否有未完成的培训或考核不通过的记录。"""
        records = [
            r for r in store.rows(self.MODULE)
            if staff_name in r.get("培训对象", "")
        ]
        completed = [r for r in records if r.get("status") == "已完成"]
        needs_retraining = [r for r in records if r.get("status") == "需重修"]
        pending = [r for r in records if r.get("status") == "待确认"]
        return {
            "staff_name": staff_name,
            "total_training": len(records),
            "completed": len(completed),
            "needs_retraining": len(needs_retraining),
            "pending": len(pending),
            "has_gap": len(needs_retraining) > 0 or len(pending) > 0,
        }

    def check_staff_readiness(self, staff_name: str, required_topics: list[str]) -> dict[str, Any]:
        """检查人员是否具备特定主题的上岗资质。"""
        records = [
            r for r in store.rows(self.MODULE)
            if staff_name in r.get("培训对象", "") and r.get("status") == "已完成"
        ]
        trained_topics = {r.get("培训主题", "") for r in records}
        missing = [t for t in required_topics if t not in trained_topics]
        return {
            "staff_name": staff_name,
            "required_topics": required_topics,
            "trained_topics": list(trained_topics),
            "missing_topics": missing,
            "ready": len(missing) == 0,
        }

    def auto_schedule_retraining(self) -> list[dict[str, Any]]:
        """自动为需重修人员创建重新培训计划。"""
        needs = [
            r for r in store.rows(self.MODULE)
            if r.get("status") == "需重修"
        ]
        scheduled = []
        for rec in needs:
            rows = store.rows(self.MODULE)
            next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            new_entry = {
                "id": next_id,
                "培训主题": rec.get("培训主题", ""),
                "培训对象": rec.get("培训对象", ""),
                "培训日期": datetime.now().strftime("%Y-%m-%d"),
                "培训时长": rec.get("培训时长", "4小时"),
                "考核结果": "待考核",
                "讲师姓名": rec.get("讲师姓名", ""),
                "培训状态": "草稿",
                "备注说明": f"重修安排;来源training#{rec['id']}",
                "status": "草稿",
                "pending": True,
                "abnormal": False,
            }
            rows.append(new_entry)
            scheduled.append({"staff": rec.get("培训对象",""), "topic": rec.get("培训主题",""), "new_id": next_id})
        return scheduled