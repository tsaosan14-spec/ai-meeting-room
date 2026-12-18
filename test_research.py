"""联网调研与报告保护，测试中不访问外部网络。"""
import asyncio
import unittest
from unittest.mock import patch

import server
from engine import Council
from providers import P,D,Meter,Rejected
from research import canonical,excerpts,matches,PRICE
from test_live import answer


class ResearchTests(unittest.IsolatedAsyncioTestCase):
    def test_url(self):
        self.assertEqual(canonical("https://DOCS.example.org/a/?utm_source=x#part"),
                         "https://docs.example.org/a")
        for bad in ("file:///a","javascript:alert(1)","https://dummy:invalid@localhost","https://host:80"):
            self.assertFalse(canonical(bad))

    def test_filter(self):
        items=[{"url":"https://"+host+"/path","title":"标题","content":"这是一个公开的网页测试段落。"}
               for host in ("badexample.org","example.org","sub.example.org","example.org.evil.com")]
        output=excerpts(items,"资料 site:example.org",[])
        self.assertEqual(len(output),1)
        self.assertEqual(output[0]["url"],"https://example.org/path")
        self.assertEqual(output[0]["origin"],"网页节选")

    def test_literal(self):
        ctx={"materials":[{"id":"E1","text":"这是用来核对的真实段落。"}]}
        data={"refs":["E1"],"quotes":{"E1":"核对的真实段落","E2":"错误来源"}}
        self.assertEqual(matches(data,ctx),{"E1":"核对的真实段落"})
        data["quotes"]["E1"]="这段内容是杜撰的"
        self.assertEqual(matches(data,ctx),{})

    async def run_case(self,query,fail=False):
        m=Meter((P,D),500000,{P:"fake",D:"fake"},answer)
        m.query=query
        c=Council({P:None,D:None},meter=m,wait=.001)
        with patch("providers.search") as search:
            search.return_value=[dict(title="来源",url="https://example.org/a",snippet="这是一段适合测试检索结果的公开材料。")]
            if fail:
                search.side_effect=TimeoutError()
            c.command("start",text="不发送的私人议题",limit=3)
            await c.task
            if query:
                search.assert_called_once_with(query,"fake")
            else:
                search.assert_not_called()
        return c

    async def test_search_once(self):
        c=await self.run_case("公开检索词")
        self.assertEqual(c.calls,3)
        self.assertEqual(c.meter.ledger[0]["estimated"],PRICE)
        self.assertEqual(c.evidence[0]["origin"],"搜索摘要")
        self.assertIn("https://example.org/a",c.markdown())

    async def test_no_search(self):
        c=await self.run_case("")
        self.assertFalse(c.evidence)
        self.assertNotIn("资料检索",c.markdown())

    async def test_unavailable(self):
        c=await self.run_case("演练",True)
        self.assertFalse(c.evidence)
        self.assertIn("检索失败",c.markdown())
        self.assertNotIn("estimated",c.meter.ledger[0])

    async def test_invalid_archive(self):
        for key in ("../README","README.md","", "f"*33):
            with self.assertRaises(Rejected):
                await server.dispatch(dict(op="read",id=key))

    async def test_unapproved_query(self):
        request=dict(op="quote",text="问题",mode="live",pair="deepseek",fen=50)
        q=await server.dispatch(request)
        request.update(op="start",query="新增检索",expires=q["expires"],token=q["token"],confirm=True)
        with self.assertRaises(Rejected):
            await server.dispatch(request)
