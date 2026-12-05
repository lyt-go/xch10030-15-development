"""装车交接清单专用路由：分箱签收、缺件、换车重签、追溯与齐套查询。

路径挂在 /api/loading_handover 下，需在通用资源路由之前注册，
否则 /api/{module} 动态段会抢先匹配。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.schemas import BoxSignPayload, TransferPayload
from app.services.loading_handover import LoadingHandoverService

router = APIRouter(prefix="/api/loading_handover", tags=["装车交接·分箱签收"])
service = LoadingHandoverService()


@router.get("")
def list_handover() -> dict:
    """装车交接清单列表（含每单的签收/缺件统计）。"""
    items = service.list_summaries()
    return {"items": items, "total": len(items)}


@router.get("/{entry_id}")
def handover_detail(entry_id: int) -> dict:
    detail = service.detail(entry_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"装车交接清单 {entry_id} 不存在")
    return detail


@router.post("/{entry_id}/sign")
def sign_boxes(entry_id: int, payload: BoxSignPayload):
    """分箱签收：从装车交接清单一批收回多件并标出缺件。

    simulate_timeout=True 时收件已落库但返回 504，模拟库房上报后响应超时；
    客户端持原参数重试，命中幂等分支返回首次有效收件凭证。
    """
    detail, message, simulate_timeout = service.sign_boxes(
        entry_id,
        box_codes=payload.box_codes,
        missing_codes=payload.missing_codes,
        entry_channel=payload.entry_channel,
        handover_basis=payload.handover_basis,
        team=payload.team,
        location=payload.location,
        operator=payload.operator,
        simulate_timeout=payload.simulate_timeout,
    )
    if detail is None:
        raise HTTPException(status_code=400, detail=message)
    if simulate_timeout:
        # 数据已提交，仅网络层超时：重试时同箱扫描不会产生第二次有效收件
        return JSONResponse(status_code=504, content={
            "ok": False,
            "timeout": True,
            "message": "收件响应超时（签收已落库，请持原参数重试，重复扫描只认一次）",
            "entry": detail,
        })
    return {"ok": True, "message": message, "entry": detail}


@router.post("/{entry_id}/transfer")
def transfer_trip(entry_id: int, payload: TransferPayload) -> dict:
    """调换运输车次：原箱改挂新车次，原车承运人/箱号/分件归还号保留。"""
    detail, message = service.transfer_trip(
        entry_id,
        box_codes=payload.box_codes,
        new_trip_no=payload.new_trip_no,
        new_waybill_no=payload.new_waybill_no,
        new_carrier=payload.new_carrier,
        team=payload.team,
        location=payload.location,
        operator=payload.operator,
        remark=payload.remark,
    )
    if detail is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": detail}


@router.get("/{entry_id}/trace/{box_code}")
def trace_box(entry_id: int, box_code: str) -> dict:
    """追溯：原车承运人、与箱号关联的唯一分件归还号、保管链与未齐套后续操作。"""
    trace = service.trace_box(entry_id, box_code)
    if trace is None:
        raise HTTPException(status_code=404, detail=f"清单 {entry_id} 下未找到箱 {box_code}")
    return trace
