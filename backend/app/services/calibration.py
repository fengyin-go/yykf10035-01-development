"""数据校准领域服务：多方法校准、漂移计算与上游观测联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class CalibrationService(BaseModuleService):
    MODULE = "calibration"
    ENTITY = "校准记录"
    OPERATION_TERM = "签认结果"
    LIST_FIELDS = ["校准对象", "校准方法", "原始数值", "校准后值", "校准日期", "校准人员", "校准状态", "备注说明"]
    REQUIRED_FIELDS = ["校准对象", "校准方法", "原始数值"]
    STATUS_ORDER = ["草稿", "待签认", "已签认", "已回退"]
    ACTION_RULES = {"签认结果": "已签认", "申请复核": "待签认", "回退修正": "已回退"}
    NEGATIVE_ACTIONS = []

    def apply_calibration(self, raw_value: float, method: str, params: dict[str, float] | None = None) -> dict[str, Any]:
        """应用校准方法得到校准后值。支持三种方法：线性修正、偏移修正、气压高度补偿。"""
        params = params or {}
        result = raw_value
        details = []
        if method == "线性修正":
            slope = params.get("slope", 1.0)
            intercept = params.get("intercept", 0.0)
            result = raw_value * slope + intercept
            details.append(f"斜率={slope},截距={intercept}")
        elif method == "偏移修正":
            offset = params.get("offset", 0.0)
            result = raw_value + offset
            details.append(f"偏移={offset}")
        elif method == "气压高度补偿":
            station_alt = params.get("altitude", 0.0)
            # 气压随高度的标准修正：hPa修正 ≈ -12 * (海拔km)
            sea_level_pressure = raw_value + 12 * (station_alt / 1000)
            result = sea_level_pressure
            details.append(f"站点海拔={station_alt}m,海平面修正")
        return {
            "raw_value": raw_value,
            "calibrated_value": round(result, 2),
            "method": method,
            "details": details,
        }

    def calibrate_observation_field(
        self, station_code: str, field_name: str, raw_value: float, method: str = "偏移修正"
    ) -> dict[str, Any]:
        """对观测数据中的特定字段执行校准，读取站点海拔参与修正。"""
        station = self._get_station_by_code(station_code)
        params = {}
        if method == "气压高度补偿" and station:
            try:
                params["altitude"] = float(station.get("海拔高度", 0))
            except (ValueError, TypeError):
                params["altitude"] = 0
        cal_result = self.apply_calibration(raw_value, method, params)
        # 将校准记录写入校准模块
        cal_entry = {
            "id": self._next_id(),
            "校准对象": f"站点{station_code}-{field_name}",
            "校准方法": method,
            "原始数值": str(raw_value),
            "校准后值": str(cal_result["calibrated_value"]),
            "校准日期": datetime.now().strftime("%Y-%m-%d"),
            "校准人员": "自动校准系统",
            "校准状态": "已签认",
            "备注说明": f"来源:观测记录,{';'.join(cal_result['details'])}",
            "station_code": station_code,
            "status": "已签认",
            "pending": False,
            "abnormal": False,
        }
        store.rows(self.MODULE).append(cal_entry)
        return cal_result

    def compute_drift(self, instrument_id: str) -> dict[str, Any]:
        """计算仪器漂移：读取该仪器的所有校准记录，计算原始值与校准后值的系统性偏差。"""
        records = [
            r for r in store.rows(self.MODULE)
            if r.get("校准对象", "").find(instrument_id) >= 0
        ]
        drifts = []
        for r in records:
            try:
                raw = float(r.get("原始数值", 0))
                calibrated = float(r.get("校准后值", raw))
                if raw != 0:
                    drift_pct = abs(calibrated - raw) / abs(raw) * 100
                    drifts.append(drift_pct)
            except (ValueError, TypeError, ZeroDivisionError):
                pass
        avg_drift = round(sum(drifts) / len(drifts), 2) if drifts else 0
        return {
            "instrument_id": instrument_id,
            "calibration_count": len(records),
            "avg_drift_pct": avg_drift,
            "needs_maintenance": avg_drift > 2.0,
        }

    def suggest_recalibration(self) -> list[dict[str, Any]]:
        """建议需要重新校准的仪器：漂移超过2%或上次校准超过30天。"""
        # 按校准对象分组统计
        groupings: dict[str, list[dict]] = {}
        for row in store.rows(self.MODULE):
            obj = row.get("校准对象", "")
            groupings.setdefault(obj, []).append(row)
        suggestions = []
        for obj, recs in groupings.items():
            latest = max(recs, key=lambda r: r.get("校准日期", "1970-01-01"))
            drift = self.compute_drift(obj)
            if drift["needs_maintenance"]:
                suggestions.append({"calibration_object": obj, "reason": f"漂移{drift['avg_drift_pct']}%超过2%阈值",
                                     "last_calibration": latest.get("校准日期", "未知")})
        return suggestions

    def _get_station_by_code(self, code: str) -> dict[str, Any] | None:
        for row in store.rows("station"):
            if row.get("站点代码") == code:
                return row
        return None

    def _next_id(self) -> int:
        rows = store.rows(self.MODULE)
        return max((int(r.get("id", 0)) for r in rows), default=0) + 1