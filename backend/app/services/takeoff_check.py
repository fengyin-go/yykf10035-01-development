"""起飞核验台领域服务。

签派员在航班简报页进入起飞核验台，核对本航班登记起降机场对应的影响航段与计划时刻后
办理起飞核验，产出一份起飞核验单；航线预警席位再依据已办结的核验单办理起飞确认。

关键约束：
- 核验资格只覆盖简报登记起降机场对应（方向敏感）的航段，以及该航班计划时刻所在的
  预警生效时段；反向航段、时段不覆盖的预警不纳入依据。
- 核验单同时冻结开启轮次与办结两个时点的简报、预警版本快照，已办结依据可回查。
- 同一份简报同一轮核验即使两个席位同时提交，也只能产生一份最终可用的核验单。
"""
from __future__ import annotations

import threading
import uuid
from copy import deepcopy
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService, VERSION_FIELD, bump_version, entry_version
from app.store import store

STATUS_OPEN = "核验中"
STATUS_DONE = "已办结"
STATUS_CONFIRMED = "已确认"
VALID_RESULTS = ("准予起飞", "暂缓起飞", "退回补充")


class TakeoffCheckService(BaseModuleService):
    MODULE = "takeoff_check"
    ENTITY = "起飞核验单"
    OPERATION_TERM = "起飞核验"
    LIST_FIELDS = [
        "核验单编号", "航班号", "起降机场", "计划时刻", "核验航段", "核验时段",
        "核验轮次", "核验结果", "核验人员", "简报版本", "冲突说明", "核验状态", "备注说明",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = [STATUS_OPEN, STATUS_DONE, STATUS_CONFIRMED]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    _lock = threading.RLock()

    # ---- 通用资源接口适配：核验单只经领域动作产生，不开放通用登记/动作 ----

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        return None, ["起飞核验单须在起飞核验台按航班简报办理，不支持直接登记"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return None, "起飞核验单须通过核验台办理（开启轮次/提交核验/起飞确认）"

    # ---- 资格范围：登记起降机场对应航段 + 计划时刻 ----

    @staticmethod
    def _in_effective_window(schedule: str, alert: dict[str, Any]) -> bool:
        start = str(alert.get("生效时间", ""))
        end = str(alert.get("预计解除", ""))
        if not start or not end:
            return False
        return start <= str(schedule) <= end

    def scoped_alerts(self, briefing: dict[str, Any]) -> list[dict[str, Any]]:
        """返回该简报核验资格范围内的已发布预警：航线方向一致且时段覆盖计划时刻。"""
        route = str(briefing.get("起降机场", ""))
        schedule = str(briefing.get("计划时刻", ""))
        scoped: list[dict[str, Any]] = []
        for alert in store.rows("route_alert"):
            if alert.get("status") != "已发布":
                continue
            if str(alert.get("航线编号", "")) != route:
                continue
            if not self._in_effective_window(schedule, alert):
                continue
            scoped.append(alert)
        return scoped

    def scope_review(self, briefing: dict[str, Any]) -> dict[str, Any]:
        """汇总资格范围内/外的预警，供签派员核对航段与时段。"""
        route = str(briefing.get("起降机场", ""))
        schedule = str(briefing.get("计划时刻", ""))
        eligible: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []
        for alert in store.rows("route_alert"):
            if alert.get("status") != "已发布":
                continue
            reason = ""
            if str(alert.get("航线编号", "")) != route:
                reason = "预警航段与登记起降机场不一致（含反向航段）"
            elif not self._in_effective_window(schedule, alert):
                reason = "预警生效时段不覆盖本航班计划时刻"
            item = {
                "预警编号": alert.get("预警编号", ""),
                "航线编号": alert.get("航线编号", ""),
                "影响航段": alert.get("影响航段", ""),
                "预警类型": alert.get("预警类型", ""),
                "预警等级": alert.get("预警等级", ""),
                "生效时间": alert.get("生效时间", ""),
                "预计解除": alert.get("预计解除", ""),
                "数据版本": entry_version(alert),
            }
            if reason:
                item["排除原因"] = reason
                excluded.append(item)
            else:
                eligible.append(item)
        return {
            "briefing_id": briefing.get("id"),
            "航班号": briefing.get("航班号"),
            "起降机场": route,
            "计划时刻": schedule,
            "eligible_alerts": eligible,
            "excluded_alerts": excluded,
        }

    # ---- 快照 ----

    @staticmethod
    def _snapshot_briefing(briefing: dict[str, Any]) -> dict[str, Any]:
        snap = deepcopy(briefing)
        snap["快照时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return snap

    def _snapshot_alerts(self, briefing: dict[str, Any]) -> list[dict[str, Any]]:
        snaps: list[dict[str, Any]] = []
        for alert in self.scoped_alerts(briefing):
            snap = deepcopy(alert)
            snap["快照时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            snaps.append(snap)
        return snaps

    # ---- 轮次管理 ----

    def _next_serial(self) -> int:
        return max((int(r.get("id", 0)) for r in store.rows(self.MODULE)), default=0) + 1

    def _find_open(self, briefing_id: int) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if int(row.get("简报ID", 0)) == briefing_id and row.get("status") == STATUS_OPEN:
                return row
        return None

    def _find_finalized(self, briefing_id: int) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if int(row.get("简报ID", 0)) == briefing_id and row.get("status") in (STATUS_DONE, STATUS_CONFIRMED):
                return row
        return None

    def open_round(self, briefing_id: int, dispatcher: str = "") -> tuple[dict[str, Any] | None, str]:
        """为指定简报开启一轮起飞核验；已有办理中的轮次则沿用，已办结则拒绝重复办理。"""
        with self._lock:
            briefing = store.find("flight_briefing", briefing_id)
            if briefing is None:
                return None, f"简报 {briefing_id} 不存在，无法开启起飞核验"
            finalized = self._find_finalized(briefing_id)
            if finalized is not None:
                return None, (
                    f"该航班已存在最终可用的起飞核验单{finalized.get('核验单编号')}，"
                    "同一简报不得重复办理"
                )
            existing = self._find_open(briefing_id)
            if existing is not None:
                existing["scope_review"] = self.scope_review(briefing)
                return existing, "已存在办理中的核验轮次，沿用原轮次继续核验"

            scope = self.scope_review(briefing)
            serial = self._next_serial()
            round_token = f"R{briefing_id}-{uuid.uuid4().hex[:8]}"
            entry = {
                "id": serial,
                "核验单编号": f"TK-{datetime.now().strftime('%Y%m%d')}-{serial:04d}",
                "简报ID": briefing_id,
                "航班号": briefing.get("航班号", ""),
                "起降机场": briefing.get("起降机场", ""),
                "计划时刻": briefing.get("计划时刻", ""),
                "核验航段": briefing.get("起降机场", ""),
                "核验时段": f"{briefing.get('计划时刻', '')}（按预警生效窗口核对）",
                "核验轮次": round_token,
                "核验结果": "待核验",
                "核验人员": dispatcher or "值班签派员",
                "简报版本": entry_version(briefing),
                "冲突说明": "",
                "核验状态": STATUS_OPEN,
                "备注说明": "签派员核对影响航段与计划时刻后办理",
                "status": STATUS_OPEN,
                "pending": True,
                "abnormal": False,
                VERSION_FIELD: 1,
                "scope_review": scope,
                "opening_snapshot": {
                    "briefing": self._snapshot_briefing(briefing),
                    "alerts": self._snapshot_alerts(briefing),
                },
                "closing_snapshot": None,
                "conflicts": [],
                "confirmation": None,
            }
            store.rows(self.MODULE).append(entry)
            return entry, "核验轮次已开启，请核对航班、航段与时段后提交核验结果"

    def submit_round(
        self,
        briefing_id: int,
        round_token: str,
        result: str,
        dispatcher: str = "",
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """提交本轮起飞核验结果；并发/重复提交时同一轮只保留一份最终核验单。"""
        with self._lock:
            briefing = store.find("flight_briefing", briefing_id)
            if briefing is None:
                return None, f"简报 {briefing_id} 不存在，无法提交起飞核验"
            if result not in VALID_RESULTS:
                return None, f"核验结果须为：{'、'.join(VALID_RESULTS)}"
            finalized = self._find_finalized(briefing_id)
            if finalized is not None:
                return finalized, (
                    f"本轮核验已由席位办结（{finalized.get('核验单编号')}），"
                    "最终可用核验单唯一，重复提交不再生成新单"
                )
            entry = self._find_open(briefing_id)
            if entry is None:
                return None, "未找到办理中的核验轮次，请先回到航班简报开启起飞核验"
            if entry.get("核验轮次") != round_token:
                return None, "核验轮次已失效，请刷新后按当前轮次重新办理"

            # 再次核对资格范围，并捕获开启后新升级的预警冲突。
            scope = self.scope_review(briefing)
            entry["scope_review"] = scope
            conflict_notes = list(entry.get("conflicts", []))
            opening_codes = {
                a.get("预警编号"): a.get("数据版本")
                for a in entry.get("opening_snapshot", {}).get("alerts", [])
            }
            for alert in self.scoped_alerts(briefing):
                code = alert.get("预警编号", "")
                current_version = entry_version(alert)
                if code in opening_codes and opening_codes[code] != current_version:
                    note = (
                        f"预警{code}在办理期间由第{opening_codes[code]}版升级为第{current_version}版"
                        f"（{alert.get('预警等级', '')}），已纳入办结依据"
                    )
                    if note not in conflict_notes:
                        conflict_notes.append(note)

            entry["核验结果"] = result
            if dispatcher:
                entry["核验人员"] = dispatcher
            if remark:
                entry["备注说明"] = remark
            entry["冲突说明"] = "；".join(conflict_notes)
            entry["conflicts"] = conflict_notes
            entry["核验状态"] = STATUS_DONE
            entry["status"] = STATUS_DONE
            entry["pending"] = False
            entry["abnormal"] = result != "准予起飞" or bool(conflict_notes)
            entry["简报版本"] = entry_version(briefing)
            entry["closing_snapshot"] = {
                "briefing": self._snapshot_briefing(briefing),
                "alerts": self._snapshot_alerts(briefing),
            }
            bump_version(entry)
            return entry, f"起飞核验已办结：{result}，核验单已冻结简报与预警版本"

    def list_for_briefing(self, briefing_id: int) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if int(row.get("简报ID", 0)) == briefing_id
        ]

    def mark_alert_conflicts(
        self, alert: dict[str, Any], old_level: str, new_level: str
    ) -> list[dict[str, Any]]:
        """预警升级时，对仍在办理中且资格覆盖该预警的核验单登记冲突。"""
        conflicts: list[dict[str, Any]] = []
        route = str(alert.get("航线编号", ""))
        for row in store.rows(self.MODULE):
            if row.get("status") != STATUS_OPEN:
                continue
            if str(row.get("起降机场", "")) != route:
                continue
            if not self._in_effective_window(str(row.get("计划时刻", "")), alert):
                continue
            note = (
                f"预警{alert.get('预警编号', '')}在核验办理中由{old_level}升级为{new_level}"
                f"（第{entry_version(alert)}版），须重新核对后再办结"
            )
            pending = list(row.get("conflicts", []))
            if note not in pending:
                pending.append(note)
            row["conflicts"] = pending
            row["冲突说明"] = "；".join(pending)
            row["abnormal"] = True
            conflicts.append({
                "check_id": row.get("id"),
                "核验单编号": row.get("核验单编号"),
                "航班号": row.get("航班号"),
                "冲突说明": note,
            })
        return conflicts

    # ---- 航线预警席位：按计划时刻办理起飞确认 ----

    def confirm_from_alert(
        self,
        alert_id: int,
        flight_no: str,
        schedule: str = "",
        confirmer: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """航线预警席位依据已办结的起飞核验单确认班次；未办结时返回可继续的操作。"""
        with self._lock:
            alert = store.find("route_alert", alert_id)
            if alert is None:
                return None, f"预警单 {alert_id} 不存在"
            candidates = [
                row for row in store.rows(self.MODULE)
                if str(row.get("航班号", "")) == str(flight_no)
                and (not schedule or str(row.get("计划时刻", "")) == str(schedule))
            ]
            if not candidates:
                return None, (
                    f"航班{flight_no}尚未开启起飞核验，请先在航班简报/起飞核验台办理核验，"
                    "再回本预警办理起飞确认"
                )
            # 同号多班（如次日班次）时，优先取计划时刻落在本预警时段内的核验单。
            in_window = [
                row for row in candidates
                if self._in_effective_window(str(row.get("计划时刻", "")), alert)
            ]
            pool = in_window or candidates
            confirmed = next((r for r in pool if r.get("status") == STATUS_CONFIRMED), None)
            if confirmed is not None:
                return confirmed, "该班次已完成起飞确认，最终核验单保持唯一"
            done = next((r for r in pool if r.get("status") == STATUS_DONE), None)
            if done is None:
                open_one = next((r for r in pool if r.get("status") == STATUS_OPEN), None)
                if open_one is not None:
                    return None, (
                        f"起飞核验单{open_one.get('核验单编号')}仍在核验中，"
                        "暂不能确认；可回原简报继续核验后再办理"
                    )
                return None, "该班次没有已办结的起飞核验单，暂不能确认起飞"

            done["核验状态"] = STATUS_CONFIRMED
            done["status"] = STATUS_CONFIRMED
            done["confirmation"] = {
                "预警编号": alert.get("预警编号", ""),
                "route_alert_id": alert_id,
                "预警版本": entry_version(alert),
                "确认时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "确认人员": confirmer or "航线预警席位",
                "alert_snapshot": deepcopy(alert),
            }
            done["备注说明"] = f"{done.get('备注说明', '')};航线预警已按计划时刻办理起飞确认".strip(";")
            bump_version(done)
            return done, f"航班{flight_no}起飞确认完成，确认引用{done.get('核验单编号')}冻结版本"
