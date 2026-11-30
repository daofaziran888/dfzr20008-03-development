"""清洁回访领域服务：受理居家清洁低分评价，跟踪补做到投诉结清。

回访单是低分清洁评价的唯一有效归集载体：
- 每条低分评价（或旧低分建议）只能产生一张在办回访单；
- 回访单留存原评价快照与原清洁单编号，来源始终可查；
- 补做上门单由回访单核准确认，同一未办结诉求重交不重复生成。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CleanFollowService(BaseModuleService):
    MODULE = "clean_follow"
    ENTITY = "清洁回访单"
    OPERATION_TERM = "受理投诉"
    LIST_FIELDS = [
        "登记编号", "责任人", "回访状态", "关联老人ID", "关联老人姓名",
        "清洁项目", "来源类型", "来源评价ID", "原清洁单编号",
        "原评价评分", "原评价建议", "补做单ID", "转交备注", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联老人ID", "清洁项目", "责任人"]
    # 待受理 → 补做中 → 已办结；结清失败可转交下一班（已转交仍在办）
    STATUS_ORDER = ["待受理", "补做中", "已办结", "已转交"]
    ACTION_RULES = {
        "受理投诉": "补做中",
        "提交确认": "补做中",
        "结清投诉": "已办结",
        "转交下一班": "已转交",
    }
    NEGATIVE_ACTIONS = []

    # 仍在办、可以继续发起补做或结清的状态
    OPEN_STATUSES = ("待受理", "补做中", "已转交")
    # 已终态、评价已被有效归集的状态
    CLOSED_STATUSES = ("已办结",)
