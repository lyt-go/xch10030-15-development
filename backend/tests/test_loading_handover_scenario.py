"""端到端场景验证：分箱签收 / 超时重试幂等 / 缺件 / 换车重签 / 齐套外借 / 追溯。

直接运行：python3 -I tests/test_loading_handover_scenario.py
脚本会用临时 SQLite 库在 8011 端口自启一个隔离的 uvicorn，跑完即销毁。
也可通过 BASE_URL 指向已运行的服务（需为重置过的种子库）。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8011")


def call(method, path, body=None, expect_error=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        payload = json.loads(exc.read().decode())
        if expect_error:
            return exc.code, payload
        raise AssertionError(f"未预期的错误 {exc.code}: {payload}")


def wait_health(timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(BASE + "/api/health") as resp:
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError("测试服务未在限定时间内就绪")


def spawn_server():
    global BASE
    if "BASE_URL" in os.environ:
        return None
    free_port = socket.socket()
    free_port.bind(("127.0.0.1", 0))
    chosen = free_port.getsockname()[1]
    free_port.close()
    global BASE
    BASE = f"http://127.0.0.1:{chosen}"
    backend_root = Path(__file__).resolve().parents[1]
    db_dir = tempfile.mkdtemp(prefix="handover-test-")
    env = {**os.environ, "WORKBENCH_DB": str(Path(db_dir) / "test.sqlite3")}
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(chosen)],
        cwd=backend_root, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    wait_health()
    return proc


def run_scenario():
    # 0. 初始清单
    status, data = call("GET", "/api/loading_handover")
    assert data["items"][0]["待签收"] == 3
    print("0. 清单初始三箱待签收 ✓")

    # 1. 库房先签收 C（第二件藏品唯一箱）
    status, data = call("POST", "/api/loading_handover/1/sign", {
        "box_codes": ["BOX-C"], "missing_codes": [],
        "entry_channel": "初次运单签收", "handover_basis": "初次运单 WB-2026-0001",
        "team": "库房一班", "location": "一号库收件位", "operator": "赵刚"})
    assert data["ok"] and "ARTI-1007" in data["message"]
    status, loan = call("GET", "/api/loan_out/7")
    assert loan["status"] == "已归还", loan
    assert loan["外借归还凭证"]["来源清单"] == "LH-2026-0001"
    print("1. C 箱齐套，ARTI-1007 外借自动确认归还 ✓")

    # 2. 上报 A、C 签回，模拟响应超时（A 首次收件落库，C 重复扫描）
    status, data = call("POST", "/api/loading_handover/1/sign", {
        "box_codes": ["BOX-A", "BOX-C"], "missing_codes": [],
        "entry_channel": "初次运单签收", "handover_basis": "初次运单 WB-2026-0001",
        "team": "库房一班", "location": "一号库收件位", "operator": "赵刚",
        "simulate_timeout": True}, expect_error=True)
    assert status == 504 and data["timeout"] is True
    print("2. A/C 上报后响应超时 504，但签收已落库 ✓")

    # 3. 一班持原票重试：A、C 都只认首次有效收件
    status, data = call("POST", "/api/loading_handover/1/sign", {
        "box_codes": ["BOX-A", "BOX-C"], "missing_codes": [],
        "entry_channel": "初次运单签收", "handover_basis": "初次运单 WB-2026-0001",
        "team": "库房一班", "location": "一号库收件位", "operator": "赵刚"})
    assert data["ok"] and "重复扫描 2 箱只认首次有效收件" in data["message"]
    print("3. 超时后持原参数重试，幂等只认首次收件 ✓")

    # 4. 第一件藏品缺 B，外借归还必须被拦截
    status, data = call("POST", "/api/loan_out/6/actions", {"action": "确认归还"})
    assert "外借归还被装车交接清单拦截" in data["message"] and "缺箱" in data["message"]
    assert data["entry"]["status"] == "已借出"
    print("4. ARTI-1006 缺 B 箱，外借确认归还被拦截 ✓")

    # 5. 一批收回时标出缺件 B
    status, data = call("POST", "/api/loading_handover/1/sign", {
        "box_codes": [], "missing_codes": ["BOX-B"],
        "entry_channel": "初次运单签收", "handover_basis": "初次运单 WB-2026-0001",
        "team": "库房一班", "location": "一号库收件位", "operator": "赵刚"})
    assert "缺件 1 箱" in data["message"] and data["entry"]["abnormal"] is True
    print("5. B 标缺件并继续挂在清单上 ✓")

    # 6. B 换到下一辆车（原车承运人/箱号/分件归还号保留）
    status, data = call("POST", "/api/loading_handover/1/transfer", {
        "box_codes": ["BOX-B"], "new_trip_no": "TRUCK-08",
        "new_waybill_no": "WB-2026-0008", "new_carrier": "省博运输处·李安",
        "team": "库房换车班", "location": "中转月台", "operator": "钱进",
        "remark": "原车故障，B箱改挂下一辆车"})
    box_b = next(b for b in data["entry"]["boxes"] if b["箱号"] == "BOX-B")
    assert box_b["现车次"] == "TRUCK-08"
    assert box_b["原车车次"] == "TRUCK-07"
    assert box_b["原车承运人"] == "国博运输公司·王大勇"
    assert box_b["分件归还号"] == "GRH-0001-B"
    print("6. B 换车 TRUCK-07 → TRUCK-08，首车信息保留 ✓")

    # 7. 第一班持原票继续申请交接 A（仍只认一次）
    status, data = call("POST", "/api/loading_handover/1/sign", {
        "box_codes": ["BOX-A"], "missing_codes": [],
        "entry_channel": "初次运单签收", "handover_basis": "初次运单 WB-2026-0001",
        "team": "库房一班", "location": "一号库收件位", "operator": "赵刚"})
    assert "重复扫描 1 箱" in data["message"]
    print("7. 第一班持原票继续申请交接 A，重复扫描不重复收件 ✓")

    # 8. 第二班在换车后按重签交接接收 B
    status, data = call("POST", "/api/loading_handover/1/sign", {
        "box_codes": ["BOX-B"], "missing_codes": [],
        "entry_channel": "换车重签", "handover_basis": "重签交接单 WB-2026-0008",
        "team": "库房换车班", "location": "二号库收件位", "operator": "钱进"})
    assert "有效收件 1 箱：BOX-B" in data["message"]
    assert "ARTI-1006" in data["message"]
    print("8. 第二班按重签交接接收 B，A/B 齐套结清第一件 ✓")

    # 9. 外借与清单状态核验
    status, loan6 = call("GET", "/api/loan_out/6")
    assert loan6["status"] == "已归还"
    assert loan6["外借归还凭证"]["齐套箱号"] == ["BOX-A", "BOX-B"]
    status, detail = call("GET", "/api/loading_handover/1")
    assert detail["status"] == "已结清" and detail["pending"] is False
    assert all(g["齐套"] for g in detail["藏品齐套"])
    print("9. 第一件外借结清，清单整体已结清 ✓")

    # 10. 追溯 B：原车承运人、唯一分件归还号、保管链
    status, trace = call("GET", "/api/loading_handover/1/trace/BOX-B")
    assert trace["原车承运人"] == "国博运输公司·王大勇"
    assert trace["分件归还号"] == "GRH-0001-B"
    assert trace["现车次"] == "TRUCK-08"
    assert len(trace["换车记录"]) == 1
    nodes = [c["节点"] for c in trace["保管链"]]
    assert nodes == ["装车交接", "缺件登记", "调换运输车次", "分箱签收（换车重签）"], nodes
    print("10. B 追溯：原车承运人/分件归还号/换车/保管链完整 ✓")

    # 11. 追溯 A
    status, trace_a = call("GET", "/api/loading_handover/1/trace/BOX-A")
    assert trace_a["分件归还号"] == "GRH-0001-A"
    assert trace_a["签收入口"] == "初次运单签收"
    print("11. A 追溯：初次运单入口与分件归还号一致 ✓")

    # 12. 未知箱号校验
    status, data = call("POST", "/api/loading_handover/1/sign", {
        "box_codes": ["BOX-X"], "missing_codes": [],
        "entry_channel": "初次运单签收", "handover_basis": "WB-2026-0001",
        "team": "库房一班", "location": "一号库收件位", "operator": "赵刚"},
        expect_error=True)
    assert status == 400 and "不属于本清单" in data["detail"]
    print("12. 未知箱号被拒绝 ✓")


def main():
    proc = spawn_server()
    try:
        run_scenario()
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=10)
    print("\n✅ 全部 12 个场景断言通过")


if __name__ == "__main__":
    main()
