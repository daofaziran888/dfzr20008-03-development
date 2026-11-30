"""清洁回访（clean_follow）业务链路测试。

覆盖场景：
- 居家清洁低分评价受理为清洁回访单，且每条低分评价只能归入一次有效回访；
- 同一户两张清洁单的重复投诉各自建单、来源可查，其他户同名项目互不影响；
- 仅该户回访责任人可受理/结清；
- 旧低分建议仅凭原清洁单编号转入回访并原样查看原评价；
- 清洁排班依据回访单发起补做，同一未办结诉求重交不生成重复上门单；
- 结清时校验处理凭据，未结项目结清失败并可转交下一班。
"""
from __future__ import annotations


class TestAcceptCleanFollow:
    """低分评价受理规则。"""

    def test_accept_low_score_eval_creates_follow(self, client, seed_store):
        resp = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["follow_id"] > 0
        # 老人 2 王秀英的回访责任人是李管家
        assert data["owner"] == "李管家"

        follow = client.get(f"/api/clean_follow/{data['follow_id']}").json()
        assert follow["关联老人ID"] == 2
        assert follow["来源类型"] == "服务评价"
        assert follow["来源评价ID"] == 6
        assert follow["原清洁单编号"] == "HOUS-0006"
        assert follow["原评价评分"] == "2"
        # 原评价原样留存
        assert "厨房油污" in follow["原评价建议"]

    def test_each_low_score_eval_only_one_valid_follow(self, client, seed_store):
        first = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        assert first["ok"] is True
        # 同一条低分评价再次受理必须被拒绝
        second = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        assert second["ok"] is False
        assert "已存在在办" in second["message"]

    def test_high_score_eval_cannot_accept(self, client, seed_store):
        # 评价 4 为 5 分居家清洁，不属于低分
        resp = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 4, "operator": "李管家"}).json()
        assert resp["ok"] is False
        assert "低分" in resp["message"]

    def test_non_clean_eval_cannot_accept(self, client, seed_store):
        # 评价 2 是助餐配送低分，不能走清洁回访
        resp = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 2, "operator": "李管家"}).json()
        assert resp["ok"] is False
        assert "居家清洁" in resp["message"]

    def test_only_household_owner_can_accept(self, client, seed_store):
        # 老人 2 责任人是李管家，赵管家无权受理
        resp = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "赵管家"}).json()
        assert resp["ok"] is False
        assert "无权受理" in resp["message"]

    def test_other_household_same_item_not_affected(self, client, seed_store):
        """另一户同名项目“全屋清洁”的低分评价独立受理，不与本户串单。"""
        # 老人 2（李管家）受理 eval 6
        f1 = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        assert f1["ok"] is True
        # 老人 8（李管家）同名项目 eval 8，独立成单，且来源清洁单不同
        f2 = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 8, "operator": "李管家"}).json()
        assert f2["ok"] is True
        assert f2["follow_id"] != f1["follow_id"]
        follow2 = client.get(f"/api/clean_follow/{f2['follow_id']}").json()
        assert follow2["关联老人ID"] == 8
        assert follow2["原清洁单编号"] == "HOUS-0004"
        # 两张单各自保留可查来源，互不标记为同户重复投诉
        assert "重复投诉" not in follow2["备注说明"]


class TestRepeatedComplaint:
    """同一户两张清洁单、同一项目的重复投诉。"""

    def test_second_complaint_marked_repeated_but_separate_source(self, client, seed_store):
        f1 = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        f2 = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 7, "operator": "李管家"}).json()
        assert f1["ok"] is True and f2["ok"] is True
        assert f1["follow_id"] != f2["follow_id"]
        # 第二次被识别为重复投诉（同户同项目），但仍独立建单
        assert f2["repeated_complaint"] is True
        assert f1["repeated_complaint"] is False

        # 两张回访单分别指向两个订单的清洁单，来源都可查
        follow1 = client.get(f"/api/clean_follow/{f1['follow_id']}").json()
        follow2 = client.get(f"/api/clean_follow/{f2['follow_id']}").json()
        assert follow1["原清洁单编号"] == "HOUS-0006"
        assert follow2["原清洁单编号"] == "HOUS-0007"
        assert follow1["来源评价ID"] == 6
        assert follow2["来源评价ID"] == 7


