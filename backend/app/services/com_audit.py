"""交叉验证领域服务：多源数据对比、校准结果验证与一致性审计。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ComAuditService(BaseModuleService):
    MODULE = "com_audit"
    ENTITY = "验证记录"
    OPERATION_TERM = "确认处置"
    LIST_FIELDS = ["验证对象", "对比来源", "偏差阈值", "验证结果", "验证日期", "验证人员", "处置状态", "备注说明"]
    REQUIRED_FIELDS = ["验证对象", "对比来源", "偏差阈值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已关闭"]
    ACTION_RULES = {"确认处置": "已确认", "追加验证": "待确认", "关闭记录": "已关闭"}
    NEGATIVE_ACTIONS = []

    def cross_validate_calibration(self, station_code: str) -> dict[str, Any]:
        """交叉验证校准结果：将校准后的数据与观测原始数据逐条对比。"""
        obs_records = [
            r for r in store.rows("observation")
            if r.get("观测站点") == station_code and r.get("status") in ("已审核", "已封存")
        ]
        cal_records = [
            r for r in store.rows("calibration")
            if r.get("station_code") == station_code and r.get("status") == "已签认"
        ]
        deviations = []
        for obs in obs_records:
            try:
                obs_temp = float(obs.get("气温", 0))
            except (ValueError, TypeError):
                continue
            for cal in cal_records:
                if station_code in cal.get("校准对象", ""):
                    try:
                        cal_val = float(cal.get("校准后值", obs_temp))
                        dev_pct = abs(cal_val - obs_temp) / max(abs(obs_temp), 1) * 100
                        if dev_pct > 5:
                            deviations.append({
                                "obs_id": obs["id"],
                                "cal_id": cal["id"],
                                "obs_value": obs_temp,
                                "cal_value": cal_val,
                                "deviation_pct": round(dev_pct, 2),
                            })
                    except (ValueError, TypeError, ZeroDivisionError):
                        pass
        # 将偏差记录写入交叉验证
        if deviations:
            self._record_deviations(station_code, deviations)
        return {
            "station_code": station_code,
            "obs_count": len(obs_records),
            "cal_count": len(cal_records),
            "deviations_found": len(deviations),
            "deviations": deviations,
        }

    def audit_quality_consistency(self) -> dict[str, Any]:
        """审计质量评估的一致性：检查各站点评估分数与原始数据是否匹配。"""
        quality_records = [
            r for r in store.rows("quality")
            if r.get("status") in ("已签认",)
        ]
        inconsistencies = []
        for qr in quality_records:
            obj = qr.get("评估对象", "")
            try:
                score = float(qr.get("评估得分", 100))
            except (ValueError, TypeError):
                continue
            # 从评估对象提取站点代码
            # 简单检查：分数低于50应该有异常记录匹配
            if score < 50:
                anomalies = [
                    r for r in store.rows("observation")
                    if r.get("status") == "草稿" and r.get("abnormal")
                ]
                if len(anomalies) == 0:
                    inconsistencies.append({
                        "quality_id": qr["id"],
                        "object": obj,
                        "score": score,
                        "issue": "低分但没有对应的异常观测记录",
                    })
        return {
            "quality_records_checked": len(quality_records),
            "inconsistencies": inconsistencies,
        }

    def _record_deviations(self, station_code: str, deviations: list[dict[str, Any]]) -> None:
        """将发现的偏差记录到交叉验证模块。"""
        rows = store.rows(self.MODULE)
        next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        for dev in deviations[:5]:  # 最多记录5条，避免膨胀
            entry = {
                "id": next_id,
                "验证对象": f"站点{station_code}校准验证",
                "对比来源": f"观测记录#{dev['obs_id']} vs 校准记录#{dev['cal_id']}",
                "偏差阈值": "5%",
                "验证结果": f"偏差{dev['deviation_pct']}%超出阈值",
                "验证日期": datetime.now().strftime("%Y-%m-%d"),
                "验证人员": "自动验证系统",
                "处置状态": "待确认",
                "备注说明": f"自动交叉验证;obs={dev['obs_value']},cal={dev['cal_value']}",
                "status": "待确认",
                "pending": True,
                "abnormal": True,
            }
            rows.append(entry)
            next_id += 1