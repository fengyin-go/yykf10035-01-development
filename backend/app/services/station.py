"""观测站点领域服务：站点管理与跨模块数据供给。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class StationService(BaseModuleService):
    MODULE = "station"
    ENTITY = "站点"
    OPERATION_TERM = "确认投用"
    LIST_FIELDS = ["站点名称", "站点代码", "经纬度", "海拔高度", "所属区域", "建站日期", "运行状态", "备注说明"]
    REQUIRED_FIELDS = ["站点名称", "站点代码", "经纬度"]
    STATUS_ORDER = ["草稿", "待确认", "已投用", "已停用"]
    ACTION_RULES = {"确认投用": "已投用", "暂停观测": "已停用", "恢复运行": "已投用"}
    NEGATIVE_ACTIONS = []

    def get_active_stations(self) -> list[dict[str, Any]]:
        """返回所有已投用的观测站点，供下游模块（观测、仪器、设备）引用。"""
        return [
            row for row in store.rows(self.MODULE)
            if row.get("status") == "已投用"
        ]

    def get_station_by_code(self, code: str) -> dict[str, Any] | None:
        """按站点代码查找站点。"""
        for row in store.rows(self.MODULE):
            if row.get("站点代码") == code:
                return row
        return None

    def list_station_codes(self) -> list[str]:
        """列出所有站点代码，供观测记录和仪器管理下拉选择。"""
        return [row.get("站点代码", "") for row in store.rows(self.MODULE)]

    def get_station_altitude(self, code: str) -> float | None:
        """获取指定站点的海拔高度（米），供校准服务做气压修正。"""
        station = self.get_station_by_code(code)
        if station:
            try:
                return float(station.get("海拔高度", 0))
            except (ValueError, TypeError):
                return None
        return None

    def station_coverage_by_region(self) -> dict[str, int]:
        """按区域统计站点覆盖数，供趋势分析判断区域覆盖是否完整。"""
        regions: dict[str, int] = {}
        for row in store.rows(self.MODULE):
            region = row.get("所属区域", "未分类")
            regions[region] = regions.get(region, 0) + 1
        return regions