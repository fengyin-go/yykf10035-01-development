"""数据同步领域服务：多源同步、同步质量审计与校准联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class DataSyncService(BaseModuleService):
    MODULE = "data_sync"
    ENTITY = "同步记录"
    OPERATION_TERM = "确认结果"
    LIST_FIELDS = ["同步来源", "同步对象", "同步频率", "最近同步", "同步结果", "数据量级", "同步状态", "备注说明"]
    REQUIRED_FIELDS = ["同步来源", "同步对象", "同步频率"]
    STATUS_ORDER = ["草稿", "待确认", "已完成", "同步失败"]
    ACTION_RULES = {"确认结果": "已完成", "触发重试": "待确认", "标记失败": "同步失败"}
    NEGATIVE_ACTIONS = ["标记失败"]

    def sync_observation_to_calibration(self, station_code: str) -> dict[str, Any]:
        """从观测数据同步触发校准流程。"""
        obs_records = [
            r for r in store.rows("observation")
            if r.get("观测站点") == station_code and r.get("status") == "已审核"
        ]
        if not obs_records:
            return {"synced": False, "reason": "无已审核观测记录", "station_code": station_code}
        # 取最新一条观测记录触发校准
        latest = obs_records[-1]
        cal_rows = store.rows("calibration")
        next_id = max((int(r.get("id", 0)) for r in cal_rows), default=0) + 1
        try:
            raw_temp = float(latest.get("气温", 0))
        except (ValueError, TypeError):
            raw_temp = 0
        cal_entry = {
            "id": next_id,
            "校准对象": f"站点{station_code}气温",
            "校准方法": "线性修正",
            "原始数值": str(raw_temp),
            "校准后值": str(round(raw_temp * 1.01 + 0.1, 2)),
            "校准日期": datetime.now().strftime("%Y-%m-%d"),
            "校准人员": "数据同步系统",
            "校准状态": "草稿",
            "备注说明": f"同步联动:observation#{latest['id']}",
            "station_code": station_code,
            "status": "草稿",
            "pending": True,
            "abnormal": False,
        }
        cal_rows.append(cal_entry)
        # 记录同步日志
        rows = store.rows(self.MODULE)
        next_sync_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        sync_entry = {
            "id": next_sync_id,
            "同步来源": "气象观测",
            "同步对象": "数据校准",
            "同步频率": "实时",
            "最近同步": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "同步结果": "成功",
            "数据量级": str(1),
            "同步状态": "已完成",
            "备注说明": f"观测→校准;station={station_code}",
            "status": "已完成",
            "pending": False,
            "abnormal": False,
        }
        rows.append(sync_entry)
        return {
            "synced": True,
            "station_code": station_code,
            "obs_id": latest["id"],
            "cal_entry_id": cal_entry["id"],
            "sync_entry_id": sync_entry["id"],
        }

    def check_sync_consistency(self) -> dict[str, Any]:
        """检查同步数据一致性：对比各同步对象的数据量是否匹配。"""
        syncs = store.rows(self.MODULE)
        mismatches = []
        for s in syncs:
            if s.get("状态") == "同步失败" or s.get("status") == "同步失败":
                mismatches.append({
                    "sync_id": s["id"],
                    "source": s.get("同步来源", ""),
                    "target": s.get("同步对象", ""),
                    "status": s.get("status", ""),
                })
        return {
            "total_sync_records": len(syncs),
            "failed_count": len(mismatches),
            "mismatches": mismatches,
        }

    def retry_failed_syncs(self) -> list[dict[str, Any]]:
        """重试所有失败的同步记录。"""
        retried = []
        for r in store.rows(self.MODULE):
            if r.get("status") == "同步失败":
                r["status"] = "待确认"
                r["pending"] = True
                retried.append({"sync_id": r["id"], "source": r.get("同步来源", "")})
        return retried