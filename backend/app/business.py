"""社区居家养老管理平台 — 跨模块业务逻辑。

将 18 个独立模块通过真实业务数据流串联起来，包含：
- 13 条跨模块数据链路
- 真实业务规则（照护等级升级、药品冲突检测、志愿者容量控制等）
- 3 种业务角色（社区管家、护理员、健康管理师）
"""
from __future__ import annotations

from typing import Any

from app.store import store

# ============================================================================
# 工具函数
# ============================================================================

def _find_module_rows(module: str) -> list[dict[str, Any]]:
    return store.rows(module)


def _find_by_id(module: str, entry_id: int) -> dict[str, Any] | None:
    return store.find(module, entry_id)


def _find_by_field(module: str, field: str, value: str) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(module)
        if str(row.get(field, "")).casefold() == value.casefold()
    ]


def _find_by_contains(module: str, field: str, value: str) -> list[dict[str, Any]]:
    v = value.casefold()
    return [
        row for row in store.rows(module)
        if v in str(row.get(field, "")).casefold()
    ]


# ============================================================================
# 链 1：老人档案 → 健康档案 → 照护计划
# ============================================================================

def link_health_file_to_elder(elder_id: int, health_file_id: int) -> dict[str, Any]:
    """将健康档案关联到老人，并在照护计划中引用健康数据判断照护等级。"""
    elder = _find_by_id("elder", elder_id)
    hf = _find_by_id("health_file", health_file_id)
    if not elder or not hf:
        return {"ok": False, "message": "老人或健康档案不存在"}

    # 健康档案关联老人
    elder_name = elder.get("姓名", "")
    elder_addr = elder.get("居住地址", "")
    hf["关联老人ID"] = elder_id
    hf["关联老人姓名"] = elder_name

    # 根据健康档案评估照护等级
    disease = str(hf.get("基础疾病", ""))
    allergy = str(hf.get("过敏史", ""))
    medication = str(hf.get("用药情况", ""))

    disease_count = len(disease.replace("无", "").replace("、", ",").replace("，", ",").split(","))
    med_count = len(medication.replace("无", "").replace("、", ",").replace("，", ",").split(","))
    has_allergy = allergy and "无" not in allergy

    critical_keywords = ["冠心病", "心力衰竭", "心功能不全", "癌症", "肾功能不全",
                        "脑卒中", "脑中风"]
    is_critical = any(kw in disease for kw in critical_keywords)

    if disease_count <= 1 and med_count <= 1 and not has_allergy and not is_critical:
        care_level = "一级（基本照护）"
    elif disease_count <= 2 and med_count <= 2 and not is_critical:
        care_level = "二级（中度照护）"
    elif disease_count <= 3 and not is_critical:
        care_level = "三级（重点照护）"
    else:
        care_level = "四级（特级照护）"

    return {
        "ok": True,
        "message": f"已关联老人「{elder_name}」，推荐照护等级：{care_level}",
        "care_level": care_level,
        "elder_id": elder_id,
        "health_file_id": health_file_id,
    }


def determine_care_level(auto: bool = False, elder_id: int | None = None,
                         health_file_id: int | None = None) -> dict[str, Any]:
    """基于老人档案和健康数据，自动判定照护等级。"""
    if not elder_id or not health_file_id:
        return {"ok": False, "message": "需提供老人ID和健康档案ID"}

    elder = _find_by_id("elder", elder_id)
    hf = _find_by_id("health_file", health_file_id)
    if not elder or not hf:
        return {"ok": False, "message": "数据不完整"}

    return link_health_file_to_elder(elder_id, health_file_id)


# ============================================================================
# 链 2：照护计划 → 上门探访 → 健康档案
# ============================================================================

def schedule_home_visit_from_care_plan(care_plan_id: int,
                                       visit_date: str,
                                       visitor: str) -> dict[str, Any]:
    """从照护计划生成上门探访任务。"""
    cp = _find_by_id("care_plan", care_plan_id)
    if not cp:
        return {"ok": False, "message": "照护计划不存在"}

    rows = store.rows("home_visit")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    visit = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "探访日期": visit_date,
        "精神状态": "",
        "生活自理": "",
        "异常体征": "",
        "登记编号": f"HOME-{new_id:04d}",
        "负责人": visitor,
        "生效版本": "v1",
        "备注说明": f"来自照护计划 {care_plan_id}",
        "关联照护计划ID": care_plan_id,
        "关联照护等级": cp.get("照护等级", ""),
    }
    rows.append(visit)
    return {"ok": True, "message": f"已从照护计划安排探访", "visit_id": new_id, "entry": visit}


def visit_feedback_to_health(visit_id: int, health_file_id: int,
                             mental_state: str, self_care: str,
                             abnormal_signs: str) -> dict[str, Any]:
    """上门探访结果回写健康档案。"""
    visit = _find_by_id("home_visit", visit_id)
    hf = _find_by_id("health_file", health_file_id)
    if not visit or not hf:
        return {"ok": False, "message": "探访记录或健康档案不存在"}

    visit["精神状态"] = mental_state
    visit["生活自理"] = self_care
    visit["异常体征"] = abnormal_signs
    visit["pending"] = False

    # 更新健康档案
    old_bp = str(hf.get("血压记录", ""))
    hf["血压记录"] = f"{old_bp} | 探访{visit_date_short(visit)}: BP{abnormal_signs}"

    # 趋势判断：连续 3 次探访异常则触发升级
    elder_visits = [
        v for v in store.rows("home_visit")
        if v.get("关联照护计划ID") == visit.get("关联照护计划ID") and v.get("异常体征")
    ]
    trend = "稳定"
    if len(elder_visits) >= 2 and all(v.get("abnormal") for v in elder_visits):
        trend = "恶化趋势（建议升级照护等级）"
    elif len(elder_visits) >= 2:
        trend = "波动（需持续观察）"

    return {
        "ok": True,
        "message": "探访结果已回写健康档案",
        "trend": trend,
        "visit_id": visit_id,
    }


def visit_date_short(visit: dict) -> str:
    d = str(visit.get("探访日期", ""))
    return d.replace("-", "")[-4:] if "-" in d else d