class TestLegacyCleanTransfer:
    """旧低分建议凭原清洁单编号转入回访。"""

    def test_transfer_legacy_by_clean_code(self, client, seed_store):
        resp = client.post("/api/business/clean-follow/transfer-legacy", params={
            "clean_code": "HOUS-0002", "operator": "李管家"}).json()
        assert resp["ok"] is True
        follow_id = resp["follow_id"]
        follow = client.get(f"/api/clean_follow/{follow_id}").json()
        assert follow["来源类型"] == "旧清洁单"
        assert follow["来源评价ID"] is None
        assert follow["原清洁单编号"] == "HOUS-0002"
        # 原评价/建议原样留存
        assert follow["原评价建议"]

    def test_legacy_duplicate_transfer_rejected(self, client, seed_store):
        first = client.post("/api/business/clean-follow/transfer-legacy", params={
            "clean_code": "HOUS-0002", "operator": "李管家"}).json()
        assert first["ok"] is True
        second = client.post("/api/business/clean-follow/transfer-legacy", params={
            "clean_code": "HOUS-0002", "operator": "李管家"}).json()
        assert second["ok"] is False

    def test_legacy_unknown_code_rejected(self, client, seed_store):
        resp = client.post("/api/business/clean-follow/transfer-legacy", params={
            "clean_code": "HOUS-9999", "operator": "李管家"}).json()
        assert resp["ok"] is False

    def test_view_follow_source_keeps_original_eval(self, client, seed_store):
        accept = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        resp = client.get(f"/api/business/clean-follow/{accept['follow_id']}/source").json()
        assert resp["ok"] is True
        assert resp["source_type"] == "服务评价"
        assert resp["original_eval"]["评分"] == "2"
        assert "厨房油污" in resp["original_eval"]["反馈建议"]
        assert resp["original_clean"]["登记编号"] == "HOUS-0006"
        assert resp["snapshot"]["原清洁单编号"] == "HOUS-0006"


class TestReworkAndClose:
    """补做派单、防重复上门单、完工与结清。"""

    def _accept(self, client, eval_id=6, operator="李管家"):
        return client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": eval_id, "operator": operator}).json()

    def test_schedule_rework_creates_door_order(self, client, seed_store):
        accept = self._accept(client)
        resp = client.post(f"/api/business/clean-follow/{accept['follow_id']}/rework",
                           params={"operator": "李管家"}).json()
        assert resp["ok"] is True
        assert resp["reused"] is False
        rework_id = resp["rework_id"]

        rework = client.get(f"/api/house_clean/{rework_id}").json()
        assert rework["补做标记"] == "回访补做"
        assert rework["关联回访单ID"] == accept["follow_id"]
        # 责任人由回访单核准确认
        assert rework["负责人"] == "李管家"

        follow = client.get(f"/api/clean_follow/{accept['follow_id']}").json()
        assert follow["status"] == "补做中"
        assert follow["补做单ID"] == rework_id

    def test_resubmit_open_request_does_not_duplicate_door_order(self, client, seed_store):
        accept = self._accept(client)
        first = client.post(f"/api/business/clean-follow/{accept['follow_id']}/rework",
                            params={"operator": "李管家"}).json()
        # 同一未办结诉求重交
        second = client.post(f"/api/business/clean-follow/{accept['follow_id']}/rework",
                             params={"operator": "李管家"}).json()
        assert second["ok"] is True
        assert second["reused"] is True
        assert second["rework_id"] == first["rework_id"]
        # 没有新增补做单
        listed = client.get("/api/house_clean?size=200").json()
        rework_count = sum(
            1 for r in listed["items"]
            if r.get("补做标记") == "回访补做"
            and r.get("关联回访单ID") == accept["follow_id"]
        )
        assert rework_count == 1

    def test_close_fails_before_rework(self, client, seed_store):
        accept = self._accept(client)
        resp = client.post(f"/api/business/clean-follow/{accept['follow_id']}/close",
                           params={"operator": "李管家"}).json()
        assert resp["ok"] is False
        assert resp["can_handover"] is True
        assert "未结项目" in resp["message"]

    def test_close_fails_when_rework_not_completed(self, client, seed_store):
        accept = self._accept(client)
        client.post(f"/api/business/clean-follow/{accept['follow_id']}/rework",
                    params={"operator": "李管家"})
        resp = client.post(f"/api/business/clean-follow/{accept['follow_id']}/close",
                           params={"operator": "李管家"}).json()
        assert resp["ok"] is False
        assert "尚未完工" in resp["message"]

    def test_only_owner_can_close(self, client, seed_store):
        accept = self._accept(client)
        client.post(f"/api/business/clean-follow/{accept['follow_id']}/rework",
                    params={"operator": "李管家"})
        resp = client.post(f"/api/business/clean-follow/{accept['follow_id']}/close",
                           params={"operator": "赵管家"}).json()
        assert resp["ok"] is False
        assert "无权结清" in resp["message"]

    def test_full_flow_complete_then_close_keeps_evidence(self, client, seed_store):
        accept = self._accept(client)
        follow_id = accept["follow_id"]
        rework = client.post(f"/api/business/clean-follow/{follow_id}/rework",
                             params={"operator": "李管家"}).json()
        # 完工登记，留下处理凭据
        done = client.post(
            f"/api/business/clean-follow/rework/{rework['rework_id']}/complete").json()
        assert done["ok"] is True

        closed = client.post(f"/api/business/clean-follow/{follow_id}/close",
                             params={"operator": "李管家"}).json()
        assert closed["ok"] is True
        assert "凭据" in closed["evidence"]

        follow = client.get(f"/api/clean_follow/{follow_id}").json()
        assert follow["status"] == "已办结"
        assert follow["pending"] is False
        # 前序处理凭据仍保留
        assert follow["补做单ID"] == rework["rework_id"]
        assert follow["原清洁单编号"] == "HOUS-0006"

        # 办结后该评价已被有效归集，不能再受理
        re_accept = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        assert re_accept["ok"] is False

        # 已办结不能再发起补做
        again = client.post(f"/api/business/clean-follow/{follow_id}/rework",
                            params={"operator": "李管家"}).json()
        assert again["ok"] is False


