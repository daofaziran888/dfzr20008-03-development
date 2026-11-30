"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.elder import ElderService
from app.services.health_file import HealthFileService
from app.services.care_plan import CarePlanService
from app.services.home_visit import HomeVisitService
from app.services.meal_deliver import MealDeliverService
from app.services.house_clean import HouseCleanService
from app.services.medicine_rem import MedicineRemService
from app.services.rehab_train import RehabTrainService
from app.services.health_check import HealthCheckService
from app.services.emer_rescue import EmerRescueService
from app.services.volunteer import VolunteerService
from app.services.activity_org import ActivityOrgService
from app.services.device_mgr import DeviceMgrService
from app.services.mental_care import MentalCareService
from app.services.family_notify import FamilyNotifyService
from app.services.service_eval import ServiceEvalService
from app.services.clean_follow import CleanFollowService
from app.services.agency_link import AgencyLinkService
from app.services.fund_use import FundUseService

SERVICES: dict[str, BaseModuleService] = {
    "elder": ElderService(),
    "health_file": HealthFileService(),
    "care_plan": CarePlanService(),
    "home_visit": HomeVisitService(),
    "meal_deliver": MealDeliverService(),
    "house_clean": HouseCleanService(),
    "medicine_rem": MedicineRemService(),
    "rehab_train": RehabTrainService(),
    "health_check": HealthCheckService(),
    "emer_rescue": EmerRescueService(),
    "volunteer": VolunteerService(),
    "activity_org": ActivityOrgService(),
    "device_mgr": DeviceMgrService(),
    "mental_care": MentalCareService(),
    "family_notify": FamilyNotifyService(),
    "service_eval": ServiceEvalService(),
    "clean_follow": CleanFollowService(),
    "agency_link": AgencyLinkService(),
    "fund_use": FundUseService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
