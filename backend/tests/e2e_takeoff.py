"""起飞签派核验台端到端验收脚本（仅用标准库，走 HTTP 接口验证）。

场景：
1. CA810 签派员开启起飞核验（尚未办结），A17 雷暴由黄调橙，验证：
   - 办理中的核验单被登记冲突，CA810 仍能给出本次办理结果；
   - 升级预警仍送达其他待核航班（CA820、返程 CA810）；
   - 核验单冻结开启/办结两份简报与预警版本，依据可回查。
2. 两个席位同时提交同轮核验，只出现一份最终可用核验单。
3. 航线预警席位按计划时刻办理起飞确认，核对引用版本与可继续操作。
4. 往返方向都有预警的航班各自核验；同号次日班次办理各自独立的核验。
"""
from __future__ import annotations

import concurrent.futures
import json
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8000"
PASS = 0
FAIL = 0


def call(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return {"ok": False, "http_error": exc.code, "detail": exc.read().decode()}


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


def find_briefing(flight_no: str, schedule: str) -> dict:
    query = urllib.parse.urlencode({"航班号": flight_no})
    page = call("GET", f"/api/flight_briefing?{query}")
    for row in page["items"]:
        if row["计划时刻"] == schedule:
            return row
    raise RuntimeError(f"未找到简报 {flight_no} {schedule}")


def find_alert(code: str) -> dict:
    page = call("GET", "/api/route_alert")
    for row in page["items"]:
        if row.get("预警编号") == code:
            return row
    raise RuntimeError(f"未找到预警 {code}")


print("== 场景1：CA810 办理中 A17 黄调橙，冲突下仍给出办理结果 ==")
briefing = find_briefing("CA810", "2026-09-05 08:30")
bid = briefing["id"]
print(f"  CA810 去程简报 id={bid}，简报版本 v{briefing['数据版本']}")

scope = call("GET", f"/api/cross/takeoff-check/briefing/{bid}/scope")["scope"]
check("资格范围内只有同航段同时段的 A17",
      [a["预警编号"] for a in scope["eligible_alerts"]] == ["A17"],
      str([a["预警编号"] for a in scope["eligible_alerts"]]))
excluded = {a["预警编号"]: a["排除原因"] for a in scope["excluded_alerts"]}
check("反向 A18 因航段方向不一致被排除", "A18" in excluded and "反向" in excluded["A18"])
check("A01 因时段不覆盖计划时刻被排除", any("时段" in r for r in excluded.values()))

opened = call("POST", "/api/cross/takeoff-check/open", {"briefing_id": bid, "dispatcher": "签派甲"})
check("开启核验轮次成功", opened["ok"], opened.get("message", ""))
check_id = opened["entry"]["id"]
round_token = opened["entry"]["核验轮次"]
check("开启快照冻结 A17 黄色 v1",
      opened["entry"]["opening_snapshot"]["alerts"][0]["预警等级"] == "黄色"
      and opened["entry"]["opening_snapshot"]["alerts"][0]["数据版本"] == 1)
check("开启快照冻结简报 v1",
      opened["entry"]["opening_snapshot"]["briefing"]["数据版本"] == 1)

# 重复开启沿用同一轮次，不产生新单
again = call("POST", "/api/cross/takeoff-check/open", {"briefing_id": bid})
check("重复开启沿用同一轮次", again["ok"] and again["entry"]["id"] == check_id, again.get("message", ""))

a17 = find_alert("A17")
print(f"  A17 id={a17['id']}，升级前等级={a17['预警等级']} v{a17['数据版本']}")
esc = call("POST", f"/api/cross/route-alert/{a17['id']}/escalate", {"new_level": "橙色"})
check("A17 升级橙色成功", esc["ok"] and esc["data"]["changed"], str(esc))
check("升级后预警版本递增到 v2", esc["data"]["alert_version"] == 2)
notified = {(n["航班号"], n["计划时刻"]) for n in esc["data"]["notified_flights"]}
check("升级通知送达 CA810 本班与其他待核航班 CA820",
      ("CA810", "2026-09-05 08:30") in notified
      and ("CA820", "2026-09-05 10:00") in notified, str(notified))
check("反向返程 CA810 不收 A17 通知（航段方向不一致，返程对应 A18）",
      ("CA810", "2026-09-05 18:20") not in notified, str(notified))
check("升级未送达次日班次（时段不在 A17 窗口内）",
      ("CA810", "2026-09-06 08:30") not in notified, str(notified))
conflict_ids = {c["check_id"] for c in esc["data"]["conflict_checks"]}
check("办理中的 CA810 核验单被登记冲突", check_id in conflict_ids, str(conflict_ids))

# CA810 本次办理结果（冲突下仍办结）
submitted = call("POST", "/api/cross/takeoff-check/submit", {
    "briefing_id": bid, "round_token": round_token,
    "result": "暂缓起飞", "dispatcher": "签派甲", "remark": "橙色雷暴，暂缓等待复查",
})
check("冲突下仍可办结并给出本次结果",
      submitted["ok"] and submitted["entry"]["核验结果"] == "暂缓起飞", submitted.get("message", ""))
check("办结状态为已办结", submitted["entry"]["status"] == "已办结")
check("办结快照冻结 A17 橙色 v2",
      submitted["entry"]["closing_snapshot"]["alerts"][0]["预警等级"] == "橙色"
      and submitted["entry"]["closing_snapshot"]["alerts"][0]["数据版本"] == 2)
check("开启快照保留 A17 黄色 v1 可回查",
      submitted["entry"]["opening_snapshot"]["alerts"][0]["预警等级"] == "黄色"
      and submitted["entry"]["opening_snapshot"]["alerts"][0]["数据版本"] == 1)
check("冲突说明写入核验单", "A17" in submitted["entry"]["冲突说明"], submitted["entry"]["冲突说明"])

print("== 场景2：两个席位同时提交同轮核验，只保留一份最终可用核验单 ==")
# 先用 CA820 做真实并发：两个线程同时提交同一轮次
ca820 = find_briefing("CA820", "2026-09-05 10:00")
ca820_id = ca820["id"]
ca820_open = call("POST", "/api/cross/takeoff-check/open", {"briefing_id": ca820_id})
ca820_token = ca820_open["entry"]["核验轮次"]
ca820_check_id = ca820_open["entry"]["id"]

def submit_ca820(seat: str) -> dict:
    return call("POST", "/api/cross/takeoff-check/submit", {
        "briefing_id": ca820_id, "round_token": ca820_token,
        "result": "准予起飞", "dispatcher": seat,
    })

with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    race_results = list(pool.map(submit_ca820, ("席位一", "席位二")))
ok_count = sum(1 for r in race_results if r["ok"])
check("并发两席提交均得到响应且返回同一份核验单",
      ok_count == 2 and all(r["entry"]["id"] == ca820_check_id for r in race_results),
      str([(r["ok"], r.get("entry", {}).get("id")) for r in race_results]))
ca820_checks = call("GET", f"/api/cross/takeoff-check/briefing/{ca820_id}/checks")
check("并发提交后 CA820 只有一份最终可用核验单",
      ca820_checks["count"] == 1 and ca820_checks["data"][0]["status"] == "已办结",
      str(ca820_checks["count"]))

race = call("POST", "/api/cross/takeoff-check/submit", {
    "briefing_id": bid, "round_token": round_token, "result": "准予起飞", "dispatcher": "签派乙",
})
check("重复提交不产生新单，返回原已办结单",
      race["ok"] and race["entry"]["id"] == check_id
      and race["entry"]["核验结果"] == "暂缓起飞", race.get("message", ""))
checks_page = call("GET", f"/api/cross/takeoff-check/briefing/{bid}/checks")
check("该简报最终只有一份核验单", checks_page["count"] == 1, str(checks_page["count"]))

# 已办结后再开启轮次被拒绝
reopen = call("POST", "/api/cross/takeoff-check/open", {"briefing_id": bid})
check("已办结简报不得重复开启核验", not reopen["ok"], reopen.get("message", ""))

print("== 场景3：航线预警席位按计划时刻办理起飞确认 ==")
# 未核验航班不能确认
no_check = call("POST", f"/api/cross/route-alert/{a17['id']}/takeoff-confirm",
                {"flight_no": "MU5678", "schedule": "2026-09-02 08:00"})
check("未办理核验的航班不能确认", not no_check["ok"] and "核验" in no_check["message"], no_check.get("message", ""))

# 核验中（未办结）不能确认，提示回原简报继续核验
return_briefing = find_briefing("CA810", "2026-09-05 18:20")
rbid = return_briefing["id"]
opened_ret = call("POST", "/api/cross/takeoff-check/open", {"briefing_id": rbid})
ret_token = opened_ret["entry"]["核验轮次"]
pending_confirm = call("POST", f"/api/cross/route-alert/{a17['id']}/takeoff-confirm",
                       {"flight_no": "CA810", "schedule": return_briefing["计划时刻"]})
check("核验中的班次暂不能确认，提示回原简报继续核验",
      not pending_confirm["ok"] and "核验中" in pending_confirm["message"], pending_confirm.get("message", ""))

# CA810 去程已办结，从 A17 办理起飞确认
confirm = call("POST", f"/api/cross/route-alert/{a17['id']}/takeoff-confirm",
               {"flight_no": "CA810", "schedule": briefing["计划时刻"], "confirmer": "预警席位丙"})
check("已办结核验单可办理起飞确认", confirm["ok"], confirm.get("message", ""))
check("确认后核验单状态为已确认", confirm["entry"]["status"] == "已确认")
check("确认记录引用 A17 当前 v2 版本",
      confirm["entry"]["confirmation"]["预警编号"] == "A17"
      and confirm["entry"]["confirmation"]["预警版本"] == 2,
      str(confirm["entry"].get("confirmation")))
check("确认后冻结的办结依据仍为橙色 v2",
      confirm["entry"]["closing_snapshot"]["alerts"][0]["数据版本"] == 2)

# 重复确认幂等
confirm_again = call("POST", f"/api/cross/route-alert/{a17['id']}/takeoff-confirm",
                     {"flight_no": "CA810", "schedule": briefing["计划时刻"]})
check("重复起飞确认保持同一核验单",
      confirm_again["ok"] and confirm_again["entry"]["id"] == check_id, confirm_again.get("message", ""))

print("== 场景4：往返方向预警各自核验 + 同号次日班次独立核验 ==")
# 返程 CA810（ZSPD-ZBAA）资格范围只含 A18，不含 A17
scope_ret = call("GET", f"/api/cross/takeoff-check/briefing/{rbid}/scope")["scope"]
check("返程资格范围只含反向航线 A18",
      [a["预警编号"] for a in scope_ret["eligible_alerts"]] == ["A18"],
      str([a["预警编号"] for a in scope_ret["eligible_alerts"]]))
ret_submit = call("POST", "/api/cross/takeoff-check/submit", {
    "briefing_id": rbid, "round_token": ret_token, "result": "准予起飞", "dispatcher": "签派甲",
})
check("返程班次独立办结", ret_submit["ok"] and ret_submit["entry"]["核验结果"] == "准予起飞")
a18 = find_alert("A18")
ret_confirm = call("POST", f"/api/cross/route-alert/{a18['id']}/takeoff-confirm",
                   {"flight_no": "CA810", "schedule": return_briefing["计划时刻"]})
check("返程从 A18 办理确认成功", ret_confirm["ok"] and ret_confirm["entry"]["status"] == "已确认",
      ret_confirm.get("message", ""))

# 同号次日班次（A17 时段外，无资格内预警）独立办理
next_day = find_briefing("CA810", "2026-09-06 08:30")
nbid = next_day["id"]
scope_next = call("GET", f"/api/cross/takeoff-check/briefing/{nbid}/scope")["scope"]
check("次日班次资格范围内无生效预警", scope_next["eligible_alerts"] == [])
open_next = call("POST", "/api/cross/takeoff-check/open", {"briefing_id": nbid})
check("次日班次开启独立核验轮次", open_next["ok"], open_next.get("message", ""))
check("次日核验单与前日核验单编号不同", open_next["entry"]["id"] != check_id)
next_submit = call("POST", "/api/cross/takeoff-check/submit", {
    "briefing_id": nbid, "round_token": open_next["entry"]["核验轮次"],
    "result": "准予起飞", "dispatcher": "签派甲",
})
check("次日班次独立办结", next_submit["ok"] and next_submit["entry"]["核验结果"] == "准予起飞")

all_checks = call("GET", "/api/takeoff_check?size=100")
ca810_checks = [r for r in all_checks["items"] if r["航班号"] == "CA810"]
check("CA810 共三份核验单（去程/返程/次日）各自独立", len(ca810_checks) == 3, str(len(ca810_checks)))
check("三份核验单状态分别为 已确认/已确认/已办结",
      sorted(r["status"] for r in ca810_checks) == ["已办结", "已确认", "已确认"],
      str([r["status"] for r in ca810_checks]))

# 回查接口仍可拿到全部冻结版本
review = call("GET", f"/api/cross/takeoff-check/briefing/{bid}/checks")
frozen = review["data"][0]
check("回查可见开启 v1 与办结 v2 两份预警快照",
      frozen["opening_snapshot"]["alerts"][0]["数据版本"] == 1
      and frozen["closing_snapshot"]["alerts"][0]["数据版本"] == 2)

print(f"\n汇总：通过 {PASS} 项，失败 {FAIL} 项")
raise SystemExit(1 if FAIL else 0)
