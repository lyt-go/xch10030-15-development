"""装车交接清单领域服务：整车交还时的分箱签收、缺件跟踪、换车重签与外借齐套。

业务规则：
- 一张装车交接清单覆盖一个车次，箱级（分件）记录各自的签收状态与保管责任；
- 分箱签收有两个入口：「初次运单签收」（持原票按初次运单收）与「换车重签」
  （库房换车班次按重签交接办理），两个入口都写到同一条箱记录上；
- 同一箱在任一入口被重复扫描只认一次有效收件（幂等），重试返回首次收件凭证；
- 缺件箱继续挂在清单上，藏品所需箱全部收齐才可结清外借归还；
- 调换车次保留第一次装车清单的承运人、箱号与唯一分件归还号，全程可追溯。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

VALID_CHANNELS = ("初次运单签收", "换车重签")
BOX_WAITING = "待签收"
BOX_RECEIVED = "已签收"
BOX_MISSING = "缺件"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class LoadingHandoverService(BaseModuleService):
    MODULE = "loading_handover"
    ENTITY = "装车交接清单"
    LIST_FIELDS = ["清单编号", "车次号", "运单号", "承运人", "装车日期", "交接批次", "纸质签返状态"]
    REQUIRED_FIELDS = ["清单编号", "车次号", "运单号", "承运人"]
    STATUS_ORDER = ["交接中", "已结清"]
    ACTION_RULES: dict[str, str] = {}

    # ── 列表 / 详情 ───────────────────────────────────────────────

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """交接清单必须带箱级结构，不允许走通用登记产生无箱记录。"""
        raise NotImplementedError("装车交接清单由专用流程建档，不支持通用登记")

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return None, "装车交接清单请使用分箱签收/换车重签专用接口"

    def list_summaries(self) -> list[dict[str, Any]]:
        """清单列表：附带箱级统计，供工作台卡片与列表使用。"""
        result = []
        for row in store.rows(self.MODULE):
            result.append(self._summary(row))
        return result

    def _summary(self, row: dict[str, Any]) -> dict[str, Any]:
        boxes = row.get("boxes", [])
        return {
            "id": row["id"],
            "清单编号": row.get("清单编号"),
            "车次号": row.get("车次号"),
            "运单号": row.get("运单号"),
            "承运人": row.get("承运人"),
            "装车日期": row.get("装车日期"),
            "交接批次": row.get("交接批次"),
            "纸质签返状态": row.get("纸质签返状态"),
            "status": row.get("status"),
            "pending": row.get("pending"),
            "abnormal": row.get("abnormal"),
            "箱总数": len(boxes),
            "已签收": sum(1 for b in boxes if b.get("状态") == BOX_RECEIVED),
            "缺件": sum(1 for b in boxes if b.get("状态") == BOX_MISSING),
            "待签收": sum(1 for b in boxes if b.get("状态") == BOX_WAITING),
        }

    def detail(self, entry_id: int) -> dict[str, Any] | None:
        row = store.find(self.MODULE, entry_id)
        if row is None:
            return None
        detail = dict(row)
        detail["藏品齐套"] = self.artifact_completeness(row)
        detail["summary"] = self._summary(row)
        return detail

    def artifact_completeness(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        """按藏品汇总：所需箱、已收箱、缺箱，以及是否可办外借归还。"""
        grouped: dict[str, dict[str, Any]] = {}
        for box in row.get("boxes", []):
            group = grouped.setdefault(box["藏品编号"], {
                "藏品编号": box["藏品编号"], "藏品名称": box.get("藏品名称"),
                "箱号": [], "已收箱": [], "缺箱": [], "分件归还号": [],
            })
            group["箱号"].append(box["箱号"])
            group["分件归还号"].append(box["分件归还号"])
            if box.get("状态") == BOX_RECEIVED:
                group["已收箱"].append(box["箱号"])
            else:
                group["缺箱"].append(box["箱号"])
        result = []
        for group in grouped.values():
            group["齐套"] = not group["缺箱"]
            group["可办外借归还"] = group["齐套"]
            result.append(group)
        return result

    # ── 分箱签收（两个交接入口共用）──────────────────────────────

    def sign_boxes(
        self,
        entry_id: int,
        *,
        box_codes: list[str],
        missing_codes: list[str],
        entry_channel: str,
        handover_basis: str,
        team: str,
        location: str,
        operator: str,
        simulate_timeout: bool = False,
    ) -> tuple[dict[str, Any] | None, str, bool]:
        """返回 (清单详情, 消息, 是否模拟超时)。

        模拟超时：签收先落库再由路由层返回 504，客户端持原参数重试时走幂等分支。
        """
        if entry_channel not in VALID_CHANNELS:
            return None, f"交接入口必须是：{'、'.join(VALID_CHANNELS)}", False
        codes = [c.strip() for c in box_codes if c.strip()]
        missing = [c.strip() for c in missing_codes if c.strip()]
        if not codes and not missing:
            return None, "至少扫描一个箱号或登记一个缺件箱", False
        with store.edit_many(self.MODULE, "loan_out"):
            row = store.find(self.MODULE, entry_id)
            if row is None:
                return None, f"{self.ENTITY} {entry_id} 不存在", False
            box_index = {b["箱号"]: b for b in row["boxes"]}
            unknown = [c for c in [*codes, *missing] if c not in box_index]
            if unknown:
                return None, f"箱号不属于本清单：{'、'.join(unknown)}", False

            received_now, duplicated, missing_now = [], [], []
            for code in codes:
                box = box_index[code]
                if box.get("状态") == BOX_RECEIVED:
                    # 同一箱在两个交接入口被扫描：只认第一次有效收件
                    duplicated.append({
                        "箱号": code, "分件归还号": box["分件归还号"],
                        "首次签收入口": box.get("签收入口"),
                        "首次签收班次": box.get("签收班次"),
                        "首次签收时间": box.get("签收时间"),
                        "首次收件位置": box.get("收件位置"),
                    })
                    continue
                box["状态"] = BOX_RECEIVED
                box["签收入口"] = entry_channel
                box["交接依据"] = handover_basis
                box["签收班次"] = team
                box["收件位置"] = location
                box["签收人"] = operator
                box["签收时间"] = _now()
                box["保管链"].append({
                    "节点": f"分箱签收（{entry_channel}）", "责任方": f"{team}·{operator}",
                    "依据": handover_basis, "位置": location, "时间": box["签收时间"],
                })
                received_now.append(code)

            for code in missing:
                box = box_index[code]
                if box.get("状态") == BOX_RECEIVED:
                    duplicated.append({
                        "箱号": code, "分件归还号": box["分件归还号"],
                        "首次签收入口": box.get("签收入口"),
                        "首次签收班次": box.get("签收班次"),
                        "首次签收时间": box.get("签收时间"),
                        "首次收件位置": box.get("收件位置"),
                    })
                    continue
                box["状态"] = BOX_MISSING
                box["保管链"].append({
                    "节点": "缺件登记", "责任方": f"{team}·{operator}",
                    "依据": handover_basis, "时间": _now(),
                })
                missing_now.append(code)

            if missing_now:
                row.setdefault("缺件登记", []).append(
                    {"时间": _now(), "缺件箱": missing_now, "登记班次": team,
                     "登记人": operator, "交接依据": handover_basis})
                row["abnormal"] = True
            row["logs"].append({
                "时间": _now(), "动作": f"分箱签收·{entry_channel}", "操作人": operator,
                "细节": f"签收 {received_now or '无新箱'}；缺件 {missing_now or '无'}；"
                        f"重复扫描 {[d['箱号'] for d in duplicated] or '无'}（{team} @ {location}）",
            })
            self._refresh_status(row)
            settled = self._settle_artifacts(row, team=team, operator=operator)
            detail = self.detail(entry_id)
            assert detail is not None

        parts = []
        if received_now:
            parts.append(f"有效收件 {len(received_now)} 箱：{'、'.join(received_now)}")
        if missing_now:
            parts.append(f"缺件 {len(missing_now)} 箱：{'、'.join(missing_now)}（继续挂在清单上待补）")
        if duplicated:
            parts.append(
                f"重复扫描 {len(duplicated)} 箱只认首次有效收件："
                + "、".join(f"{d['箱号']}({d['首次签收入口']}@{d['首次签收时间']})" for d in duplicated))
        if settled:
            parts.append(f"齐套结清外借：{'、'.join(settled)}")
        message = "；".join(parts)
        return detail, message, simulate_timeout

    # ── 调换运输车次 ─────────────────────────────────────────────

    def transfer_trip(
        self,
        entry_id: int,
        *,
        box_codes: list[str],
        new_trip_no: str,
        new_waybill_no: str,
        new_carrier: str,
        team: str,
        location: str,
        operator: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        codes = [c.strip() for c in box_codes if c.strip()]
        if not codes:
            return None, "请选择需要换车的箱号"
        with store.edit_many(self.MODULE):
            row = store.find(self.MODULE, entry_id)
            if row is None:
                return None, f"{self.ENTITY} {entry_id} 不存在"
            box_index = {b["箱号"]: b for b in row["boxes"]}
            unknown = [c for c in codes if c not in box_index]
            if unknown:
                return None, f"箱号不属于本清单：{'、'.join(unknown)}"
            transferred = []
            for code in codes:
                box = box_index[code]
                if box.get("状态") == BOX_RECEIVED:
                    return None, f"箱 {code} 已完成有效收件，不能再换车"
                record = {
                    "时间": _now(), "原车车次": box["现车次"],
                    "新车次": new_trip_no, "新运单号": new_waybill_no,
                    "新承运人": new_carrier, "经办班次": team, "经办人": operator,
                    "备注": remark or "",
                }
                box["换车记录"].append(record)
                box["保管链"].append({
                    "节点": "调换运输车次", "责任方": f"{team}·{operator}",
                    "依据": f"重签交接 {new_waybill_no}", "位置": location,
                    "细节": f"{box['现车次']} → {new_trip_no}（原车 {box['原车车次']} / "
                            f"原承运人 {box['原车承运人']} / 分件归还号 {box['分件归还号']} 不变）",
                    "时间": record["时间"],
                })
                box["现车次"] = new_trip_no
                transferred.append(code)
            row["logs"].append({
                "时间": _now(), "动作": "调换运输车次", "操作人": operator,
                "细节": f"箱 {'、'.join(transferred)} 改挂 {new_trip_no}（{new_carrier}），"
                        f"原车 {row['车次号']} 的承运人/箱号/分件归还号保留可追溯",
            })
            self._refresh_status(row)
            detail = self.detail(entry_id)
            assert detail is not None
        return detail, f"换车登记完成：{'、'.join(transferred)} → {new_trip_no}，首车清单信息保留可查"

    # ── 追溯查询：原车承运人、分件归还号与后续操作 ───────────────

    def trace_box(self, entry_id: int, box_code: str) -> dict[str, Any] | None:
        row = store.find(self.MODULE, entry_id)
        if row is None:
            return None
        box = next((b for b in row["boxes"] if b["箱号"] == box_code.strip()), None)
        if box is None:
            return None
        followups: list[str] = []
        if box.get("状态") != BOX_RECEIVED:
            followups.append(
                "该箱尚未有效收件：可由第一班持初次运单继续申请交接，"
                "或由负责换车的库房班次按重签交接办理收件")
        if box.get("状态") == BOX_MISSING:
            followups.append("已标缺件，继续留在装车交接清单上等待后续补件")
        if box.get("换车记录"):
            followups.append(f"已换至现车次 {box['现车次']}，按重签交接单在新车次收件")
        # 同箱齐套判断
        siblings = [b["箱号"] for b in row["boxes"]
                    if b["藏品编号"] == box["藏品编号"] and b["箱号"] != box["箱号"]]
        siblings_pending = [b["箱号"] for b in row["boxes"]
                            if b["藏品编号"] == box["藏品编号"] and b.get("状态") != BOX_RECEIVED]
        if siblings_pending:
            followups.append(
                f"藏品 {box['藏品编号']} 仍缺箱 {'、'.join(siblings_pending)}，"
                "齐套前外借归还不予结清")
        return {
            "箱号": box["箱号"],
            "分件归还号": box["分件归还号"],
            "藏品编号": box["藏品编号"],
            "藏品名称": box.get("藏品名称"),
            "原车车次": box["原车车次"],
            "原车承运人": box["原车承运人"],
            "现车次": box["现车次"],
            "当前状态": box.get("状态"),
            "签收入口": box.get("签收入口"),
            "交接依据": box.get("交接依据"),
            "签收班次": box.get("签收班次"),
            "收件位置": box.get("收件位置"),
            "签收时间": box.get("签收时间"),
            "同藏品箱号": siblings,
            "未齐套箱号": siblings_pending,
            "换车记录": box.get("换车记录", []),
            "保管链": box.get("保管链", []),
            "后续操作": followups,
        }

    # ── 外借齐套消费 ─────────────────────────────────────────────

    def _refresh_status(self, row: dict[str, Any]) -> None:
        boxes = row.get("boxes", [])
        all_done = all(b.get("状态") == BOX_RECEIVED for b in boxes)
        row["status"] = "已结清" if all_done else "交接中"
        row["pending"] = not all_done
        row["abnormal"] = any(b.get("状态") == BOX_MISSING for b in boxes)

    def _settle_artifacts(self, row: dict[str, Any], *, team: str, operator: str) -> list[str]:
        """一件藏品所需箱全部收齐时，消费装车交接清单确认外借归还。"""
        settled: list[str] = []
        completeness = {g["藏品编号"]: g for g in self.artifact_completeness(row)}
        loans = store.rows("loan_out")
        for loan in loans:
            code = loan.get("藏品编号")
            group = completeness.get(code)
            if group is None or not group["齐套"] or loan.get("status") == "已归还":
                continue
            loan["status"] = "已归还"
            loan["归还状态"] = "已归还"
            loan["pending"] = False
            loan["abnormal"] = False
            loan["外借归还凭证"] = {
                "来源清单": row.get("清单编号"),
                "齐套箱号": group["箱号"],
                "分件归还号": group["分件归还号"],
                "确认班次": team,
                "确认人": operator,
                "确认时间": _now(),
            }
            settled.append(code)
            row["logs"].append({
                "时间": _now(), "动作": "外借归还结清", "操作人": operator,
                "细节": f"藏品 {code} 所需箱 {'、'.join(group['箱号'])} 全部收齐，"
                        "外借管理确认归还",
            })
        return settled

    def loan_return_check(self, loan_id: int) -> dict[str, Any]:
        """外借管理「确认归还」前的齐套校验：缺箱藏品继续留在交接清单上。"""
        loan = store.find("loan_out", loan_id)
        if loan is None:
            return {"可归还": False, "原因": f"借展档案 {loan_id} 不存在"}
        code = loan.get("藏品编号")
        for row in store.rows(self.MODULE):
            for group in self.artifact_completeness(row):
                if group["藏品编号"] != code:
                    continue
                return {
                    "可归还": group["齐套"],
                    "藏品编号": code,
                    "清单编号": row.get("清单编号"),
                    "所需箱": group["箱号"],
                    "已收箱": group["已收箱"],
                    "缺箱": group["缺箱"],
                    "分件归还号": group["分件归还号"],
                    "原因": "全部箱已收齐" if group["齐套"]
                    else f"仍缺箱 {'、'.join(group['缺箱'])}，藏品继续留在交接清单上",
                }
        return {"可归还": True, "藏品编号": code, "原因": "该藏品未纳入装车交接清单，按普通流程办理"}
