"""复核及授权回归，所有调用均使用本地替身。"""
import json
import unittest

import server
from engine import Council
from providers import D, G, P, Meter, Rejected, materials
from review import parse_review
from test_live import answer


def check(i):
    return dict(id=i, verdict="部分支持", refs=["E1"], why="范围不同", next="核实适用范围")


class ReviewTests(unittest.TestCase):
    def parse(self, *items):
        return parse_review(json.dumps(dict(checks=items)),
                            dict(claims=[dict(id=1)], materials=[dict(id="E1")]))

    def test_invented_reference(self):
        for refs in ([], ["E1", "E2"], "E1"):
            item = self.parse(dict(check(1), refs=refs))["checks"][0]
            self.assertEqual(item["verdict"], "证据不足")
            self.assertFalse(item["refs"])

    def test_exact_coverage(self):
        for items in ([], [check(2)], [check(True)], [check(1), check(1)],
                      [dict(check(1), verdict="同意")], [dict(check(1), why=" ")]):
            with self.assertRaises(ValueError):
                self.parse(*items)

    def test_signed_options(self):
        req = dict(text="测试", pair="mixed", fen=100, limit=2)
        meter, _, _ = server.quote(req)
        self.assertFalse(meter.fallback or meter.audit)
        for option in ("fallback", "audit"):
            self.assertNotEqual(server.signature(req, 10),
                                server.signature(dict(req, **{option: True}), 10))
        with self.assertRaises(Rejected):
            server.quote(dict(req, audit=True))


class ReplacementTests(unittest.IsolatedAsyncioTestCase):
    async def discuss(self, fallback=True, audit=True, source="示例材料", limit=6, invalid=False):
        self.sent = []

        def transport(model, text, *args):
            ctx = json.loads(text.split("\n", 1)[1])
            self.sent.append((model, ctx))
            if model == G:
                return "", 0, 0, "HTTP 400 地区限制"
            if "claims" in ctx:
                checks = [] if invalid else [check(c["id"]) for c in ctx["claims"]]
                return json.dumps(dict(checks=checks)), 30, 20, "完成"
            return answer(model, text, *args)

        meter = Meter((G, D), 1000000, dict.fromkeys((G, D, P), "模拟"), transport)
        meter.audit, meter.fallback = audit, fallback
        room = Council(dict.fromkeys((G, D)), wait=.001, meter=meter, evidence=materials(source))
        room.command("start", text="独立分析", limit=limit)
        await room.task
        self.assertLessEqual(meter.reserved, meter.cap)
        self.assertEqual(room.calls, len(self.sent))
        self.assertFalse(meter.keys)
        return room

    async def test_replacement_has_no_peek(self):
        room = await self.discuss()
        self.assertEqual(list(room.members), [P, D])
        model, ctx = self.sent[2]
        self.assertEqual(model, P)
        self.assertTrue(ctx["independent"])
        self.assertFalse(ctx["public"])
        self.assertEqual(self.sent[3][0], D)
        ids = {c["id"] for c in self.sent[3][1]["claims"]}
        self.assertEqual(len(ids), 2)
        self.assertEqual(ids, {m["claim"] for m in room.log if m["kind"] == "复核"})
        self.assertIn("部分支持", room.markdown())

    async def test_no_permission(self):
        room = await self.discuss(fallback=False)
        self.assertEqual(room.calls, 2)
        self.assertIn("不足", room.reason)

    async def test_limit_prevents_audit(self):
        room = await self.discuss(limit=3)
        self.assertEqual(room.calls, 3)
        self.assertIn("跳过证据复核", room.markdown())

    async def test_no_unrequested_review(self):
        for opts in (dict(source=""), dict(audit=False)):
            await self.discuss(**opts)
            self.assertFalse(any("claims" in ctx for _, ctx in self.sent))

    async def test_invalid_review(self):
        room = await self.discuss(invalid=True)
        self.assertIn("保留待核查", room.markdown())
        self.assertFalse(any(m["kind"] == "复核" for m in room.log))