# ============================================================================
# 链 3：照护计划 → 助餐配送
# ============================================================================

def plan_meal_from_care(care_plan_id: int, meal_type: str,
                        delivery_addr: str, delivery_time: str,
                        elder_id: int | None = None) -> dict[str, Any]:
    """从照护计划触发助餐配送，检查老人饮食禁忌。"""
    cp = _find_by_id("care_plan", care_plan_id)
    if not cp:
        return {"ok": False, "message": "照护计划不存在"}

    # 检查关联的健康档案中的饮食禁忌
    dietary_warnings: list[str] = []
    if elder_id:
        all_hf = store.rows("health_file")
        elder_hf = [h for h in all_hf if h.get("关联老人ID") == elder_id]
        for hf in elder_hf:
            allergy = str(hf.get("过敏史", ""))
            if allergy and "无" not in allergy:
                dietary_warnings.append(f"过敏警告：{allergy}")
            disease = str(hf.get("基础疾病", ""))
            if "糖尿病" in disease and "低糖" not in meal_type:
                dietary_warnings.append(f"糖尿病饮食警告：建议低糖餐食")
            if "高血压" in disease:
                dietary_warnings.append(f"高血压饮食警告：建议低盐餐食")

    rows = store.rows("meal_deliver")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    meal = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "餐食类型": meal_type,
        "禁忌备注": "、".join(dietary_warnings) if dietary_warnings else "无禁忌",
        "配送地址": delivery_addr,
        "送达时间": delivery_time,
        "登记编号": f"MEAL-{new_id:04d}",
        "负责人": cp.get("责任人", ""),
        "生效版本": "v1",
        "备注说明": f"来自照护计划 {care_plan_id}",
        "关联照护计划ID": care_plan_id,
    }
    rows.append(meal)
    return {
        "ok": True,
        "message": "已从照护计划创建助餐配送单",
        "meal_id": new_id,
        "warnings": dietary_warnings,
        "entry": meal,
    }


# ============================================================================
# 链 4：健康档案 → 用药提醒 → 上门探访
# ============================================================================

def schedule_medicine_from_health(health_file_id: int, elder_id: int) -> dict[str, Any]:
    """基于健康档案的用药列表生成用药提醒，并检查用药冲突。"""
    hf = _find_by_id("health_file", health_file_id)
    if not hf:
        return {"ok": False, "message": "健康档案不存在"}

    medication = str(hf.get("用药情况", ""))
    if not medication or medication == "无":
        return {"ok": False, "message": "健康档案中无用药记录"}

    # 解析用药（格式：药名(时间)-用量）
    med_list = medication.replace("、", ",").replace("，", ",").split(",")
    med_list = [m.strip() for m in med_list if m.strip()]

    # 检测冲突：同一时间多药品
    time_groups: dict[str, list[str]] = {}
    created_ids: list[int] = []
    conflicts: list[dict[str, Any]] = []

    for med_item in med_list:
        parts = med_item.split("-")
        med_name = parts[0].strip() if parts else med_item
        dosage = parts[1].strip() if len(parts) > 1 else "按说明书"
        med_time = "08:00"

        if "(" in med_name:
            paren = med_name.index("(")
            if ")" in med_name:
                med_time = med_name[paren + 1:med_name.index(")")]
                med_name = med_name[:paren]

        rows = store.rows("medicine_rem")
        new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        rem = {
            "id": new_id,
            "status": "草稿",
            "pending": True,
            "abnormal": False,
            "药品名称": med_name,
            "服用时间": med_time,
            "用量": dosage.strip(),
            "提醒方式": "APP推送",
            "登记编号": f"MEDI-{new_id:04d}",
            "负责人": "系统自动",
            "生效版本": "v1",
            "备注说明": f"来自健康档案 {health_file_id}",
            "关联健康档案ID": health_file_id,
            "关联老人ID": elder_id,
        }
        rows.append(rem)
        created_ids.append(new_id)

        if med_time in time_groups:
            time_groups[med_time].append(med_name)
        else:
            time_groups[med_time] = [med_name]

    for t, names in time_groups.items():
        if len(names) > 1:
            conflicts.append({"time": t, "medications": names,
                              "warning": f"同一时间 {t} 服用多种药品：{', '.join(names)}，建议咨询医师"})

    return {
        "ok": True,
        "message": f"已创建 {len(created_ids)} 条用药提醒",
        "reminder_ids": created_ids,
        "conflicts": conflicts,
    }


def verify_medication_adherence(visit_id: int, medicine_rem_ids: list[int],
                                result: str) -> dict[str, Any]:
    """上门探访时核实用药依从性。"""
    visit = _find_by_id("home_visit", visit_id)
    if not visit:
        return {"ok": False, "message": "探访记录不存在"}

    reminders = []
    for rid in medicine_rem_ids:
        rem = _find_by_id("medicine_rem", rid)
        if rem:
            reminders.append(rem)
            rem["依从性核实"] = result
            rem["核实探访ID"] = visit_id

    visit["用药核实"] = f"核实{len(reminders)}条用药提醒，结果：{result}"
    return {
        "ok": True,
        "message": f"已核实 {len(reminders)} 条用药提醒",
        "result": result,
    }


# ============================================================================
# 链 5：照护计划 → 康复训练 → 健康检查
# ============================================================================

def schedule_rehab_from_care(care_plan_id: int, elder_id: int,
                             train_items: str, frequency: str) -> dict[str, Any]:
    """从照护计划生成康复训练计划。"""
    cp = _find_by_id("care_plan", care_plan_id)
    if not cp:
        return {"ok": False, "message": "照护计划不存在"}

    rows = store.rows("rehab_train")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    rehab = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "训练项目": train_items,
        "训练频次": frequency,
        "指导人员": cp.get("责任人", ""),
        "进展评估": "待评估",
        "登记编号": f"REHA-{new_id:04d}",
        "负责人": cp.get("责任人", ""),
        "生效版本": "v1",
        "备注说明": f"来自照护计划 {care_plan_id}",
        "关联照护计划ID": care_plan_id,
        "关联老人ID": elder_id,
    }
    rows.append(rehab)
    return {"ok": True, "message": "已创建康复训练计划", "rehab_id": new_id, "entry": rehab}


