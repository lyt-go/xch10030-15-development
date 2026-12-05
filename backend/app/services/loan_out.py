"""外借管理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

「确认归还」消费装车交接清单：一件藏品所需箱全部收齐才允许结清，
缺箱藏品继续留在交接清单上，由分箱签收/换车重签补齐后再办。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.loading_handover import LoadingHandoverService
from app.store import store


class LoanOutService(BaseModuleService):
    MODULE = "loan_out"
    ENTITY = "借展档案"
    OPERATION_TERM = "提交申请"
    ACTION_HOLD = None
    LIST_FIELDS = ["藏品编号", "借用单位", "借展项目", "借出日期", "应还日期", "经办人", "归还状态", "备注说明"]
    REQUIRED_FIELDS = ["藏品编号", "借用单位", "借展项目"]
    STATUS_ORDER = ["申请中", "已批准", "已借出", "已归还", "逾期未还"]
    ACTION_RULES = {"提交申请": "已批准", "批准借出": "已借出", "确认归还": "已归还", "催还通知": "逾期未还"}
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.handover = LoadingHandoverService()

    def _run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        if action == "确认归还":
            check = self.handover.loan_return_check(entry_id)
            if not check.get("可归还"):
                return store.find(self.MODULE, entry_id), (
                    f"外借归还被装车交接清单拦截：{check.get('原因')}；"
                    "缺箱补齐并齐套后才能确认归还"
                )
        return super()._run_action(entry_id, action)
