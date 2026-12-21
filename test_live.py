"""全程使用替身，不读取密钥或连接供应商。"""
import asyncio
import json
import unittest
from unittest.mock import patch

import server
from engine import Council
from providers import D,G,P,MAXIMUM,Meter,Rejected,materials,parse


def answer(model,text,maximum,key):
    ctx=json.loads(text.split("\n",1)[1])
    if not ctx["independent"]:
        return '{"gain":0}',50,6,"完成"
    return json.dumps(dict(text=model+"的判断",basis="示例依据",doubt="仍待核实",
                      action="对照验证",refs=["E1","E99"],gain=2)),50,50,"完成"


class LiveTests(unittest.IsolatedAsyncioTestCase):
    def start(self,transport=answer,cap=500000):
        self.meter=Meter((P,D),cap,{P:"fake",D:"fake"},transport)
        self.room=Council({P:None,D:None},wait=.005,meter=self.meter,
                          evidence=materials("材料 https://example.org/a"))
        self.room.command("start",text="原始问题")
        return self.room

    async def test_isolation_and_sources(self):
        contexts=[]
        def record(m,t,*args):
            contexts.append(json.loads(t.split("\n",1)[1]))
            return answer(m,t,*args)
        room=self.start(record)
        await room.task
        self.assertEqual(len(contexts),3)
        for ctx in contexts:
            self.assertEqual(bool(ctx["public"]),not ctx["independent"])
        self.assertIn("引用 E1",room.markdown())
        self.assertNotIn("E99",room.markdown())
        self.assertNotIn("fake",str(room.state()))
        self.assertFalse(self.meter.keys)
        self.assertEqual(len(room.report()["5 分钟"]),2)
        self.assertIn("保留分歧",room.reason)

    async def test_failed_provider(self):
        def fail(n,*a):
            if n==P:
                return "",0,0,"HTTP 503 未分类"
            return answer(n,*a)
        room=self.start(fail)
        await room.task
        self.assertEqual(room.calls,2)
        self.assertIn("不足",room.reason)
        self.assertIn("503",room.markdown())

    async def test_reuse_only_confirmed_usage(self):
        from providers import Exhausted
        ctx=dict(original="题",topic="题",note="",independent=True,materials=[],public=[])
        meter=Meter((P,D),500000,{P:"p",D:"d"},answer)
        jobs=meter.reserve((P,D),ctx)
        total=meter.reserved
        meter.cap=total
        with self.assertRaises(Exhausted):
            meter.reserve((D,),ctx)
        await meter.reply(P,ctx,jobs[P])
        self.assertEqual(meter.public(True)["reserved"],total)
        self.assertEqual(meter.reserved,jobs[P][1]["estimated"]+jobs[D][1]["reserved"])
        meter.transport=lambda *args: ("异常",10,10,"完成")
        before=meter.reserved
        await meter.reply(D,ctx,jobs[D])
        self.assertEqual(meter.reserved,before)
        job=meter.reserve((D,),ctx)[D]
        self.assertEqual(meter.public(True)["reserved"],meter.reserved)
        before=meter.reserved
        meter.transport=lambda *args: (answer(*args)[0],0,0,"完成")
        await meter.reply(D,ctx,job)
        self.assertEqual(meter.reserved,before)
        self.assertEqual(meter.reserved,sum(r["reserved"] for r in meter.ledger))
        self.assertLessEqual(meter.reserved,meter.cap)

    async def test_budget_whole_batch(self):
        room=self.start(cap=1)
        await room.task
        self.assertEqual(room.calls,0)
        self.assertFalse(self.meter.ledger)
        self.assertIn("预算",room.reason)

    async def test_parse(self):
        for v in ('{}','not json','{"gain":3,"text":"缺乏依据"}'):
            with self.assertRaises(ValueError):
                parse(v,{"independent":True,"materials":[]})
        self.assertEqual(len(materials("甲 https://example.org/a#1\n乙 https://example.org/a#2")),1)

    async def test_secret_redaction(self):
        def broken(*a):
            raise RuntimeError("不可显示的内容")
        room=self.start(broken)
        await room.task
        self.assertNotIn("不可显示的内容",str(room.state())+room.markdown())
        self.assertGreater(room.meter.reserved,0)

    async def test_blind_ledger(self):
        room=self.start()
        self.assertEqual(room.state()["budget"]["rows"],[])
        await room.task
        self.assertEqual(len(room.state()["budget"]["rows"]),3)

    async def test_consent(self):
        req=dict(op="quote",text="议题",mode="live",pair="deepseek",fen=50,limit=6)
        with patch.object(server,"credentials") as credentials:
            quote=await server.dispatch(req)
            self.assertLessEqual(quote["first"],quote["cap"])
            for updates in ({"confirm":False},{"text":"改变问题"},{"fen":60},{"pair":"mixed"},
                            {"expires":1},{"sources":"追加材料"}):
                new={**req,"op":"start","token":quote["token"],"expires":quote["expires"],"confirm":True,**updates}
                with self.assertRaises(Rejected):
                    await server.dispatch(new)
            credentials.assert_not_called()

    async def test_output_budget_matches_request(self):
        from model_client import bound
        ctx=dict(original="问题",topic="问题",note="",independent=True,materials=[],public=[])
        sent=[]
        def send(name,text,maximum,key):
            sent.append((name,maximum))
            return answer(name,text,maximum,key)
        for tier,limit in (("economy",1200),("balanced",2000),("deep",3000),(None,3000)):
            meter=Meter((P,D),900000,{D:"fake",P:"fake"},send)
            meter.tier=tier
            for model in meter.models:
                job=meter.reserve([model],ctx)[model]
                self.assertEqual(job[1]["reserved"],bound(model,job[0],limit))
                await meter.reply(model,ctx,job)
                self.assertEqual(sent[-1],(model,limit))

    async def test_long_answer_without_inference_badge(self):
        content="长回答"*680+"末尾"
        def send(*args):
            return json.dumps(dict(text=content,basis="说明",doubt="问题",action="步骤",gain=2)),5,10,"完成"
        room=self.start(send)
        await room.task
        first=next(m for m in room.log if m["kind"]=="观点")
        self.assertEqual(first["text"],content)
        self.assertEqual(first["basis"],"说明")
        self.assertNotIn("模型推断",room.markdown())

    async def test_dispatch(self):
        # 替换整个传输层，验证报价、正式启动、导出、去重及再次启动保护。
        req=dict(op="quote",text="议题",mode="live",pair="deepseek",fen=80,limit=3,pace="auto")
        def create(models,cap,keys):
            def reply(model,text,maximum,key):
                return json.dumps(dict(text=model, basis="依据", doubt="待查", action="下一步", gain=2)),50,50,"完成"
            return Meter(models,cap,keys,reply)
        with patch.object(server,"room",Council({})),patch.object(server,"Meter",create),\
             patch.object(server,"credentials",return_value={P:"fake",D:"fake"}):
            quote=await server.dispatch(req)
            req.update(op="start",confirm=True,token=quote["token"],expires=quote["expires"])
            result=await server.dispatch(req)
            room=server.room
            room.folder=None
            room.wait=.001
            self.assertEqual(result["phase"],"独立判断")
            with self.assertRaises(Rejected):
                await server.dispatch(req)
            await room.task
            self.assertEqual(room.calls,3)
            self.assertIn("正式讨论",room.markdown())
            self.assertLessEqual(room.meter.reserved,room.meter.cap)

    async def test_transport(self):
        from model_client import invoke
        for m in (P,G,D):
            with patch("model_client.http.client.HTTPSConnection") as tls:
                response=tls.return_value.getresponse.return_value
                response.status=200
                response.read.return_value=json.dumps(dict(
                    choices=[dict(message=dict(content="正常"),finish_reason="stop")],
                    usage=dict(prompt_tokens=20,completion_tokens=12,total_tokens=35))).encode()
                self.assertEqual(invoke(m,"模拟",MAXIMUM[m],"fake"),("正常",20,15,"完成"))
                tls.return_value.request.assert_called_once()
                tls.return_value.close.assert_called_once()


class EfficiencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_one_followup_and_no_echo(self):
        sent = []
        def mock(model, text, maximum, key):
            ctx = json.loads(text.split("\n", 1)[1])
            sent.append((model, ctx))
            output = dict(text="先试用一周，再决定是否开发。", basis="可以降低风险",
                          action="请朋友试用", doubt="能坚持吗", gain=2)
            if not ctx["independent"]:
                output["text"] = "先试用一周再决定是否开发！"
            return json.dumps(output), 20, 20, "完成"
        meter = Meter((P,D), 900000, {P:"模拟",D:"模拟"}, mock)
        room = Council(dict.fromkeys((P,D)), wait=.001, meter=meter)
        room.command("start", text="值得做吗")
        await room.task
        self.assertEqual(len(sent), 3)
        self.assertFalse(sent[0][1]["public"] or sent[1][1]["public"])
        self.assertEqual(sent[2][0], P)
        self.assertEqual(len(sent[2][1]["public"]), 2)
        self.assertNotIn("模型推断", str(sent[2][1]["public"]))
        self.assertEqual(sum(m["kind"]=="观点" for m in room.log), 2)
        self.assertIn("保留分歧", room.reason)

    async def test_material_changes_survive(self):
        from scheduler import repeated
        room = Council({})
        item = dict(text="建议先试用30天再决定是否购买", action="试用", refs=[], quotes={}, basis="成本较高", doubt="能坚持吗")
        room.add("甲","观点",**item)
        self.assertTrue(repeated(room, item))
        for change in [dict(text="建议先试用10天再决定是否购买", action="试十天"),
                       dict(text="不建议先试用30天再决定是否购买", action="直接购买"),
                       dict(refs=["E2"]), dict(basis="已有用户投诉")]:
            self.assertFalse(repeated(room, dict(item, **change)))

    async def test_storm_in_request(self):
        calls = []
        def transport(model, text, maximum, key):
            calls.append(text)
            return answer(model, text, maximum, key)
        meter = Meter((P,D),900000,{P:"模拟",D:"模拟"},transport)
        c = Council(dict.fromkeys((P,D)), meter=meter, wait=.001)
        c.command("start", text="测试", pace="auto", storm=True)
        await c.task
        self.assertEqual(len(calls), 3)
        self.assertNotIn("头脑风暴", calls[0]+calls[1])
        self.assertIn("头脑风暴", calls[-1])
        self.assertIn("换个角度", calls[-1])
        self.assertEqual(c.phase, "等你继续")