def evaluate_rehab_progress(rehab_id: int, progress: str) -> dict[str, Any]:
    """评估康复训练进展。"""
    rehab = _find_by_id("rehab_train", rehab_id)
    if not rehab:
        return {"ok": False, "message": "康复训练记录不存在"}

    rehab["进展评估"] = progress
    rehab["pending"] = progress in ["待评估", "进行中"]

    return {"ok": True, "message": f"已更新康复评估：{progress}"}


# ============================================================================
# 链 6：健康档案 → 定期体检
# ============================================================================

def schedule_health_check_from_file(health_file_id: int, elder_id: int,
                                    check_date: str, agency: str) -> dict[str, Any]:
    """基于健康档案基线安排定期体检。"""
    hf = _find_by_id("health_file", health_file_id)
    if not hf:
        return {"ok": False, "message": "健康档案不存在"}

    baseline = f"基线疾病：{hf.get('基础疾病', '')}；基线血压：{hf.get('血压记录', '')}"
    rows = store.rows("health_check")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    check = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "体检日期": check_date,
        "体检机构": agency,
        "主要发现": "",
        "复诊建议": "",
        "登记编号": f"HEAL-{new_id:04d}",
        "负责人": "系统自动",
        "生效版本": "v1",
        "备注说明": baseline,
        "关联健康档案ID": health_file_id,
        "关联老人ID": elder_id,
    }
    rows.append(check)
    return {"ok": True, "message": "已安排定期体检", "check_id": new_id, "entry": check}


def update_health_from_check(check_id: int) -> dict[str, Any]:
    """体检结果回写健康档案。"""
    check = _find_by_id("health_check", check_id)
    if not check:
        return {"ok": False, "message": "体检记录不存在"}

    hf_id = check.get("关联健康档案ID")
    if not hf_id:
        return {"ok": False, "message": "体检未关联健康档案"}

    hf = _find_by_id("health_file", hf_id)
    if not hf:
        return {"ok": False, "message": "关联的健康档案不存在"}

    findings = str(check.get("主要发现", ""))
    suggestion = str(check.get("复诊建议", ""))
    old_findings = str(hf.get("备注说明", ""))
    hf["备注说明"] = f"{old_findings} | 体检更新：{findings}，建议：{suggestion}"
    check["pending"] = False

    return {"ok": True, "message": "体检结果已回写健康档案"}


# ============================================================================
# 链 7：紧急救助 → 家属通知 → 健康档案
# ============================================================================

def emergency_rescue_with_notify(elder_id: int, rescue_time: str,
                                 rescue_method: str, response_minutes: int,
                                 result: str) -> dict[str, Any]:
    """紧急救助触发家属通知并更新健康档案。"""
    elder = _find_by_id("elder", elder_id)
    if not elder:
        return {"ok": False, "message": "老人档案不存在"}

    # 创建救助记录
    rescue_rows = store.rows("emer_rescue")
    new_rid = max((int(row.get("id", 0)) for row in rescue_rows), default=0) + 1
    rescue = {
        "id": new_rid,
        "status": "草稿",
        "pending": True,
        "abnormal": response_minutes > 15,
        "求助时间": rescue_time,
        "求助方式": rescue_method,
        "响应时长": f"{response_minutes}分钟",
        "处置结果": result,
        "登记编号": f"EMER-{new_rid:04d}",
        "负责人": "社区管家",
        "生效版本": "v1",
        "备注说明": f"关联老人 {elder.get('姓名', '')}",
        "关联老人ID": elder_id,
    }
    rescue_rows.append(rescue)

    # 创建家属通知
    notify_rows = store.rows("family_notify")
    new_nid = max((int(row.get("id", 0)) for row in notify_rows), default=0) + 1
    notify = {
        "id": new_nid,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "通知事项": f"紧急救助通知：{result}",
        "家属联系": str(elder.get("紧急联系", "")),
        "通知方式": "电话+短信",
        "回复状态": "待回复",
        "登记编号": f"FAMI-{new_nid:04d}",
        "负责人": "社区管家",
        "生效版本": "v1",
        "备注说明": f"紧急救助 {new_rid} 关联通知",
        "关联救助ID": new_rid,
        "关联老人ID": elder_id,
    }
    notify_rows.append(notify)

    # 更新健康档案
    elder_hfs = [
        h for h in store.rows("health_file")
        if h.get("关联老人ID") == elder_id
    ]
    for hf in elder_hfs:
        hf["备注说明"] = str(hf.get("备注说明", "")) + f" | 紧急救助记录（{rescue_time}）：{result}"
        hf["abnormal"] = True

    response_ok = response_minutes <= 15

    return {
        "ok": True,
        "message": "已记录紧急救助、通知家属并更新健康档案",
        "rescue_id": new_rid,
        "notify_id": new_nid,
        "response_time_ok": response_ok,
        "response_warning": "" if response_ok else f"响应时间 {response_minutes} 分钟超出标准（15分钟）",
    }


# ============================================================================
# 链 8：照护计划 → 居家清洁 → 服务评价
# ============================================================================

def schedule_cleaning_from_care(care_plan_id: int, clean_items: str,
                                duration: str, supplies: str) -> dict[str, Any]:
    """从照护计划安排居家清洁。"""
    cp = _find_by_id("care_plan", care_plan_id)
    if not cp:
        return {"ok": False, "message": "照护计划不存在"}

    rows = store.rows("house_clean")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    clean = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "清洁项目": clean_items,
        "服务时长": duration,
        "清洁用品": supplies,
        "满意度": "",
        "登记编号": f"HOUS-{new_id:04d}",
        "负责人": cp.get("责任人", ""),
        "生效版本": "v1",
        "备注说明": f"来自照护计划 {care_plan_id}",
        "关联照护计划ID": care_plan_id,
        "关联老人ID": cp.get("关联老人ID"),
    }
    rows.append(clean)
    return {"ok": True, "message": "已安排居家清洁", "clean_id": new_id, "entry": clean}


