"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


# ── 装车交接 / 分箱签收专用契约 ─────────────────────────────────────


class BoxSignPayload(BaseModel):
    """分箱签收：一次可收多箱，并标出缺件；两个交接入口共用同一套规则。"""

    box_codes: list[str] = Field(default_factory=list)
    missing_codes: list[str] = Field(default_factory=list)
    entry_channel: str  # 初次运单签收 | 换车重签
    handover_basis: str  # 初次运单 / 重签交接单号
    team: str  # 库房班次
    location: str  # 收件位置
    operator: str
    simulate_timeout: bool = False


class TransferPayload(BaseModel):
    """调换运输车次：原箱改挂新车次，原车信息保留以便追溯。"""

    box_codes: list[str]
    new_trip_no: str
    new_waybill_no: str
    new_carrier: str
    team: str
    location: str
    operator: str
    remark: str | None = None
