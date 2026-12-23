import asyncio
import unittest
from engine import Council
from members import sample


class Checks(unittest.IsolatedAsyncioTestCase):
    def begin(self,members,**settings):
        self.c=Council(members,wait=.01,**settings)
        self.c.command("start",text="收藏夹")
        return self.c

    def act(self,op,**kw):
        return self.c.command(op,sid=self.c.sid,version=self.c.version,**kw)

    async def test_blind_pause(self):
        delayed=asyncio.Event()
        contexts=[]
        async def quick(ctx):
            contexts.append(ctx)
            return dict(text="未公开判断")
        async def slow(ctx):
            await delayed.wait()
            return await quick(ctx)
        c=self.begin({"甲":quick,"乙":slow})
        await asyncio.sleep(.03)
        self.assertEqual(c.ready,["甲"])
        self.assertNotIn("未公开判断",str(c.state())+c.markdown())
        self.act("pause")
        delayed.set()
        await asyncio.sleep(.03)
        self.assertNotIn("未公开判断",c.markdown())
        self.act("resume")
        await c.task
        self.assertTrue(all(not ctx["public"] for ctx in contexts if ctx["independent"]))
        self.assertEqual(len(c.report()["5 分钟"]),2)

    async def test_redirect(self):
        async def late(ctx):
            if ctx["topic"]=="收藏夹":
                await asyncio.sleep(5)
                return dict(text="旧回复")
            return dict(text="新结论")
        c=self.begin({"甲":late})
        await asyncio.sleep(.02)
        self.act("turn",text="新问题")
        await c.task
        self.assertNotIn("旧回复",c.markdown())
        self.assertEqual(c.version,2)
        self.assertIn("新结论",c.markdown())

    async def test_nominate_and_stop(self):
        c=self.begin({str(i):sample(i,.001) for i in range(3)})
        self.act("input",name="2",text="验证一下")
        await c.task
        self.assertIn("验证一下",c.markdown())
        self.assertEqual(c.log[6]["name"],"2")
        self.assertLessEqual(c.calls,c.limit)
        self.assertIn("保留分歧",c.reason)

    async def test_timeout(self):
        async def slow(ctx):
            await asyncio.sleep(5)
        c=self.begin({"慢":slow,"快":sample(0,.001)},timeout=.03)
        await c.task
        self.assertIn("缺席",c.markdown())

    async def test_budget(self):
        c=Council({str(i):sample(i,.001) for i in range(3)})
        c.command("start",text="收藏",limit=3)
        await c.task
        self.assertEqual(c.calls,3)
        self.assertIn("上限",c.reason)

    async def test_end(self):
        c=self.begin({"甲":sample(0)})
        self.act("end",text="决定先等待")
        await asyncio.sleep(.02)
        self.assertFalse(c.active)
        self.assertIn("决定先等待",c.markdown())
        self.assertFalse(c.report()["5 分钟"])

    async def test_reassess(self):
        c=self.begin({"甲":sample(0,.001)})
        while c.phase=="独立判断":
            await asyncio.sleep(.001)
        self.act("turn",text="其他方向")
        await c.task
        self.assertIn("判断变化",c.markdown())
        self.assertIn("收藏夹",c.markdown())


class ManualTests(unittest.IsolatedAsyncioTestCase):
    async def begin(self, pace="manual", limit=12):
        self.seen = []
        def member(n):
            async def reply(ctx):
                self.seen.append((n,ctx["note"]))
                if ctx["independent"] or ctx["note"]:
                    return dict(text=n+ctx["note"])
                return None
            return reply
        self.room = Council({n:member(n) for n in ["甲","乙"]}, wait=.001)
        self.room.command("start", text="测试", pace=pace, limit=limit, seconds=180)
        await self.room.task
        return self.room

    def act(self, op, **params):
        return self.room.command(op, sid=self.room.sid, version=self.room.version, **params)

    async def test_wait_and_rounds(self):
        room = await self.begin()
        self.assertEqual(room.phase, "等你继续")
        self.assertEqual(room.calls, 2)
        self.assertTrue(room.active)
        before = room.remaining()
        from unittest.mock import patch
        with patch("engine.time.monotonic", return_value=room.deadline+60):
            self.assertEqual(room.remaining(), before)
        self.act("next", rounds=3)
        with self.assertRaises(ValueError):
            self.act("next")
        await room.task
        self.assertEqual(room.calls, 5)
        self.assertEqual(room.phase, "等你继续")
        self.assertEqual([n for n,_ in self.seen[-3:]], ["甲","乙","甲"])
        self.act("end")
        self.assertFalse(room.active)

    async def test_interject_and_redirect(self):
        room = await self.begin("auto")
        self.assertEqual(room.calls, 3)
        self.assertTrue(room.active)
        self.act("input", name="乙", text="我只做自用")
        await room.task
        self.assertEqual(self.seen[-1], ("乙","我只做自用"))
        self.assertEqual(room.calls, 4)
        self.act("next", name="甲", text="考虑手机", rounds=2)
        await room.task
        self.assertEqual(self.seen[-2], ("甲","考虑手机"))
        self.assertEqual(room.calls, 6)
        self.act("turn", text="换一个问题")
        await room.task
        self.assertEqual(room.version, 2)
        self.assertEqual(room.phase, "等你继续")

    async def test_limits(self):
        room = await self.begin(limit=4)
        for invalid in (0, -1, True, 1.5, 3, 11):
            with self.assertRaises(ValueError):
                self.act("next", rounds=invalid)
        self.act("next", rounds=2)
        await room.task
        self.assertFalse(room.active)
        self.assertEqual(room.calls, 4)


class BrainstormTests(unittest.IsolatedAsyncioTestCase):
    async def test_switch_in_waiting_room(self):
        c = Council({str(i):sample(i, .001) for i in range(3)})
        c.command("start", text="收藏夹", pace="manual")
        await c.task
        def act(op, **kw):
            return c.command(op, sid=c.sid, version=c.version, **kw)
        before = c.remaining()
        act("storm", enabled=True)
        self.assertEqual((c.calls, c.phase, c.remaining()), (3, "等你继续", before))
        act("next", rounds=3)
        await c.task
        ideas = [m for m in c.log if m.get("stage")]
        self.assertEqual([m["stage"] for m in ideas], ["换个角度","挑战假设","组合新方案"])
        self.assertEqual(ideas[-1]["parents"], [ideas[1]["id"],ideas[0]["id"]])
        self.assertEqual(c.calls, 6)
        self.assertIn("新在哪里", str(c.report()["10 秒"]))
        self.assertIn("参考发言", c.markdown())
        act("storm", enabled=False)
        self.assertEqual(c.phase, "等你继续")
        self.assertFalse(c.storm)

    async def test_independence_and_followup(self):
        seen = []
        def member(name):
            async def answer(ctx):
                seen.append(ctx)
                return dict(text=name + str(len(seen)), action="试一下")
            return answer
        c = Council({n:member(n) for n in ("甲","乙")}, wait=.001)
        c.command("start",text="测试",pace="manual",storm=True)
        await c.task
        self.assertTrue(all(not x["public"] and "storm" not in x for x in seen))
        c.command("input",sid=c.sid,version=1,name="乙",text="加个限制")
        await c.task
        self.assertEqual(seen[-1]["storm"]["ideas"][0]["name"], "甲")
        self.assertEqual(seen[-1]["note"], "加个限制")
        c.command("storm",sid=c.sid,version=1,enabled=False)
        c.command("next",sid=c.sid,version=1)
        await c.task
        self.assertNotIn("storm", seen[-1])
