"""周期复盘领域服务：质量回溯、改进跟踪与手册更新联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReviewCycleService(BaseModuleService):
    MODULE = "review_cycle"
    ENTITY = "复盘记录"
    OPERATION_TERM = "确认复盘"
    LIST_FIELDS = ["复盘周期", "覆盖范围", "数据准确率", "遗漏次数", "改进措施", "复盘人员", "复盘状态", "备注说明"]
    REQUIRED_FIELDS = ["复盘周期", "覆盖范围", "数据准确率"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "措施已落实"]
    ACTION_RULES = {"确认复盘": "已确认", "落实措施": "待确认", "关闭循环": "措施已落实"}
    NEGATIVE_ACTIONS = []

    def generate_from_quality_data(self, period: str) -> dict[str, Any]:
        """基于质量评估数据生成周期复盘报告。"""
        quality_records = [
            r for r in store.rows("quality")
            if r.get("status") in ("已签认", "已整改")
        ]
        scores = []
        anomaly_total = 0
        for qr in quality_records:
            try:
                scores.append(float(qr.get("评估得分", 0)))
            except (ValueError, TypeError):
                pass
            try:
                anomaly_total += int(qr.get("异常次数", 0))
            except (ValueError, TypeError):
                pass
        avg_score = round(sum(scores) / max(len(scores), 1), 1)
        accuracy = round(avg_score, 1)
        missed = anomaly_total
        # 生成改进措施
        improvements = []
        if avg_score < 70:
            improvements.append("加强观测仪器校准频率")
        if anomaly_total > 5:
            improvements.append("增加人工复核环节")
        if not improvements:
            improvements.append("维持当前质量控制流程")
        rows = store.rows(self.MODULE)
        next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        entry = {
            "id": next_id,
            "复盘周期": period,
            "覆盖范围": f"质量评估{len(quality_records)}条",
            "数据准确率": str(accuracy),
            "遗漏次数": str(missed),
            "改进措施": ";".join(improvements),
            "复盘人员": "自动复盘系统",
            "复盘状态": "待确认",
            "备注说明": f"基于质量数据生成;质量记录{len(quality_records)}条",
            "status": "待确认",
            "pending": True,
            "abnormal": avg_score < 70,
        }
        rows.append(entry)
        return entry

    def get_pending_implementations(self) -> list[dict[str, Any]]:
        """获取所有已确认但措施未落实的复盘记录。"""
        return [
            r for r in store.rows(self.MODULE)
            if r.get("status") == "已确认"
        ]

    def track_improvement_progress(self, review_id: int) -> dict[str, Any]:
        """追踪改进措施的执行进度。"""
        review = self.get_entry(review_id)
        if review is None:
            return {"review_id": review_id, "progress": "未找到复盘记录"}
        improvements = review.get("改进措施", "")
        if not improvements:
            return {"review_id": review_id, "progress": "无改进措施"}
        items = improvements.split(";")
        # 检查是否有对应的手册修订记录
        regulation_records = [
            r for r in store.rows("regulation")
            if f"review_cycle#{review_id}" in r.get("备注说明", "")
        ]
        completed = len(regulation_records) > 0
        return {
            "review_id": review_id,
            "improvement_items": items,
            "total_items": len(items),
            "regulation_updates": len(regulation_records),
            "progress_pct": 100 if completed else (50 if review.get("status") == "已确认" else 0),
        }

    def batch_review_cycle(self, period: str) -> list[dict[str, Any]]:
        """批量执行周期复盘：生成报告+检查改进+归档。"""
        report = self.generate_from_quality_data(period)
        pending = self.get_pending_implementations()
        results = [{"action": "生成复盘", "entry_id": report["id"]}]
        for p in pending:
            progress = self.track_improvement_progress(p["id"])
            results.append({"action": "跟踪改进", "review_id": p["id"], "progress": progress["progress_pct"]})
        return results