def rate_service(evaluator: str, service_type: str, service_id: int,
                 score: int, feedback: str) -> dict[str, Any]:
    """对居家清洁或助餐配送进行服务评价。"""
    if service_type not in ("house_clean", "meal_deliver"):
        return {"ok": False, "message": f"不支持评价 {service_type} 服务"}

    service = _find_by_id(service_type, service_id)
    if not service:
        return {"ok": False, "message": f"{service_type} 服务 {service_id} 不存在"}

    rows = store.rows("service_eval")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    eval_entry = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": score < 3,
        "评价对象": evaluator,
        "服务项": f"{service_type}({service_id})",
        "评分": str(score),
        "反馈建议": feedback,
        "登记编号": f"SERV-{new_id:04d}",
        "负责人": "社区管家",
        "生效版本": "v1",
        "备注说明": f"评价 {service_type} {service_id}",
        "关联服务ID": service_id,
        "关联服务类型": service_type,
        "关联老人ID": service.get("关联老人ID"),
    }
    rows.append(eval_entry)

    # 低分触发服务回访
    follow_up = ""
    if score < 3:
        follow_up = "低分评价，建议48小时内安排回访"

    return {
        "ok": True,
        "message": "已记录服务评价",
        "eval_id": new_id,
        "follow_up_needed": score < 3,
        "follow_up_suggestion": follow_up,
    }


def rate_meal_service(evaluator: str, meal_id: int,
                      score: int, feedback: str) -> dict[str, Any]:
    """对助餐配送进行评价。"""
    return rate_service(evaluator, "meal_deliver", meal_id, score, feedback)


def rate_clean_service(evaluator: str, clean_id: int,
                       score: int, feedback: str) -> dict[str, Any]:
    """对居家清洁进行评价。"""
    return rate_service(evaluator, "house_clean", clean_id, score, feedback)


# ============================================================================
# 链 8 扩展：居家清洁低分评价 → 清洁回访 → 清洁排班补做 → 投诉结清
# ============================================================================

LOW_SCORE_LINE = 3  # 评分低于 3 分视为低分（投诉）


def _elder_of(elder_id: Any) -> dict[str, Any] | None:
    return _find_by_id("elder", int(elder_id)) if elder_id else None


def _open_follows_for_elder_item(elder_id: Any, clean_item: str) -> list[dict[str, Any]]:
    """同一户、同一清洁项目仍在办的回访单（用于识别跨订单的重复投诉）。"""
    item = str(clean_item or "").strip()
    return [
        f for f in store.rows("clean_follow")
        if f.get("关联老人ID") == elder_id
        and str(f.get("清洁项目", "")).strip() == item
        and f.get("status") != "已办结"
    ]


def accept_clean_follow_from_eval(eval_id: int, operator: str) -> dict[str, Any]:
    """受理一条居家清洁低分评价，生成清洁回访单。

    规则：
    - 仅居家清洁、评分低于 3 分的评价可受理；
    - 每条低分评价只能归入一次有效回访（重复受理被拒绝）；
    - 回访责任人固定为该户回访责任人（老人档案的负责人），其他人无法代受理结清；
    - 原样留存评价快照与原清洁单编号，两张清洁单仍各自保留可查来源。
    """
    eval_entry = _find_by_id("service_eval", eval_id)
    if not eval_entry:
        return {"ok": False, "message": f"服务评价 {eval_id} 不存在"}

    # 兼容两种来源写法：结构化「关联服务类型」或旧数据「服务项」中的 居家清洁/house_clean(n)
    service_type = str(eval_entry.get("关联服务类型") or "")
    service_item = str(eval_entry.get("服务项") or "")
    is_clean = service_type == "house_clean" or service_item.startswith(
        ("house_clean", "居家清洁"))
    if not is_clean:
        return {"ok": False, "message": "仅居家清洁评价可发起清洁回访"}

    try:
        score = int(str(eval_entry.get("评分", "0")))
    except ValueError:
        score = 0
    if score >= LOW_SCORE_LINE:
        return {"ok": False, "message": f"评分 {score} 分不属于低分评价，无需回访"}

    # 每条低分评价只能有一次有效回访：一经归集（含已办结）不可重复受理
    already = [
        f for f in store.rows("clean_follow")
        if f.get("来源类型") == "服务评价" and f.get("来源评价ID") == eval_id
    ]
    if already:
        state = already[0].get("status")
        if state == "已办结":
            return {"ok": False, "message": "该低分评价的投诉已办结归档，不能重复受理"}
        return {"ok": False, "message": "该低分评价已存在在办清洁回访单，不能重复受理"}

    clean_id = eval_entry.get("关联服务ID")
    if not clean_id and "(" in service_item and ")" in service_item:
        inside = service_item[service_item.index("(") + 1:service_item.index(")")]
        if inside.isdigit():
            clean_id = int(inside)
    clean = _find_by_id("house_clean", int(clean_id)) if clean_id else None
    elder_id = eval_entry.get("关联老人ID") or (clean or {}).get("关联老人ID")
    elder = _elder_of(elder_id)
    if not elder:
        return {"ok": False, "message": "评价未关联服务对象，无法确定回访责任人"}

    owner = str(elder.get("负责人", "")).strip()
    if not owner:
        return {"ok": False, "message": "该户未配置回访责任人，无法受理"}
    if str(operator or "").strip() and str(operator).strip() != owner:
        return {
            "ok": False,
            "message": f"仅该户回访责任人「{owner}」可受理此投诉，当前操作人「{operator}」无权受理",
        }

    clean_item = str((clean or {}).get("清洁项目", "")).strip() or str(eval_entry.get("服务项", ""))
    clean_code = str((clean or {}).get("登记编号", "")) or ""

    # 同户同项目的在办回访：标记为重复投诉，但仍为本次评价独立建单（来源不同订单）
    repeated = bool(_open_follows_for_elder_item(elder_id, clean_item))

    rows = store.rows("clean_follow")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    follow = {
        "id": new_id,
        "status": "待受理",
        "pending": True,
        "abnormal": True,
        "登记编号": f"FOLL-{new_id:04d}",
        "责任人": owner,
        "回访状态": "待受理",
        "关联老人ID": elder_id,
        "关联老人姓名": elder.get("姓名", ""),
        "清洁项目": clean_item,
        "来源类型": "服务评价",
        "来源评价ID": eval_id,
        "原清洁单编号": clean_code,
        # 原样快照：评价内容不随后续修改而丢失
        "原评价评分": str(score),
        "原评价建议": str(eval_entry.get("反馈建议", "")),
        "补做单ID": None,
        "转交备注": "",
        "生效版本": "v1",
        "备注说明": ("重复投诉：与该户另一张清洁单指向同一项目" if repeated
                  else f"由低分评价 {eval_entry.get('登记编号', eval_id)} 受理"),
    }
    rows.append(follow)

    # 评价侧回写归集标记，便于列表判断是否已受理
    eval_entry["回访单ID"] = new_id
    eval_entry["回访状态"] = "待受理"

    return {
        "ok": True,
        "message": ("已受理重复投诉并生成清洁回访单" if repeated
                    else "已受理低分评价并生成清洁回访单"),
        "follow_id": new_id,
        "follow_code": follow["登记编号"],
        "repeated_complaint": repeated,
        "owner": owner,
        "entry": follow,
    }


