"""值班日志领域服务：交接班审计、特情关联与异常跟踪。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ShiftLogService(BaseModuleService):
    MODULE = "shift_log"
    ENTITY = "日志"
    OPERATION_TERM = "审核交接"
    LIST_FIELDS = ["值班日期", "值班人员", "接班人员", "气象概况", "运行异常", "交接事项", "日志状态", "备注说明"]
    REQUIRED_FIELDS = ["值班日期", "值班人员", "接班人员"]
    STATUS_ORDER = ["草稿", "待审核", "已交接", "已归档"]
    ACTION_RULES = {"审核交接": "已交接", "退回修改": "草稿", "归档日志": "已归档"}
    NEGATIVE_ACTIONS = []

    def check_handover_completeness(self, log_id: int) -> dict[str, Any]:
        """检查值班日志的交接完整性。"""
        log = self.get_entry(log_id)
        if log is None:
            return {"log_id": log_id, "complete": False, "missing": ["日志不存在"]}
        missing = []
        if not log.get("接班人员"):
            missing.append("接班人员")
        if not log.get("气象概况"):
            missing.append("气象概况")
        if not log.get("交接事项"):
            missing.append("交接事项")
        return {
            "log_id": log_id,
            "complete": len(missing) == 0,
            "missing": missing,
        }

    def scan_pending_handovers(self) -> list[dict[str, Any]]:
        """扫描所有待审核进行中超过1天的值班日志（模拟超期检测）。"""
        today = datetime.now().strftime("%Y-%m-%d")
        overdue = [
            r for r in store.rows(self.MODULE)
            if r.get("status") == "待审核" and r.get("值班日期", today) < today
        ]
        return [{"log_id": r["id"], "shift_date": r.get("值班日期", ""),
                  "staff": r.get("值班人员", ""), "status": r["status"]} for r in overdue]

    def get_shift_anomaly_summary(self, shift_date: str) -> dict[str, Any]:
        """获取指定日期的值班异常汇总。"""
        logs = [
            r for r in store.rows(self.MODULE)
            if r.get("值班日期") == shift_date
        ]
        if not logs:
            return {"shift_date": shift_date, "total_anomalies": 0, "details": []}
        anomaly_groups = []
        for log in logs:
            anomaly = log.get("运行异常", "")
            if anomaly:
                anomaly_groups.append({"log_id": log["id"], "staff": log.get("值班人员", ""), "anomaly": anomaly})
        # 同时查找同日特情
        incidents = [
            r for r in store.rows("incident")
            if r.get("发生时间", "").startswith(shift_date)
        ]
        return {
            "shift_date": shift_date,
            "total_anomalies": len(anomaly_groups) + len(incidents),
            "shift_anomalies": anomaly_groups,
            "incidents": [{"id": inc["id"], "type": inc.get("特情类型",""), "status": inc.get("status","")}
                           for inc in incidents],
        }

    def auto_archive_old_logs(self, days_old: int = 7) -> int:
        """自动归档超过指定天数的已交接日志。"""
        import datetime as dt
        from datetime import timedelta
        cutoff = dt.date.today() - timedelta(days=days_old)
        count = 0
        for r in store.rows(self.MODULE):
            if r.get("status") != "已交接":
                continue
            try:
                log_date = dt.date.fromisoformat(r.get("值班日期", "1970-01-01"))
            except (ValueError, TypeError):
                continue
            if log_date <= cutoff:
                r["status"] = "已归档"
                r["pending"] = False
                count += 1
        return count