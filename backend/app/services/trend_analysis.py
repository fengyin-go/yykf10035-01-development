"""趋势分析领域服务：观测数据趋势检测、预测与航线预警联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TrendAnalysisService(BaseModuleService):
    MODULE = "trend_analysis"
    ENTITY = "分析报告"
    OPERATION_TERM = "确认结论"
    LIST_FIELDS = ["分析对象", "分析时段", "分析指标", "趋势描述", "分析日期", "分析人员", "结论状态", "备注说明"]
    REQUIRED_FIELDS = ["分析对象", "分析时段", "分析指标"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已采用"]
    ACTION_RULES = {"确认结论": "已确认", "修订分析": "待确认", "正式采用": "已采用"}
    NEGATIVE_ACTIONS = []

    def analyze_observation_trend(
        self, station_code: str, metric: str = "气温"
    ) -> dict[str, Any]:
        """对指定站点指定指标做趋势检测：比较最新5条与全部均值的偏离。"""
        records = [
            r for r in store.rows("observation")
            if r.get("观测站点") == station_code and r.get("status") in ("已审核", "已封存")
        ]
        if len(records) < 3:
            return {"station_code": station_code, "metric": metric, "trend": "数据不足", "confidence": 0}
        values = []
        for r in records:
            try:
                values.append(float(r.get(metric, 0)))
            except (ValueError, TypeError):
                pass
        if len(values) < 3:
            return {"station_code": station_code, "metric": metric, "trend": "数据不足", "confidence": 0}
        all_avg = sum(values) / len(values)
        recent = values[-5:] if len(values) >= 5 else values
        recent_avg = sum(recent) / len(recent)
        deviation = recent_avg - all_avg
        pct_change = (deviation / all_avg * 100) if all_avg != 0 else 0
        if abs(pct_change) < 5:
            trend = "稳定"
        elif pct_change > 0:
            trend = "上升" if metric in ("气温", "气压", "风速风向") else "改善"
        else:
            trend = "下降" if metric in ("气温", "气压", "风速风向") else "恶化"
        confidence = min(abs(pct_change) / 10 * 100, 100)
        return {
            "station_code": station_code,
            "metric": metric,
            "all_avg": round(all_avg, 2),
            "recent_avg": round(recent_avg, 2),
            "pct_change": round(pct_change, 2),
            "trend": trend,
            "confidence": round(confidence, 1),
            "sample_size": len(values),
        }

    def predict_deterioration(self, station_code: str) -> dict[str, Any]:
        """预测站点气象条件恶化风险：综合气温、气压、能见度趋势。"""
        temp_trend = self.analyze_observation_trend(station_code, "气温")
        pressure_trend = self.analyze_observation_trend(station_code, "气压")
        visibility_trend = self.analyze_observation_trend(station_code, "能见度")
        warnings = []
        if temp_trend.get("trend") == "上升" and temp_trend.get("recent_avg", 0) > 35:
            warnings.append("气温偏高趋势")
        if pressure_trend.get("trend") == "下降" and pressure_trend.get("recent_avg", 1000) < 950:
            warnings.append("气压偏低趋势")
        if visibility_trend.get("trend") in ("下降", "恶化") and visibility_trend.get("recent_avg", 9999) < 3000:
            warnings.append("能见度恶化趋势")
        risk = "高" if len(warnings) >= 2 else ("中" if len(warnings) == 1 else "低")
        result = {
            "station_code": station_code,
            "temperature": temp_trend,
            "pressure": pressure_trend,
            "visibility": visibility_trend,
            "warnings": warnings,
            "deterioration_risk": risk,
        }
        # 高风险时自动记录趋势分析
        if risk == "高":
            self._record_trend_report(station_code, result)
        return result

    def _record_trend_report(self, station_code: str, analysis: dict[str, Any]) -> None:
        """将趋势分析结果记录下来。"""
        rows = store.rows(self.MODULE)
        next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        warnings_str = ";".join(analysis.get("warnings", []))
        entry = {
            "id": next_id,
            "分析对象": f"站点{station_code}趋势",
            "分析时段": datetime.now().strftime("%Y-%m"),
            "分析指标": "气温/气压/能见度",
            "趋势描述": f"恶化风险{analysis.get('deterioration_risk','')}:{warnings_str}",
            "分析日期": datetime.now().strftime("%Y-%m-%d"),
            "分析人员": "自动分析系统",
            "结论状态": "待确认",
            "备注说明": f"自动趋势检测,置信度参考各指标",
            "status": "待确认",
            "pending": True,
            "abnormal": True,
        }
        rows.append(entry)

    def batch_station_trends(self) -> list[dict[str, Any]]:
        """批量分析所有站点趋势，返回恶化风险排序。"""
        stations = set(
            r.get("观测站点", "")
            for r in store.rows("observation")
            if r.get("status") in ("已审核", "已封存")
        )
        results = []
        for code in stations:
            if code:
                results.append(self.predict_deterioration(code))
        risk_order = {"高": 3, "中": 2, "低": 1}
        results.sort(key=lambda x: risk_order.get(x["deterioration_risk"], 0), reverse=True)
        return results