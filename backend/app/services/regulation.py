"""手册维护领域服务：版本管理、废弃旧版与周期复盘联动。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class RegulationService(BaseModuleService):
    MODULE = "regulation"
    ENTITY = "手册"
    OPERATION_TERM = "审核发布"
    LIST_FIELDS = ["手册名称", "版本号", "修订日期", "修订内容", "生效日期", "编制单位", "手册状态", "备注说明"]
    REQUIRED_FIELDS = ["手册名称", "版本号", "修订日期"]
    STATUS_ORDER = ["草稿", "待审核", "已发布", "已废止"]
    ACTION_RULES = {"审核发布": "已发布", "申请修订": "待审核", "废止旧版": "已废止"}
    NEGATIVE_ACTIONS = ["废止旧版"]

    def get_latest_version(self, regulation_name: str) -> dict[str, Any] | None:
        """获取指定手册的最新已发布版本。"""
        versions = [
            r for r in store.rows(self.MODULE)
            if r.get("手册名称") == regulation_name and r.get("status") in ("已发布",)
        ]
        if not versions:
            return None
        # 按版本号排序（假设语义化版本号）
        def parse_version(v: str) -> tuple:
            try:
                parts = v.replace("V", "").replace("v", "").split(".")
                return tuple(int(p) for p in parts[:3])
            except (ValueError, TypeError):
                return (0, 0, 0)
        versions.sort(key=lambda r: parse_version(r.get("版本号", "0.0.0")), reverse=True)
        return versions[0]

    def deprecate_old_versions(self, regulation_name: str) -> int:
        """废止指定手册的旧版本（保留最新一条，其余标记废止）。"""
        versions = [
            r for r in store.rows(self.MODULE)
            if r.get("手册名称") == regulation_name and r.get("status") == "已发布"
        ]
        if len(versions) <= 1:
            return 0
        latest = self.get_latest_version(regulation_name)
        if latest is None:
            return 0
        count = 0
        for v in versions:
            if v["id"] != latest["id"]:
                v["status"] = "已废止"
                v["pending"] = False
                count += 1
        return count

    def generate_from_review_findings(
        self, review_cycle_id: int, regulation_name: str
    ) -> dict[str, Any] | None:
        """根据周期复盘发现，生成手册修订建议。"""
        review = store.find("review_cycle", review_cycle_id)
        if review is None:
            return None
        rows = store.rows(self.MODULE)
        next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        # 获取当前最新版本号并增加
        latest = self.get_latest_version(regulation_name)
        current_ver = latest.get("版本号", "V1.0.0") if latest else "V1.0.0"
        try:
            parts = current_ver.replace("V", "").replace("v", "").split(".")
            parts = [int(p) for p in parts[:3]]
            parts[2] = parts[2] + 1
            new_ver = f"V{parts[0]}.{parts[1]}.{parts[2]}"
        except (ValueError, IndexError):
            new_ver = f"{current_ver}.1"
        entry = {
            "id": next_id,
            "手册名称": regulation_name,
            "版本号": new_ver,
            "修订日期": datetime.now().strftime("%Y-%m-%d"),
            "修订内容": f"根据周期复盘#{review_cycle_id}发现更新:{review.get('改进措施','')}",
            "生效日期": datetime.now().strftime("%Y-%m-%d"),
            "编制单位": "气象中心",
            "手册状态": "草稿",
            "备注说明": f"联动:review_cycle#{review_cycle_id}",
            "status": "草稿",
            "pending": True,
            "abnormal": False,
        }
        rows.append(entry)
        return entry