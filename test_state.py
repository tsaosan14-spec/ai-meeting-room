"""离线验证中断恢复、会话冲突和摘要可见性。"""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from engine import Council
from providers import Meter, D, P, Rejected
from test_live import answer
import server
import storage


class StateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.data = {}
        def write(folder, data):
            self.data = json.loads(json.dumps(data))
        self.enterContext(patch.object(storage, "save_progress", write))
        self.enterContext(patch.object(storage, "load_progress", lambda folder: deepcopy(self.data)))
        self.enterContext(patch.object(storage, "save_report", return_value="已归档"))

    def start(self, members, meter=None, limit=9):
        room = Council(members, Path("reports"), wait=5, meter=meter)
        room.persist = True
        room.command("start", text="收藏", limit=limit)
        return room

    async def stop(self, room):
        room.task.cancel()
        await asyncio.gather(room.task, return_exceptions=True)

    async def test_secret_and_blind_answer_not_saved(self):
        async def fast(ctx):
            return dict(text="保密回答")
        async def slow(ctx):
            await asyncio.sleep(30)
        room = self.start({"甲":fast,"乙":slow})
        await asyncio.sleep(.03)
        room.command("pause", sid=room.sid, version=1)
        self.assertNotIn("保密回答", str(self.data))
        await self.stop(room)
        restored = server.recover(Path("reports"))
        self.assertTrue(restored.state()["paused"])
        self.assertIsNone(restored.task)
        self.assertEqual(restored.calls, 2)
        with self.assertRaises(Rejected):
            restored.command("resume", sid=room.sid, version=1)

    async def test_no_new_charges_until_approved(self):
        meter = Meter((P,D), 700000, {P:"模拟凭据", D:"模拟凭据"}, answer)
        room = self.start(dict.fromkeys((P,D)), meter)
        async with asyncio.timeout(3):
            while room.phase == "独立判断":
                await asyncio.sleep(.01)
        room.command("input", sid=room.sid, version=1, text="还缺什么", name=D)
        await self.stop(room)
        self.assertNotIn("模拟凭据", str(self.data))
        restored = server.recover(Path("reports"))
        self.assertTrue(restored.recovering)
        self.assertEqual(restored.meter.reserved, meter.reserved)
        self.assertEqual(restored.pending, [[D, "还缺什么"]])
        self.assertFalse(restored.meter.keys)
        restored.wait = .001
        restored.meter.transport = answer
        with patch.object(server, "room", restored), patch.object(server, "credentials", return_value={P:"模拟",D:"模拟"}) as keys:
            req = dict(op="recover", sid=room.sid, version=1, revision=restored.revision)
            with self.assertRaises(Rejected):
                await server.dispatch(req)
            keys.assert_not_called()
            await server.dispatch(dict(req, confirm=True))
            with self.assertRaises(Rejected):
                await server.dispatch(dict(req, confirm=True))
            keys.assert_called_once()
            await restored.task
        self.assertEqual(len(restored.report()["5 分钟"]), 2)
        self.assertIn("还缺什么", restored.markdown())
        self.assertFalse(self.data)

    async def test_conflicting_commands(self):
        room = self.start({"甲":None})
        with patch.object(server, "room", room):
            req = dict(op="input", sid=room.sid, version=1, revision=room.revision, text="只发一次")
            await server.dispatch(req)
            with self.assertRaises(Rejected):
                await server.dispatch(req)
            self.assertEqual(len(room.pending), 1)
        await self.stop(room)

    async def test_invalid_checkpoint(self):
        with patch.object(storage, "load_progress", side_effect=ValueError):
            room = server.recover(Path("reports"))
        self.assertTrue(room.warning)
        self.assertFalse(room.active)

    async def test_failed_checkpoint_is_visible(self):
        with patch.object(storage, "save_progress", side_effect=OSError):
            room = self.start({"甲":None})
            self.assertIn("保存失败", room.state()["warning"])
            await self.stop(room)

    async def test_simple_summary(self):
        room = Council({})
        room.add("甲","观点","先试一天",basis="可以少花钱",action="找一位朋友试用",
                 doubt="有人愿意用吗？",gain=3,change="")
        short = room.report()["10 秒"]
        self.assertEqual([r[1] for r in short], ["先看这个建议","为什么","还没弄清楚","下一步可以试试"])
        self.assertIn("## 看重点", room.markdown())
        self.assertNotIn("## 10 秒", room.markdown())

    async def test_restore_waiting_does_not_spend(self):
        async def answer_now(ctx):
            return dict(text="试一下")
        room = Council({"甲":answer_now}, Path("reports"))
        room.persist = True
        room.command("start", text="恢复", pace="manual")
        await room.task
        restored = server.recover(Path("reports"))
        restored.restart({})
        self.assertEqual(restored.phase, "等你继续")
        self.assertIsNone(restored.task)
        self.assertEqual(restored.calls, 1)
        restored.command("end", sid=restored.sid, version=1)

    async def test_restore_brainstorm(self):
        async def reply(ctx):
            return dict(text="原想法" if ctx["independent"] else "完全不同的新思路")
        c = Council({"甲":reply}, Path("reports"))
        c.persist = True
        c.command("start", text="测试", pace="manual", storm=True)
        await c.task
        c.command("next",sid=c.sid,version=1)
        await c.task
        restored = server.recover(Path("reports"))
        self.assertTrue(restored.storm)
        self.assertEqual(restored.state()["nextIdea"], "挑战假设")
        self.assertEqual(restored.calls, 2)
        self.assertIsNone(restored.task)
