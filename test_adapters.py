"""最小统一成员接入层专项测试：全程离线替身，不联网、不读密钥。"""
import asyncio
import unittest

import adapters
from adapters import (
    Capabilities,
    EventClientAdapter,
    IsolationError,
    LocalMemberAdapter,
    MemberSpec,
    MeterMemberAdapter,
    Permissions,
    Pricing,
)
from engine import Council
from members import sample
from providers import D, G, P, Meter


class FakeAgentClient:
    """可编程假客户端，用于离线验证事件流、取消、迟到回复、重复事件与权限拒绝。"""

    def __init__(self, *, confirm_cancel=True, delay=0.0, disconnect=False,
                 duplicate_complete=False, late_after_cancel=False,
                 request_tools=(), text="假客户端建议"):
        self.confirm_cancel = confirm_cancel
        self.delay = delay
        self.disconnect = disconnect
        self.duplicate_complete = duplicate_complete
        self.late_after_cancel = late_after_cancel
        self.request_tools = list(request_tools)
        self.text = text
        self.opened = []
        self.closed = []
        self.calls = []
        self.cancel_calls = []
        self.rejected_permissions = []
        self._late_callbacks = []

    def open_session(self, session_id, meeting_id, spec):
        self.opened.append((session_id, meeting_id, spec.id))

    def close_session(self, session_id):
        self.closed.append(session_id)

    def reject_permission(self, session_id, turn_id, tool, reason):
        self.rejected_permissions.append((session_id, turn_id, tool, reason))

    async def cancel(self, session_id, turn_id):
        self.cancel_calls.append((session_id, turn_id))
        return self.confirm_cancel

    async def send(self, session_id, turn_id, ctx, on_event):
        self.calls.append((session_id, turn_id, ctx))
        self._late_callbacks.append(on_event)
        for tool in self.request_tools:
            on_event({"type": "permission_request", "tool": tool, "detail": "尝试调用" + tool})
        if self.delay:
            try:
                await asyncio.sleep(self.delay)
            except asyncio.CancelledError:
                if self.late_after_cancel:
                    # 模拟取消后远端仍迟到推送完成事件与用量
                    on_event({
                        "type": "completed",
                        "item": {"text": "取消后迟到的回复", "basis": "迟到", "gain": 3},
                        "usage": {"input": 500, "output": 500},
                    })
                raise
        if self.disconnect:
            on_event({"type": "disconnected", "reason": "远端连接断开"})
            return
        on_event({"type": "delta", "text": self.text[:4]})
        payload = {
            "type": "completed",
            "item": {
                "text": self.text,
                "basis": "依据来自独立分析",
                "doubt": "仍需验证边界",
                "action": "做最小对照试验",
                "gain": 2,
            },
            "usage": {"input": 100, "output": 80},
        }
        on_event(payload)
        if self.duplicate_complete:
            # 模拟底层重复推送相同完成事件与费用
            on_event(payload)