def transfer_legacy_clean_to_follow(clean_code: str, operator: str) -> dict[str, Any]:
    """旧低分建议：仅凭原清洁单编号转入回访，并原样查看原评价信息。

    适用于没有正式 service_eval 记录、只在清洁单上留了低分建议的历史单。
    """
    code = str(clean_code or "").strip()
    if not code:
        return {"ok": False, "message": "请提供原清洁单编号"}

    clean = next(
        (r for r in store.rows("house_clean")
         if str(r.get("登记编号", "")).strip() == code),
        None,
    )
    if not clean:
        return {"ok": False, "message": f"原清洁单 {code} 不存在"}

    elder_id = clean.get("关联老人ID")
    elder = _elder_of(elder_id)
    if not elder:
        return {"ok": False, "message": "清洁单未关联服务对象，无法确定回访责任人"}

    owner = str(elder.get("负责人", "")).strip()
    if str(operator or "").strip() and str(operator).strip() != owner:
        return {
            "ok": False,
            "message": f"仅该户回访责任人「{owner}」可转入回访，当前操作人「{operator}」无权操作",
        }

    # 同一旧清洁单只允许一张在办回访
    existed = [
        f for f in store.rows("clean_follow")
        if f.get("来源类型") == "旧清洁单"
        and str(f.get("原清洁单编号", "")).strip() == code
        and f.get("status") != "已办结"
    ]
    if existed:
        return {"ok": False, "message": f"原清洁单 {code} 已存在在办回访单，不能重复转入"}

    clean_item = str(clean.get("清洁项目", "")).strip()
    repeated = bool(_open_follows_for_elder_item(elder_id, clean_item))

    rows = store.rows("clean_follow")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    follow = {
        "id": new_id,
        "status": "待受理",
        "pending": True,
        "abnormal": True,
        "登记编号": f"FOLL-{new_id:04d}",
        "责任人": owner,
        "回访状态": "待受理",
        "关联老人ID": elder_id,
        "关联老人姓名": elder.get("姓名", ""),
        "清洁项目": clean_item,
        "来源类型": "旧清洁单",
        "来源评价ID": None,
        "原清洁单编号": code,
        # 原样留存旧单上的低分建议（满意度/备注），无正式评分时给默认低分
        "原评价评分": "2",
        "原评价建议": str(clean.get("满意度", "") or clean.get("备注说明", "")
                          or "旧低分建议（原单未记录具体反馈）"),
        "补做单ID": None,
        "转交备注": "",
        "生效版本": "v1",
        "备注说明": ("重复投诉：与该户另一张清洁单指向同一项目" if repeated
                  else f"凭原清洁单编号 {code} 转入回访"),
    }
    rows.append(follow)
    clean["回访单ID"] = new_id

    return {
        "ok": True,
        "message": "已凭原清洁单编号转入清洁回访，原评价原样留存",
        "follow_id": new_id,
        "follow_code": follow["登记编号"],
        "repeated_complaint": repeated,
        "owner": owner,
        "entry": follow,
    }


def view_follow_source(follow_id: int) -> dict[str, Any]:
    """查看回访单的原始来源：原评价快照 + 原清洁单，均可回溯。"""
    follow = _find_by_id("clean_follow", follow_id)
    if not follow:
        return {"ok": False, "message": f"清洁回访单 {follow_id} 不存在"}

    source_eval = None
    if follow.get("来源评价ID"):
        source_eval = _find_by_id("service_eval", int(follow["来源评价ID"]))

    source_clean = next(
        (r for r in store.rows("house_clean")
         if str(r.get("登记编号", "")).strip() == str(follow.get("原清洁单编号", ""))),
        None,
    )

    return {
        "ok": True,
        "message": "已返回回访单原始来源",
        "follow_id": follow_id,
        "source_type": follow.get("来源类型"),
        "original_eval": {
            "评价编号": (source_eval or {}).get("登记编号"),
            "评分": follow.get("原评价评分"),
            "反馈建议": follow.get("原评价建议"),
            "服务项": (source_eval or {}).get("服务项"),
        },
        "original_clean": source_clean,
        "snapshot": {
            "原清洁单编号": follow.get("原清洁单编号"),
            "原评价评分": follow.get("原评价评分"),
            "原评价建议": follow.get("原评价建议"),
        },
    }


