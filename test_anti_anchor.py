"""反锚定与少数意见保留专项离线测试：全程替身，不联网、不读密钥。"""
import json
import unittest

import brainstorm
import providers
import scheduler
import server
import tiers
from engine import Council
from providers import D, P, Meter, Rejected

QUESTION = "AI 短剧值得做明星脸吗？"

OPINION_A = {
    "text": "值得做明星脸，高辨识度能直接拉高点击率。",
    "basis": "短剧前三秒靠吸睛决定完播，熟脸天然抓眼球。",
    "doubt": "肖像权边界怎么处理？",
    "action": "用原创类明星脸做两支十秒预告片测点击。",
    "gain": 2,
}
OPINION_B = {
    "text": "不建议押注明星脸，观众付费的核心动机是强剧情和爽点。",
    "basis": "热播短剧靠反转和情绪价值留人，单靠长相很难转化为充值。",
    "doubt": "去掉强剧情只靠脸，留存会不会掉一半？",
    "action": "拿同一剧本分别配普通脸和明星脸投小额测试看充值率。",
    "gain": 3,
}
OPINION_C = {
    "text": "可以做明星脸，但重点是先压低AI换脸和一致性的制作成本。",
    "basis": "只要单集生成成本降到可控区间，明星脸的拉新优势就更划算。",
    "doubt": "低成本模型会不会出现闪烁穿帮？",
    "action": "对比三套开源换脸流程的单集耗时和算力账单。",
    "gain": 2,
}
PARAPHRASE_A = {
    "text": "值得尝试明星脸，高辨识度熟脸能拉高短剧点击率。",
    "basis": "短剧开局靠熟脸抓人，能提升点击。",
    "doubt": "肖像权怎么规避？",
    "action": "先做两条明星脸预告片测点击率。",
    "gain": 2,
    "refs": [],
    "quotes": {},
}