def make_agent_adapter(name, client, *, member_id=None, isolated=True,
                       cancellable=True, pricing=None, enabled=True):
    spec = MemberSpec(
        id=member_id or ("agent:" + name),
        name=name,
        model="fake-agent-v1",
        provider="mock-acp",
        client="agent-client",
        capabilities=Capabilities(
            isolated_session=isolated,
            streaming=True,
            cancellable=cancellable,
            reports_usage=True,
        ),
        pricing=pricing or Pricing(mode="unknown"),
        permissions=Permissions(),
        enabled=enabled,
    )
    return EventClientAdapter(spec, client)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def test_specs_distinguish_model_provider_client_and_session(self):
        meter = Meter((P, G, D), 500000, {P: "secret-a", G: "secret-b", D: "secret-c"})
        room = Council(dict.fromkeys((P, G, D)), meter=meter)
        specs = {s["name"]: s for s in room.member_specs()}
        self.assertEqual(specs[P]["provider"], "deepseek")
        self.assertEqual(specs[G]["provider"], "google")
        self.assertEqual(specs[D]["client"], "http-api")
        self.assertEqual(specs[P]["pricing"], "metered")
        self.assertFalse(any(specs[P]["permissions"].values()))
        self.assertNotIn("secret-", str(specs))

        local = LocalMemberAdapter("模拟甲", sample(0, 0.001))
        info = local.spec.public_info()
        self.assertEqual((info["provider"], info["client"], info["pricing"]),
                         ("local-demo", "local-fn", "free"))

    async def test_unified_members_join_without_changing_scheduler(self):
        client = FakeAgentClient(text="先做极简原型的独立验证")
        agent = make_agent_adapter("假客户端", client)
        local = LocalMemberAdapter("模拟甲", sample(0, 0.001))

        room = Council([local, agent], wait=0.001)
        room.command("start", text="收藏夹", pace="manual", limit=6)
        await room.task

        # 独立提交互不可见
        self.assertEqual(len(client.calls), 1)
        self.assertTrue(client.calls[0][2]["independent"])
        self.assertEqual(client.calls[0][2]["public"], [])
        self.assertEqual(len(room.report()["5 分钟"]), 2)

        # 点名、插话与秘书原话定位不退化
        room.command("input", sid=room.sid, version=1, name="假客户端", text="补充预算限制")
        await room.task
        self.assertEqual(client.calls[-1][2]["note"], "补充预算限制")
        self.assertIn("补充预算限制", room.markdown())
        room.command("end", sid=room.sid, version=1)

    async def test_fake_client_timeout_and_disconnect(self):
        slow_client = FakeAgentClient(delay=5.0, confirm_cancel=True)
        drop_client = FakeAgentClient(disconnect=True)
        slow = make_agent_adapter("超时成员", slow_client)
        drop = make_agent_adapter("断线成员", drop_client)

        room = Council([slow, drop], wait=0.001, timeout=0.04)
        room.command("start", text="测试异常", pace="manual", limit=6)
        await room.task

        self.assertIn("没有有效提交", room.reason)
        self.assertEqual(len(slow.ledger), 0)
        self.assertEqual(len(drop.ledger), 0)
        self.assertEqual(len(slow_client.cancel_calls), 1)

    async def test_cancel_distinguishes_confirmed_and_blocks_late_reply(self):
        # 1) 对方确认已取消，且随后推送迟到回复 -> 不入公开记录、不入账
        client_confirmed = FakeAgentClient(delay=5.0, confirm_cancel=True, late_after_cancel=True)
        confirmed_member = make_agent_adapter("可确认取消", client_confirmed, cancellable=True)
        # 2) 无法确认远端取消 -> 仅记录 cancel_requested，不记 cancel_confirmed
        client_unconfirmed = FakeAgentClient(delay=5.0, confirm_cancel=False, late_after_cancel=True)
        unconfirmed_member = make_agent_adapter("仅停派发", client_unconfirmed, cancellable=False)

        s1 = confirmed_member.open_session("m1")
        s2 = unconfirmed_member.open_session("m1")

        t1 = asyncio.create_task(confirmed_member.send(s1, {"independent": True}, turn_id="t1"))
        t2 = asyncio.create_task(unconfirmed_member.send(s2, {"independent": True}, turn_id="t2"))
        await asyncio.sleep(0.02)
        t1.cancel()
        t2.cancel()
        await asyncio.gather(t1, t2, return_exceptions=True)

        # 再人为补发一次迟到事件，验证仍然被彻底拦截
        client_confirmed._late_callbacks[0]({
            "type": "completed",
            "item": {"text": "二次迟到", "gain": 3},
            "usage": {"input": 100, "output": 100},
        })

        kinds1 = [e.kind for e in s1.events]
        kinds2 = [e.kind for e in s2.events]
        self.assertIn("cancel_requested", kinds1)
        self.assertIn("cancel_confirmed", kinds1)
        self.assertNotIn("completed", kinds1)
        self.assertEqual(len(confirmed_member.ledger), 0)

        self.assertIn("cancel_requested", kinds2)
        self.assertNotIn("cancel_confirmed", kinds2)
        self.assertNotIn("completed", kinds2)
        self.assertEqual(len(unconfirmed_member.ledger), 0)

    async def test_duplicate_events_do_not_double_charge(self):
        client = FakeAgentClient(duplicate_complete=True, text="只结算一次的建议")
        member = make_agent_adapter(
            "重复事件成员",
            client,
            pricing=Pricing(mode="metered", rates=(2, 8)),
        )
        session = member.open_session("m-dup")
        res = await member.send(session, {"independent": True}, turn_id="turn-1")
        self.assertIsNotNone(res.item)
        self.assertEqual(len(member.ledger), 1)
        self.assertEqual(member.ledger[0]["estimated"], 100 * 2 + 80 * 8)
        self.assertEqual(sum(e.kind == "completed" for e in session.events), 1)

    async def test_permission_request_denied_by_default(self):
        client = FakeAgentClient(
            request_tools=("files", "terminal", "network", "write"),
            text="请授予我写文件和执行终端命令的权限",
        )
        member = make_agent_adapter("越权测试", client)
        session = member.open_session("m-perm")
        res = await member.send(session, {"independent": True}, turn_id="turn-perm")

        self.assertIsNotNone(res.item)
        self.assertEqual(len(client.rejected_permissions), 4)
        self.assertEqual(sum(e.kind == "permission_denied" for e in session.events), 4)
        # 模型文本内容不得修改权限边界
        self.assertFalse(any(member.spec.public_info()["permissions"].values()))

    async def test_non_isolated_executor_is_disabled(self):
        bad_client = FakeAgentClient(text="串上下文回复")
        bad_member = make_agent_adapter("不隔离端", bad_client, isolated=False)
        good_client = FakeAgentClient(text="正常独立建议")
        good_member = make_agent_adapter("合规端", good_client, isolated=True)

        self.assertFalse(bad_member.spec.usable)
        with self.assertRaises(IsolationError):
            bad_member.open_session("m-iso")

        room = Council([bad_member, good_member], wait=0.001)
        room.command("start", text="检验隔离", pace="manual", limit=6)
        await room.task

        # 不支持隔离的执行端零派发、零上下文暴露
        self.assertEqual(len(bad_client.calls), 0)
        self.assertEqual(len(bad_client.opened), 0)
        self.assertIn("不隔离端", room.unavailable)
        self.assertEqual(len(good_client.calls), 1)
        self.assertIn("正常独立建议", room.markdown())

    async def test_cross_member_and_cross_meeting_session_isolation(self):
        c1 = FakeAgentClient(text="成员一观点")
        c2 = FakeAgentClient(text="成员二观点")
        m1 = make_agent_adapter("成员一", c1)
        m2 = make_agent_adapter("成员二", c2)

        room = Council([m1, m2], wait=0.001)
        room.command("start", text="第一场议题", pace="manual", limit=6)
        await room.task
        first_s1 = c1.opened[0][0]
        first_s2 = c2.opened[0][0]
        self.assertNotEqual(first_s1, first_s2)

        room.command("end", sid=room.sid, version=1)
        await asyncio.sleep(0.01)
        self.assertIn(first_s1, c1.closed)
        self.assertIn(first_s2, c2.closed)

        # 开启第二场新会议必须建立全新独立会话
        room.command("start", text="第二场议题", pace="manual", limit=6, sid=room.sid, version=1)
        await room.task
        second_s1 = c1.opened[-1][0]
        self.assertNotEqual(first_s1, second_s1)
        room.command("end", sid=room.sid, version=1)

    async def test_unknown_pricing_never_zero_and_no_paid_fallback(self):
        unknown = Pricing(mode="unknown")
        self.assertIsNone(unknown.estimate(100, 200))
        with self.assertRaises(ValueError):
            Pricing(mode="unknown", fallback_to_paid=True)

        client = FakeAgentClient(text="未知费用建议")
        member = make_agent_adapter("订阅端", client, pricing=unknown)
        session = member.open_session("m-price")
        res = await member.send(session, {"independent": True}, turn_id="t-price")
        self.assertIsNotNone(res.usage)
        self.assertIsNone(res.usage["estimated"])
        self.assertEqual(res.usage["pricing"], "unknown")

        # 确认秘书报告把 estimated=None 渲染为“费用未知”，不会当成 0 元或报错
        meter = Meter((D,), 100000, {})
        meter.tier = "economy"
        meter.ledger.append({"model": D, "reserved": 1000, "status": "完成", "estimated": None})
        room = Council({D: None}, meter=meter)
        room.phase = "已结束"
        md = room.markdown()
        self.assertIn("费用未知", md)

    async def test_limit_prevents_dispatch_to_agent(self):
        client = FakeAgentClient(text="不应被调用")
        member = make_agent_adapter("限额端", client)
        room = Council([member], wait=0.001)
        room.command("start", text="测试限额", pace="manual", limit=1)
        await room.task
        self.assertEqual(len(client.calls), 1)
        # 已达次数上限，后续操作不得再向客户端派发
        with self.assertRaises(ValueError):
            room.command("input", sid=room.sid, version=1, text="超限追问")
        self.assertEqual(len(client.calls), 1)


if __name__ == "__main__":
    unittest.main()