def schedule_rework_from_follow(follow_id: int, operator: str) -> dict[str, Any]:
    """清洁排班依据清洁回访单核准备做项目与责任人，生成补做上门单。

    同一未办结诉求重复提交时不生成重复上门单：若已存在未完工补做单，直接返回原单。
    """
    follow = _find_by_id("clean_follow", follow_id)
    if not follow:
        return {"ok": False, "message": f"清洁回访单 {follow_id} 不存在"}
    if follow.get("status") == "已办结":
        return {"ok": False, "message": "回访单已办结，不能再安排补做"}

    owner = str(follow.get("责任人", "")).strip()
    if str(operator or "").strip() and str(operator).strip() != owner:
        return {
            "ok": False,
            "message": f"仅该户回访责任人「{owner}」可发起补做，当前操作人「{operator}」无权操作",
        }

    # 防重复上门单：该回访单已关联补做单且尚未完工 → 复用，不再新建
    existing_id = follow.get("补做单ID")
    if existing_id:
        existing = _find_by_id("house_clean", int(existing_id))
        if existing and existing.get("status") != "已确认":
            return {
                "ok": True,
                "message": "该诉求已有未完工补做上门单，不重复生成",
                "rework_id": int(existing_id),
                "reused": True,
                "entry": existing,
            }

    rows = store.rows("house_clean")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    rework = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "清洁项目": str(follow.get("清洁项目", "")),
        "服务时长": "2小时",
        "清洁用品": "社区提供",
        "满意度": "",
        "登记编号": f"HOUS-{new_id:04d}",
        "负责人": owner,
        "生效版本": "v1",
        "备注说明": f"清洁回访补做单，来源回访单 {follow.get('登记编号', follow_id)}",
        "关联老人ID": follow.get("关联老人ID"),
        "关联回访单ID": follow_id,
        "补做标记": "回访补做",
    }
    rows.append(rework)

    follow["补做单ID"] = new_id
    follow["status"] = "补做中"
    follow["回访状态"] = "补做中"
    follow["pending"] = True

    return {
        "ok": True,
        "message": "已依据回访单核准补做项目与责任人，生成补做上门单",
        "rework_id": new_id,
        "rework_code": rework["登记编号"],
        "reused": False,
        "owner": owner,
        "entry": rework,
    }


def complete_rework(rework_id: int) -> dict[str, Any]:
    """登记补做上门单完工（清洁排班完工登记），作为投诉结清的处理凭据。"""
    rework = _find_by_id("house_clean", rework_id)
    if not rework:
        return {"ok": False, "message": f"清洁任务 {rework_id} 不存在"}
    if rework.get("补做标记") != "回访补做":
        return {"ok": False, "message": "该清洁单不是回访补做单，请走常规完工登记"}

    rework["status"] = "已确认"
    rework["pending"] = False
    rework["完工凭据"] = f"补做完工 {rework.get('登记编号', rework_id)}"

    follow_id = rework.get("关联回访单ID")
    if follow_id:
        follow = _find_by_id("clean_follow", int(follow_id))
        if follow:
            follow["回访状态"] = "待结清"
            follow["备注说明"] = str(follow.get("备注说明", "")) + " | 补做已完工，待结清"

    return {"ok": True, "message": "补做上门单已完工，凭据已留存", "rework_id": rework_id}


def close_clean_follow(follow_id: int, operator: str) -> dict[str, Any]:
    """结清投诉。

    - 仅该户回访责任人可结清；
    - 本轮仍有未结项目（补做单未完工）时结清失败，可转交下一班；
    - 结清后评价被有效归集，原处理凭据保留。
    """
    follow = _find_by_id("clean_follow", follow_id)
    if not follow:
        return {"ok": False, "message": f"清洁回访单 {follow_id} 不存在"}
    if follow.get("status") == "已办结":
        return {"ok": False, "message": "回访单已办结，无需重复结清"}

    owner = str(follow.get("责任人", "")).strip()
    if str(operator or "").strip() != owner:
        return {
            "ok": False,
            "message": f"仅该户回访责任人「{owner}」可结清投诉，当前操作人「{operator}」无权结清",
        }

    rework_id = follow.get("补做单ID")
    if not rework_id:
        return {
            "ok": False,
            "message": "尚未发起补做上门单，存在未结项目，结清失败；可转交下一班处理",
            "can_handover": True,
        }
    rework = _find_by_id("house_clean", int(rework_id))
    if not rework or rework.get("status") != "已确认":
        return {
            "ok": False,
            "message": "补做上门单尚未完工，本轮仍有未结项目，结清失败；可转交下一班处理",
            "can_handover": True,
            "rework_id": int(rework_id),
        }

    follow["status"] = "已办结"
    follow["回访状态"] = "已办结"
    follow["pending"] = False
    follow["abnormal"] = False
    follow["结清凭据"] = f"结清凭据：责任人 {owner} 确认，补做单 {rework.get('登记编号', rework_id)} 已完工"
    follow["备注说明"] = str(follow.get("备注说明", "")) + " | 投诉已结清"

    # 回写来源评价的归集状态
    eval_id = follow.get("来源评价ID")
    if eval_id:
        source_eval = _find_by_id("service_eval", int(eval_id))
        if source_eval:
            source_eval["回访状态"] = "已办结"
            source_eval["pending"] = False

    return {
        "ok": True,
        "message": "投诉已结清，处理凭据已保留",
        "follow_id": follow_id,
        "evidence": follow["结清凭据"],
        "entry": follow,
    }


def handover_clean_follow(follow_id: int, next_owner: str, note: str) -> dict[str, Any]:
    """结清失败后转交下一班：责任人变更、诉求保持在办，不丢失处理凭据。"""
    follow = _find_by_id("clean_follow", follow_id)
    if not follow:
        return {"ok": False, "message": f"清洁回访单 {follow_id} 不存在"}
    if follow.get("status") == "已办结":
        return {"ok": False, "message": "回访单已办结，不能转交"}

    new_owner = str(next_owner or "").strip()
    if not new_owner:
        return {"ok": False, "message": "请指定下一班责任人"}

    previous = str(follow.get("责任人", "")).strip()
    follow["责任人"] = new_owner
    follow["status"] = "已转交"
    follow["回访状态"] = "已转交"
    follow["pending"] = True
    follow["转交备注"] = f"{previous} → {new_owner}：{note or '结清失败，转交下一班'}"
    follow["备注说明"] = str(follow.get("备注说明", "")) + f" | 已转交 {new_owner}"

    # 补做单责任人同步给下一班，保持派工一致
    rework_id = follow.get("补做单ID")
    if rework_id:
        rework = _find_by_id("house_clean", int(rework_id))
        if rework:
            rework["负责人"] = new_owner

    return {
        "ok": True,
        "message": f"已转交给下一班责任人「{new_owner}」，诉求保持在办",
        "follow_id": follow_id,
        "previous_owner": previous,
        "new_owner": new_owner,
        "entry": follow,
    }


