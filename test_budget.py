import unittest
from unittest.mock import patch
from benchmark import CAP, D, G, Group, PLAN, PROMPT, bound


class BudgetTests(unittest.IsolatedAsyncioTestCase):
    def test_prices(self):
        for group,plan in PLAN.items():
            self.assertLess(sum(bound(m,PROMPT,n) for m,n in plan),CAP,group)

    def test_unknown_price(self):
        with self.assertRaises(KeyError):
            bound("unpriced","test",100)

    async def test_refuse_before_request(self):
        group=Group("围桌")
        with patch("benchmark.invoke") as call:
            with self.assertRaises(ValueError):
                await group.ask(G,"超出",1000000,{})
            call.assert_not_called()

    async def test_keep_reservation(self):
        group=Group("围桌")
        with patch("benchmark.invoke",side_effect=TimeoutError):
            result=await group.ask(D,"示例",200,{D:"fake"})
        self.assertEqual(result,"")
        self.assertEqual(group.reserved,bound(D,"示例",200))
        self.assertEqual(group.ledger[0]["status"],"TimeoutError")

    async def test_incomplete(self):
        group=Group("围桌")
        with patch("benchmark.invoke",return_value=("部分回复",10,15,"未完整返回")):
            self.assertFalse(await group.ask(G,"题目",40,{G:"fake"}))
        self.assertGreater(group.reserved,0)


    async def test_comparison(self):
        from benchmark import compare,P
        from unittest.mock import MagicMock
        for primary in (G,P):
            store={}
            class Folder:
                def __truediv__(self,name):
                    store[name]=MagicMock()
                    return store[name]
            with patch("benchmark.invoke",return_value=("示例",80,200,"完成")) as call:
                await compare({primary:"fake",D:"fake"},Folder(),primary)
                self.assertEqual(call.call_count,4)
                self.assertEqual(call.call_args_list[-1].args[0],primary)
                self.assertIn("对照盲评.md",store)