class TierTests(unittest.IsolatedAsyncioTestCase):
    def start(self, tier=None, pace="auto", storm=True):
        req = dict(text="测试",pair="deepseek",fen=90)
        if tier is not None:
            req["tier"] = tier
        meter, _, _ = server.quote(req)
        meter.keys = dict.fromkeys(meter.models, "模拟")
        def respond(model, text, maximum, key):
            return json.dumps(dict(text=model+str(len(meter.ledger)),basis="依据",
                                   doubt="还缺什么", action="实验", gain=2)), 100, 50, "完成"
        meter.transport = respond
        c = Council(dict.fromkeys(meter.models), meter=meter, wait=.001)
        c.command("start",text=req["text"],pace=pace,storm=storm)
        return c

    async def test_routing(self):
        for tier, expected in [(None,[P,D,D]), ("economy",[D,D,D]), ("deep",[P,D,P,D,P])]:
            c = self.start(tier)
            await c.task
            self.assertEqual([r["model"] for r in c.meter.ledger],expected)
            self.assertEqual(c.phase, "等你继续")
            self.assertEqual(c.state()["budget"]["tier"],tier or "balanced")
            self.assertLessEqual(c.meter.reserved, c.meter.cap)
            c.command("end",sid=c.sid,version=1)

    async def test_manual_override(self):
        c = self.start(pace="manual",storm=False)
        await c.task
        # 均衡档首轮为 Pro 与 Flash 并行独立盲答（2 次调用）
        self.assertEqual(c.calls,2)
        c.command("input",name=D,text="补充",sid=c.sid,version=1)
        await c.task
        self.assertEqual(c.meter.ledger[-1]["model"],D)
        c.command("storm",enabled=True,sid=c.sid,version=1)
        c.command("next",rounds=2,sid=c.sid,version=1)
        await c.task
        self.assertEqual(c.calls,5)
        self.assertEqual(c.phase,"等你继续")
        c.command("end",sid=c.sid,version=1)

    async def test_economy_cannot_nominate_pro(self):
        c=self.start("economy","manual")
        await c.task
        with self.assertRaises(ValueError):
            c.command("input",name=P,text="测试",sid=c.sid,version=1)
        self.assertEqual(c.calls,1)
        c.command("end",sid=c.sid,version=1)

    async def test_tier_is_signed(self):
        req=dict(text="测试",pair="deepseek",fen=80,tier="economy")
        self.assertNotEqual(server.signature(req,100),server.signature(dict(req,tier="deep"),100))
        with self.assertRaises(Rejected):
            server.quote(dict(req,tier="other"))
