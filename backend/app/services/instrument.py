"""仪器管理领域服务：仪器检定、校准联动与报废评估。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class InstrumentService(BaseModuleService):
    MODULE = "instrument"
    ENTITY = "仪器"
    OPERATION_TERM = "审核配置"
    LIST_FIELDS = ["仪器名称", "型号规格", "安装位置", "检定日期", "下次检定", "计量单位", "仪器状态", "备注说明"]
    REQUIRED_FIELDS = ["仪器名称", "型号规格", "安装位置"]
    STATUS_ORDER = ["草稿", "待检定", "已配置", "已报废"]
    ACTION_RULES = {"审核配置": "已配置", "送检校准": "待检定", "标记报废": "已报废"}
    NEGATIVE_ACTIONS = ["标记报废"]

    def get_instruments_by_station(self, station_name: str) -> list[dict[str, Any]]:
        """获取指定站点的仪器清单。"""
        return [
            r for r in store.rows(self.MODULE)
            if station_name in r.get("安装位置", "")
        ]

    def check_calibration_due(self, instrument_id: int) -> dict[str, Any]:
        """检查仪器是否需要送检：上次检定超过检定周期阈值。"""
        instrument = self.get_entry(instrument_id)
        if instrument is None:
            return {"instrument_id": instrument_id, "due": False, "reason": "仪器不存在"}
        import datetime as dt
        from datetime import timedelta
        try:
            cal_date = dt.date.fromisoformat(instrument.get("检定日期", "1970-01-01"))
        except (ValueError, TypeError):
            return {"instrument_id": instrument_id, "due": True, "reason": "检定日期无效"}
        next_due = cal_date + timedelta(days=365)
        today = dt.date.today()
        due = today >= next_due
        return {
            "instrument_id": instrument_id,
            "instrument_name": instrument.get("仪器名称", ""),
            "last_calibration": str(cal_date),
            "next_due": str(next_due),
            "due": due,
            "days_overdue": (today - next_due).days if due else 0,
        }

    def scan_calibration_due_instruments(self) -> list[dict[str, Any]]:
        """扫描所有需要送检的仪器。"""
        results = []
        for row in store.rows(self.MODULE):
            if row.get("status") not in ("已报废",):
                check = self.check_calibration_due(row["id"])
                if check.get("due"):
                    results.append(check)
        return results

    def link_calibration_result(self, instrument_id: int, cal_result: dict[str, Any]) -> None:
        """将校准结果关联到仪器，更新检定日期。"""
        instrument = self.get_entry(instrument_id)
        if instrument:
            instrument["检定日期"] = datetime.now().strftime("%Y-%m-%d")
            instrument["备注说明"] = f"校准联动:漂移{cal_result.get('avg_drift_pct','?')}%;{instrument.get('备注说明','')}"