# ============================================================================
# 链 9：志愿者调配 → 上门探访 / 文娱活动
# ============================================================================

def assign_volunteer(volunteer_id: int, target_type: str,
                     target_id: int, schedule: str) -> dict[str, Any]:
    """将志愿者分派到上门探访或文娱活动。"""
    vol = _find_by_id("volunteer", volunteer_id)
    if not vol:
        return {"ok": False, "message": "志愿者不存在"}

    if target_type not in ("home_visit", "activity_org"):
        return {"ok": False, "message": f"不支持分派到 {target_type}，仅支持 home_visit 或 activity_org"}

    target = _find_by_id(target_type, target_id)
    if not target:
        return {"ok": False, "message": f"{target_type} {target_id} 不存在"}

    # 检查志愿者容量（最大同时承担 3 个任务）
    vol_name = vol.get("志愿者姓名", "")
    all_visits = [v for v in store.rows("home_visit") if v.get("关联志愿者ID") == volunteer_id]
    all_acts = [a for a in store.rows("activity_org") if a.get("关联志愿者ID") == volunteer_id]
    current_tasks = len(all_visits) + len(all_acts)
    max_tasks = 3

    if current_tasks >= max_tasks:
        return {
            "ok": False,
            "message": f"志愿者 {vol_name} 已承担 {current_tasks} 个任务，超过上限 {max_tasks}",
            "current_tasks": current_tasks,
            "max_tasks": max_tasks,
        }

    target["关联志愿者ID"] = volunteer_id
    target["志愿者"] = vol_name
    target["备注说明"] = str(target.get("备注说明", "")) + f" | 志愿者 {vol_name} 已分配"

    # 更新时间
    vol["累计时长"] = f"{vol.get('累计时长', 0)} + {schedule}"

    return {
        "ok": True,
        "message": f"志愿者 {vol_name} 已分派到 {target_type} {target_id}",
        "volunteer_id": volunteer_id,
        "target_id": target_id,
        "remaining_capacity": max_tasks - current_tasks - 1,
    }


# ============================================================================
# 链 10：辅具管理 → 老人档案
# ============================================================================

def assign_device_to_elder(device_id: int, elder_id: int,
                           rental_days: int | None = None) -> dict[str, Any]:
    """将辅具分配给老人，并跟踪租借状态。"""
    device = _find_by_id("device_mgr", device_id)
    elder = _find_by_id("elder", elder_id)
    if not device or not elder:
        return {"ok": False, "message": "辅具或老人档案不存在"}

    # 检查辅具是否已被占用
    current_status = str(device.get("租借状态", ""))
    if "已借出" in current_status or "使用中" in current_status:
        return {"ok": False, "message": f"辅具「{device.get('设备名称', '')}」已被占用"}

    elder_name = elder.get("姓名", "")
    device["使用对象"] = elder_name
    device["关联老人ID"] = elder_id
    device["租借状态"] = f"已借出" + (f"（{rental_days}天）" if rental_days else "")
    device["使用对象"] = elder_name

    return {
        "ok": True,
        "message": f"辅具「{device.get('设备名称', '')}」已分配给老人「{elder_name}」",
        "device_id": device_id,
        "elder_id": elder_id,
        "rental_days": rental_days,
    }


def return_device(device_id: int) -> dict[str, Any]:
    """辅具归还处理。"""
    device = _find_by_id("device_mgr", device_id)
    if not device:
        return {"ok": False, "message": "辅具不存在"}

    device["租借状态"] = "已归还"
    device["使用对象"] = "空置"
    return {"ok": True, "message": f"辅具已归还"}


# ============================================================================
# 链 11：心理关怀 → 健康档案
# ============================================================================

def record_mental_care_with_health(elder_id: int, assessment_tool: str,
                                    mood: str, intervention: str) -> dict[str, Any]:
    """记录心理关怀并将评估结果同步到健康档案。"""
    elder = _find_by_id("elder", elder_id)
    if not elder:
        return {"ok": False, "message": "老人档案不存在"}

    # 创建心理关怀记录
    rows = store.rows("mental_care")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    care = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": mood in ["焦虑", "抑郁", "孤寂"],
        "对象": elder.get("姓名", ""),
        "评估工具": assessment_tool,
        "主要情绪": mood,
        "干预方式": intervention,
        "登记编号": f"MENT-{new_id:04d}",
        "负责人": "健康管理师",
        "生效版本": "v1",
        "备注说明": f"关联老人 {elder_id}",
        "关联老人ID": elder_id,
    }
    rows.append(care)

    # 同步到健康档案
    elder_hfs = [
        h for h in store.rows("health_file")
        if h.get("关联老人ID") == elder_id
    ]
    for hf in elder_hfs:
        old_note = str(hf.get("备注说明", ""))
        hf["备注说明"] = f"{old_note} | 心理评估({assessment_tool})：{mood}，干预：{intervention}"

    return {
        "ok": True,
        "message": "已记录心理关怀并同步健康档案",
        "mental_care_id": new_id,
        "trigger_follow_up": mood in ["焦虑", "抑郁", "孤寂"],
    }


# ============================================================================
# 链 12：机构对接 → 照护计划
# ============================================================================

