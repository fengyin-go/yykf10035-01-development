"""系统集成领域服务：集成验证、健康检查与数据同步联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class IntegrationService(BaseModuleService):
    MODULE = "integration"
    ENTITY = "集成记录"
    OPERATION_TERM = "确认上线"
    LIST_FIELDS = ["集成对象", "对接协议", "数据格式", "同步策略", "对接日期", "负责人", "集成状态", "备注说明"]
    REQUIRED_FIELDS = ["集成对象", "对接协议", "数据格式"]
    STATUS_ORDER = ["草稿", "调试中", "已上线", "已下线"]
    ACTION_RULES = {"确认上线": "已上线", "回滚下线": "调试中", "标记停用": "已下线"}
    NEGATIVE_ACTIONS = ["回滚下线", "标记停用"]

    def check_integration_health(self, integration_id: int) -> dict[str, Any]:
        """检查集成连接的健康状态。"""
        integration = self.get_entry(integration_id)
        if integration is None:
            return {"integration_id": integration_id, "healthy": False, "reason": "集成记录不存在"}
        if integration.get("status") == "已下线":
            return {"integration_id": integration_id, "healthy": False, "reason": "已下线"}
        # 使用协议和数据格式判断健康度
        protocol = integration.get("对接协议", "")
        sync_strategy = integration.get("同步策略", "")
        issues = []
        if not protocol:
            issues.append("未配置对接协议")
        if not sync_strategy:
            issues.append("未配置同步策略")
        healthy = len(issues) == 0 and integration.get("status") == "已上线"
        return {
            "integration_id": integration_id,
            "healthy": healthy,
            "status": integration.get("status", ""),
            "issues": issues,
        }

    def get_debugging_integrations(self) -> list[dict[str, Any]]:
        """获取所有处于调试中的集成记录。"""
        return [
            r for r in store.rows(self.MODULE)
            if r.get("status") == "调试中"
        ]

    def trigger_sync_for_integration(self, integration_id: int) -> dict[str, Any]:
        """对指定集成执行一次数据同步。"""
        integration = self.get_entry(integration_id)
        if integration is None:
            return {"success": False, "reason": "集成记录不存在"}
        if integration.get("status") != "已上线":
            return {"success": False, "reason": "集成未上线"}
        # 记录一条同步日志
        sync_rows = store.rows("data_sync")
        next_id = max((int(r.get("id", 0)) for r in sync_rows), default=0) + 1
        sync_entry = {
            "id": next_id,
            "同步来源": integration.get("集成对象", ""),
            "同步对象": f"集成#{integration_id}",
            "同步频率": integration.get("同步策略", "实时"),
            "最近同步": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "同步结果": "成功",
            "数据量级": "1",
            "同步状态": "已完成",
            "备注说明": f"集成联动;integration#{integration_id}",
            "status": "已完成",
            "pending": False,
            "abnormal": False,
        }
        sync_rows.append(sync_entry)
        return {"success": True, "integration_id": integration_id, "sync_entry_id": next_id}