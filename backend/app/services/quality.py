"""质量评估领域服务：数据质量打分、异常关联与预警触发。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class QualityService(BaseModuleService):
    MODULE = "quality"
    ENTITY = "评估记录"
    OPERATION_TERM = "签认评估"
    LIST_FIELDS = ["评估对象", "评估标准", "数据完整率", "异常次数", "评估得分", "评估人员", "评估状态", "备注说明"]
    REQUIRED_FIELDS = ["评估对象", "评估标准", "数据完整率"]
    STATUS_ORDER = ["草稿", "待签认", "已签认", "已整改"]
    ACTION_RULES = {"签认评估": "已签认", "申诉反馈": "待签认", "提交整改": "已整改"}
    NEGATIVE_ACTIONS = []

    def evaluate_station_quality(
        self, station_code: str, anomalies: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """对单个站点的数据质量做多维度评分（0-100）。"""
        observations = [
            r for r in store.rows("observation")
            if r.get("观测站点") == station_code
        ]
        total_obs = len(observations)
        if total_obs == 0:
            return {"station_code": station_code, "score": 100, "completeness": 100,
                    "anomaly_rate": 0, "level": "优", "details": "无观测记录"}
        # 完整率：检查每条观测的必填字段（气温、气压、能见度）非空
        complete = sum(
            1 for o in observations
            if o.get("气温") and o.get("气压") and o.get("能见度")
        )
        completeness = round(complete / total_obs * 100, 1)
        # 异常率：从传入的异常清单匹配
        if anomalies is None:
            from app.services.observation import ObservationService
            obs_svc = ObservationService()
            anomaly_list = obs_svc.scan_all_anomalies()
            station_anomalies = [
                a for a in anomaly_list
                if any(o["观测站点"] == station_code for o in observations if o["id"] == a.get("entry_id"))
            ]
        else:
            station_anomalies = anomalies
        anomaly_count = len(station_anomalies)
        anomaly_rate = round(anomaly_count / max(total_obs, 1) * 100, 1)
        # 综合得分：完整率*0.5 + (100-异常率)*0.5
        score = round(completeness * 0.5 + max(0, 100 - anomaly_rate) * 0.5, 1)
        if score >= 90:
            level = "优"
        elif score >= 75:
            level = "良"
        elif score >= 60:
            level = "中"
        else:
            level = "差"
        return {
            "station_code": station_code,
            "score": score,
            "completeness": completeness,
            "anomaly_rate": anomaly_rate,
            "anomaly_count": anomaly_count,
            "total_records": total_obs,
            "level": level,
        }

    def generate_quality_report(self) -> list[dict[str, Any]]:
        """生成全站点质量报告，按得分从低到高排列。"""
        stations = [r.get("站点代码", "") for r in store.rows("station")]
        report = [self.evaluate_station_quality(code) for code in stations if code]
        report.sort(key=lambda x: x["score"])
        return report

    def trigger_quality_alert(
        self, station_code: str, score: float, level: str
    ) -> dict[str, Any] | None:
        """当质量评分低于60分时，触发质量预警记录到预警发布模块。"""
        if score >= 60:
            return None
        notif_rows = store.rows("notification")
        next_id = max((int(r.get("id", 0)) for r in notif_rows), default=0) + 1
        alert = {
            "id": next_id,
            "预警内容": f"站点{station_code}数据质量评为'{level}'（{score}分），建议人工核查",
            "发布范围": "气象中心",
            "发布渠道": "系统通知",
            "发布时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "接收确认": "待确认",
            "撤销条件": "质量回升至60分以上",
            "发布状态": "待审核",
            "备注说明": f"来源:质量评估自动触发,得分={score}",
            "status": "待审核",
            "pending": True,
            "abnormal": True,
        }
        notif_rows.append(alert)
        return alert

    def batch_evaluate_and_alert(self) -> dict[str, Any]:
        """批量评估全部站点质量，对不合格的自动触发预警。返回统计。"""
        report = self.generate_quality_report()
        triggered = 0
        for item in report:
            result = self.trigger_quality_alert(item["station_code"], item["score"], item["level"])
            if result:
                triggered += 1
        # 同时创建一条评估汇总记录
        next_id = max((int(r.get("id", 0)) for r in store.rows(self.MODULE)), default=0) + 1
        summary = {
            "id": next_id,
            "评估对象": "全站点质量评估",
            "评估标准": "数据完整率+异常率综合评分",
            "数据完整率": str(round(sum(r["completeness"] for r in report) / max(len(report), 1), 1)),
            "异常次数": str(sum(r["anomaly_count"] for r in report)),
            "评估得分": str(round(sum(r["score"] for r in report) / max(len(report), 1), 1)),
            "评估人员": "自动评估系统",
            "评估状态": "已签认",
            "备注说明": f"自动触发预警{triggered}条",
            "status": "已签认",
            "pending": False,
            "abnormal": triggered > 0,
        }
        store.rows(self.MODULE).append(summary)
        return {"total_stations": len(report), "triggered_alerts": triggered, "report": report}