class AntiAnchorTests(unittest.IsolatedAsyncioTestCase):
    def _build_star_face_room(self, order, storm=False):
        room = Council({n: None for n, _ in order}, wait=0.001, timeout=5)
        room.sid, room.version, room.question, room.topic = "starface", 1, QUESTION, QUESTION
        room.phase = "独立判断"
        for name, item in order[:2]:
            room.add(name, "观点", **dict(item))
        room.phase = "自由讨论"
        third = dict(order[2][1])
        if storm:
            third["stage"] = "组合新方案"
            third["parents"] = [1, 2]
        room.add(order[2][0], "观点", **third)
        return room

    def test_star_face_dissent_survives_all_modes_and_order_swaps(self):
        opinion_b_same_gain = dict(OPINION_B, gain=2)
        cases = [
            ("乙最高分常规模式", [("甲", OPINION_A), ("乙", OPINION_B), ("丙", OPINION_C)], False),
            ("乙最高分开启头脑风暴", [("甲", OPINION_A), ("乙", OPINION_B), ("丙", OPINION_C)], True),
            ("全员同分甲先乙后", [("甲", OPINION_A), ("乙", opinion_b_same_gain), ("丙", OPINION_C)], False),
            ("全员同分交换甲乙顺序", [("乙", opinion_b_same_gain), ("甲", OPINION_A), ("丙", OPINION_C)], False),
            ("全员同分交换顺序且头脑风暴", [("乙", opinion_b_same_gain), ("甲", OPINION_A), ("丙", OPINION_C)], True),
        ]
        for label, order, storm in cases:
            with self.subTest(case=label):
                room = self._build_star_face_room(order, storm=storm)
                short = room.report()["10 秒"]
                b_log = next(m for m in room.log if m["name"] == "乙")
                # 乙的质疑必须在 10 秒摘要里可见，且原话编号精准可追溯回乙。
                b_entries = [row for row in short if row[0] == b_log["id"] and "剧情" in row[2]]
                self.assertTrue(b_entries, f"{label} 中乙的质疑未出现在 10 秒摘要: {short}")
                # 摘要必须明确体现未共识的分歧，不能写成全员认同甲。
                self.assertTrue(any("未共识" in row[1] for row in short), f"{label} 未标注未共识: {short}")
                # 10 秒摘要里同时能看到支持方或优化方与质疑方，避免片面。
                involved_ids = {row[0] for row in short}
                self.assertGreaterEqual(len(involved_ids), 2, f"{label} 摘要只剩单一发言人: {short}")

    async def test_balanced_three_call_double_blind_and_quote_recalculation(self):
        # 1) 报价重算：balanced 首轮预留必须覆盖 Pro + Flash 并行开场，高于 economy 单模型预留。
        req_eco = dict(text=QUESTION, pair="deepseek", tier="economy", fen=50)
        req_bal = dict(text=QUESTION, pair="deepseek", tier="balanced", fen=50)
        _, _, eco_first = server.quote(req_eco)
        meter, _, bal_first = server.quote(req_bal)
        self.assertGreater(bal_first, eco_first)
        self.assertEqual(meter.opening(), (P, D))

        # 预算不足以覆盖双人首轮预留时，必须在报价阶段直接拦截。
        too_small_fen = max(1, (eco_first // 10000) + 1)
        if too_small_fen * 10000 < bal_first:
            with self.assertRaises(Rejected):
                server.quote(dict(req_bal, fen=too_small_fen))

        # 2) 实际运行：3 次调用 = Pro 与 Flash 独立并行盲答 + 1 次 Flash 匿名交叉质疑。
        calls = []

        def fake_transport(model, text, maximum, key):
            calls.append((model, text))
            idx = len(calls)
            payload = OPINION_A if idx == 1 else (OPINION_B if idx == 2 else OPINION_C)
            return json.dumps(payload, ensure_ascii=False), 120, 90, "完成"

        meter.keys = {P: "fake", D: "fake"}
        meter.transport = fake_transport
        room = Council(dict.fromkeys(meter.models), wait=0.001, meter=meter)
        room.command("start", text=QUESTION, pace="auto", limit=6, seconds=60)
        await room.task

        self.assertEqual([m for m, _ in calls], [P, D, D])
        self.assertEqual(room.calls, 3)
        self.assertEqual(room.phase, "等你继续")
        self.assertLessEqual(meter.reserved, meter.cap)
        # 首轮两位均看不到前文，真正双盲独立开场。
        self.assertNotIn('"前文":', calls[0][1])
        self.assertNotIn('"前文":', calls[1][1])
        # 第 3 次能看到前文且任务为匿名交叉质疑。
        self.assertIn('"前文":', calls[2][1])
        self.assertIn("匿名对照前述独立观点", calls[2][1])

    async def test_anonymous_review_hides_model_names_but_keeps_user_traceability(self):
        prompts = []

        def fake_transport(model, text, maximum, key):
            prompts.append((model, text))
            idx = len(prompts)
            payload = OPINION_A if idx == 1 else (OPINION_B if idx == 2 else OPINION_C)
            return json.dumps(payload, ensure_ascii=False), 100, 80, "完成"

        meter = Meter((P, D), 500000, {P: "fake", D: "fake"}, fake_transport)
        meter.tier = "balanced"
        room = Council(dict.fromkeys((P, D)), wait=0.001, meter=meter)
        room.command("start", text=QUESTION, pace="auto", storm=True, limit=6, seconds=60)
        await room.task

        # 送给第 3 次评审模型的上下文里，不得暴露真实模型名，只能看到中性匿名代号。
        third_prompt = prompts[2][1]
        self.assertNotIn(P, third_prompt)
        self.assertNotIn(D, third_prompt)
        self.assertIn("观点方 A", third_prompt)
        self.assertIn("观点方 B", third_prompt)

        # 但面向用户的公开记录、报告与 Markdown 仍完整保留真实模型名与原话编号。
        md = room.markdown()
        self.assertIn(P, md)
        self.assertIn(D, md)
        self.assertTrue(all(m["name"] in (P, D) for m in room.log if m["kind"] == "观点"))

    def test_anti_anchor_prompts_allow_dissent_and_silence(self):
        ind_ctx = dict(original=QUESTION, topic=QUESTION, independent=True, note="", materials=[], public=[])
        follow_ctx = dict(ind_ctx, independent=False, public=[{"id": 1, "name": "观点方 A", "text": OPINION_A["text"]}])

        # 独立开场不再预分配“设计/质疑”固定立场
        p_ind = tiers.prompt(P, ind_ctx, "deep")
        d_ind = tiers.prompt(D, ind_ctx, "deep")
        self.assertEqual(p_ind, d_ind)
        self.assertIn("不要预设必须支持或反对", p_ind)

        # 非独立阶段去掉“说明接续谁”，明确允许保持异议、改判依据、跳出前提或沉默
        bal_follow = tiers.prompt(D, follow_ctx, "balanced")
        self.assertNotIn("说明接续谁", bal_follow)
        for phrase in ("保持异议", "改判", "跳出", '{"gain":0}', "不要刻意唱反调"):
            self.assertIn(phrase, bal_follow)

        mix_follow = providers.prompt(D, follow_ctx)
        for phrase in ("保持异议", "改判依据", "跳出已有前提", '{"gain":0}'):
            self.assertIn(phrase, mix_follow)

    def test_paraphrased_echo_blocked_while_new_angle_survives(self):
        room = Council({})
        room.sid, room.version = "echo", 1
        room.add("甲", "观点", **dict(OPINION_A, refs=[], quotes={}))

        # 仅换说法附和同一前提的复读机应被拦截
        self.assertTrue(scheduler.repeated(room, PARAPHRASE_A))
        # 提出降成本新维度的丙、质疑剧情前提的乙应正常保留
        self.assertFalse(scheduler.repeated(room, dict(OPINION_C, refs=[], quotes={})))
        self.assertFalse(scheduler.repeated(room, dict(OPINION_B, refs=[], quotes={})))

    def test_no_lab_experiment_jargon_and_expanded_word_budget(self):
        ind_ctx = dict(original=QUESTION, topic=QUESTION, independent=True, note="", materials=[], public=[])
        follow_ctx = dict(
            ind_ctx,
            independent=False,
            public=[{"id": 1, "name": "观点方 A", "text": OPINION_A["text"]}],
            storm={"stage": "组合新方案", "ideas": [{"id": 1, "name": "观点方 A", "text": OPINION_A["text"]}]},
        )
        for tier_name, expected_len in (("economy", "500字"), ("balanced", "800字"), ("deep", "1200字")):
            text = tiers.prompt(D, follow_ctx, tier_name)
            self.assertIn(expected_len, text)
            for toxic in ("对照实验", "控制变量", "通过门槛"):
                self.assertNotIn(toxic, text)
            self.assertIn("主持人否决的方向立刻放弃", text)
            self.assertIn("禁止编造找陌生人", text)

        storm_hint = brainstorm.instruction(follow_ctx["storm"])
        self.assertIn("主持人否决的路线立刻放弃", storm_hint)
        self.assertIn("禁止编造找陌生人", storm_hint)

    async def test_host_veto_persists_across_rounds_and_breaks_storm_chain(self):
        prompts = []
        veto_text = "你们不觉得现在找人猜做调研太傻逼了吗"

        def fake_transport(model, text, maximum, key):
            prompts.append((model, text))
            idx = len(prompts)
            replies = [
                dict(OPINION_A, text="先做三张卡片找十个陌生人猜下一句。"),
                dict(OPINION_B, text="用卡片问十个陌生人测反转效果。"),
                dict(OPINION_C, text="不搞线下调研，直接发一条30秒AI短剧样片到公开平台看完播率。"),
                dict(OPINION_B, text="先拆解三个爆款短剧的十秒钩子结构，再用AI把你的脑洞扩成三集大纲。"),
                dict(OPINION_C, text="同时对比个人自媒体流量分成和接单变现两条路径，先算清时间成本。"),
            ]
            payload = replies[min(idx - 1, len(replies) - 1)]
            return json.dumps(payload, ensure_ascii=False), 120, 100, "完成"

        meter = Meter((P, D), 500000, {P: "fake", D: "fake"}, fake_transport)
        meter.tier = "balanced"
        room = Council(dict.fromkeys((P, D)), wait=0.001, meter=meter)
        room.command("start", text="ai短剧有做的前途吗，我不会写大纲只有一个初步脑洞", pace="manual", storm=True, limit=10, seconds=60)
        await room.task

        # 记录纠偏前两条旧观点的编号
        old_point_ids = {m["id"] for m in room.log if m["kind"] == "观点"}
        self.assertEqual(len(old_point_ids), 2)

        # 主持人插话强烈否决“找人调研”
        room.command("input", sid=room.sid, version=1, text=veto_text)
        await room.task
        # 再继续两轮，验证即使 note 已空，硬约束仍持续保留且不再引用纠偏前旧观点
        room.command("next", sid=room.sid, version=1, rounds=2)
        await room.task

        self.assertEqual(len(prompts), 5)
        for round_idx in (2, 3, 4):
            raw_json = prompts[round_idx][1].split("\n", 1)[1]
            data = json.loads(raw_json)
            self.assertIn(veto_text, data.get("主持人硬约束", []), f"第 {round_idx + 1} 次调用丢失主持人硬约束")
            ref_ids = set(data.get("重点参考编号", []))
            self.assertTrue(ref_ids.isdisjoint(old_point_ids), f"第 {round_idx + 1} 次调用仍在接龙被否决的旧观点: {ref_ids}")
        # 纠偏当轮应直接断链（无重点参考编号）
        veto_round_data = json.loads(prompts[2][1].split("\n", 1)[1])
        self.assertNotIn("重点参考编号", veto_round_data)

    async def test_normal_host_input_persists_without_breaking_storm(self):
        seen = []

        def member(name):
            async def reply(ctx):
                seen.append(ctx)
                return dict(text=f"{name}的新落地建议{len(seen)}", basis="现实可行", action="立刻执行", gain=2)
            return reply

        room = Council({n: member(n) for n in ("甲", "乙")}, wait=0.001)
        room.command("start", text="测试", pace="manual", storm=True, limit=8)
        await room.task
        room.command("input", sid=room.sid, version=1, text="我只做个人自用")
        await room.task
        room.command("next", sid=room.sid, version=1, rounds=1)
        await room.task

        self.assertIn("storm", seen[-2])
        self.assertEqual(seen[-2].get("constraints"), ["我只做个人自用"])
        self.assertEqual(seen[-1].get("constraints"), ["我只做个人自用"])


if __name__ == "__main__":
    unittest.main()