class TestHandover:
    """结清失败后转交下一班。"""

    def test_handover_keeps_request_open_and_reassigns(self, client, seed_store):
        accept = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        follow_id = accept["follow_id"]
        rework = client.post(f"/api/business/clean-follow/{follow_id}/rework",
                             params={"operator": "李管家"}).json()

        # 补做未完工 → 结清失败
        failed = client.post(f"/api/business/clean-follow/{follow_id}/close",
                             params={"operator": "李管家"}).json()
        assert failed["ok"] is False

        # 转交下一班
        handover = client.post(f"/api/business/clean-follow/{follow_id}/handover", params={
            "next_owner": "赵管家", "note": "本周仍有厨房油污未处理完"}).json()
        assert handover["ok"] is True
        assert handover["new_owner"] == "赵管家"

        follow = client.get(f"/api/clean_follow/{follow_id}").json()
        assert follow["status"] == "已转交"
        assert follow["责任人"] == "赵管家"
        assert follow["pending"] is True
        assert "厨房油污" in follow["转交备注"]
        # 处理凭据（补做单关联）保留
        assert follow["补做单ID"] == rework["rework_id"]

        # 补做单责任人同步给下一班
        rework_row = client.get(f"/api/house_clean/{rework['rework_id']}").json()
        assert rework_row["负责人"] == "赵管家"

        # 下一班责任人可以继续结清（完工后）
        client.post(
            f"/api/business/clean-follow/rework/{rework['rework_id']}/complete")
        closed = client.post(f"/api/business/clean-follow/{follow_id}/close",
                             params={"operator": "赵管家"}).json()
        assert closed["ok"] is True

    def test_closed_follow_cannot_handover(self, client, seed_store):
        accept = client.post("/api/business/clean-follow/accept-eval", params={
            "eval_id": 6, "operator": "李管家"}).json()
        follow_id = accept["follow_id"]
        rework = client.post(f"/api/business/clean-follow/{follow_id}/rework",
                             params={"operator": "李管家"}).json()
        client.post(f"/api/business/clean-follow/rework/{rework['rework_id']}/complete")
        client.post(f"/api/business/clean-follow/{follow_id}/close",
                    params={"operator": "李管家"})
        resp = client.post(f"/api/business/clean-follow/{follow_id}/handover", params={
            "next_owner": "赵管家", "note": "x"}).json()
        assert resp["ok"] is False