def agency_referral_to_care_plan(agency_link_id: int) -> dict[str, Any]:
    """机构对接转介记录生成照护计划。"""
    link = _find_by_id("agency_link", agency_link_id)
    if not link:
        return {"ok": False, "message": "机构对接记录不存在"}

    rows = store.rows("care_plan")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    plan = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "照护等级": "待评估（机构转介）",
        "服务项目": f"来自 {link.get('对接机构', '')} 的 {link.get('对接事项', '')}",
        "执行周期": "待定",
        "责任人": link.get("经办人员", ""),
        "登记编号": f"CARE-{new_id:04d}",
        "负责人": link.get("经办人员", ""),
        "生效版本": "v1",
        "备注说明": f"机构转介（{agency_link_id}）",
        "关联机构对接ID": agency_link_id,
    }
    rows.append(plan)
    return {
        "ok": True,
        "message": "已从机构对接生成照护计划",
        "care_plan_id": new_id,
        "entry": plan,
    }


# ============================================================================
# 链 13：经费使用 → 服务评价
# ============================================================================

def record_fund_with_eval(project: str, amount: float, date: str,
                          related_service_type: str | None = None,
                          related_service_id: int | None = None) -> dict[str, Any]:
    """登记经费支出，并关联到服务评价。"""
    rows = store.rows("fund_use")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    fund = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "支出项目": project,
        "金额": amount,
        "支出日期": date,
        "审批状态": "待审批",
        "登记编号": f"FUND-{new_id:04d}",
        "负责人": "社区管家",
        "生效版本": "v1",
        "备注说明": f"关联 {related_service_type} {related_service_id}" if related_service_type else "",
        "关联服务类型": related_service_type,
        "关联服务ID": related_service_id,
    }
    rows.append(fund)

    # 查找关联的服务评价
    eval_info = None
    if related_service_type and related_service_id:
        evals = [
            e for e in store.rows("service_eval")
            if e.get("关联服务类型") == related_service_type
            and e.get("关联服务ID") == related_service_id
        ]
        if evals:
            best_eval = max(evals, key=lambda e: int(str(e.get("评分", "0"))))
            eval_info = {
                "score": best_eval.get("评分"),
                "feedback": best_eval.get("反馈建议"),
                "eval_id": best_eval.get("id"),
            }

    return {
        "ok": True,
        "message": f"已登记经费支出 ¥{amount}",
        "fund_id": new_id,
        "evaluation_summary": eval_info,
    }


# ============================================================================
# 照护等级升级检测
# ============================================================================

def check_care_level_escalation(elder_id: int) -> dict[str, Any]:
    """综合健康档案和探访趋势，判断是否需要升级照护等级。"""
    # 获取关联的健康档案
    hfs = [
        h for h in store.rows("health_file")
        if h.get("关联老人ID") == elder_id
    ]

    # 获取该老人的探访记录
    visits = [
        v for v in store.rows("home_visit")
        if v.get("abnormal") and v.get("关联老人ID") == elder_id
    ]

    # 获取照护计划
    plans = [
        p for p in store.rows("care_plan")
        if str(p.get("备注说明", "")).find(str(elder_id)) >= 0
    ]

    reasons: list[str] = []
    escalate = False

    # 规则 1：健康档案中疾病超过 3 种
    for hf in hfs:
        disease = str(hf.get("基础疾病", ""))
        dc = len([d for d in disease.replace("、", ",").split(",") if d.strip() and "无" not in d])
        if dc > 3:
            reasons.append(f"基础疾病 {dc} 种超过阈值")
            escalate = True

    # 规则 2：最近 2 次探访均为异常
    if len(visits) >= 2:
        reasons.append("连续探访发现异常体征")
        escalate = True

    # 规则 3：紧急救助记录
    rescues = [
        r for r in store.rows("emer_rescue")
        if r.get("关联老人ID") == elder_id
    ]
    if rescues:
        reasons.append(f"近期有 {len(rescues)} 次紧急救助记录")
        escalate = True

    # 规则 4：心理状况异常
    mcs = [
        m for m in store.rows("mental_care")
        if m.get("关联老人ID") == elder_id and m.get("abnormal")
    ]
    if mcs:
        reasons.append("心理评估发现异常情绪")
        escalate = True

    return {
        "ok": True,
        "elder_id": elder_id,
        "needs_escalation": escalate,
        "reasons": reasons,
        "current_levels": [p.get("照护等级") for p in plans],
        "recommendation": "建议升级照护等级" if escalate else "当前照护等级合适",
    }


# ============================================================================
# 角色级业务入口
# ============================================================================

def community_manager_dashboard() -> dict[str, Any]:
    """社区管家看板：汇总分管模块概览。"""
    modules = ["elder", "care_plan", "emer_rescue", "volunteer",
               "activity_org", "family_notify", "service_eval",
               "agency_link", "fund_use"]
    summary = {}
    for m in modules:
        rows = store.rows(m)
        summary[m] = {
            "total": len(rows),
            "pending": sum(1 for r in rows if r.get("pending")),
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
        }
    return {
        "role": "社区管家",
        "modules": modules,
        "summary": summary,
        "alerts": _build_alerts(modules),
    }


def nurse_dashboard() -> dict[str, Any]:
    """护理员看板：汇总护理执行模块。"""
    modules = ["home_visit", "meal_deliver", "house_clean", "device_mgr"]
    summary = {}
    for m in modules:
        rows = store.rows(m)
        summary[m] = {
            "total": len(rows),
            "pending": sum(1 for r in rows if r.get("pending")),
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
        }
    return {
        "role": "护理员",
        "modules": modules,
        "summary": summary,
        "alerts": _build_alerts(modules),
    }


def health_manager_dashboard() -> dict[str, Any]:
    """健康管理师看板：汇总健康管理模块。"""
    modules = ["health_file", "medicine_rem", "rehab_train",
               "health_check", "mental_care"]
    summary = {}
    for m in modules:
        rows = store.rows(m)
        summary[m] = {
            "total": len(rows),
            "pending": sum(1 for r in rows if r.get("pending")),
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
        }
    return {
        "role": "健康管理师",
        "modules": modules,
        "summary": summary,
        "alerts": _build_alerts(modules),
    }


def _build_alerts(modules: list[str]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for m in modules:
        rows = store.rows(m)
        for r in rows:
            if r.get("abnormal"):
                alerts.append({
                    "module": m,
                    "id": r.get("id"),
                    "status": r.get("status"),
                    "pending": r.get("pending"),
                })
    return alerts[:10]