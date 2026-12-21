"""只用替身校验账号、额度和确认边界，禁止触发真实 CLI。"""
import json
import unittest
from unittest.mock import patch, AsyncMock
import server
import antigravity_client as ag
from providers import Rejected


class GoogleTests(unittest.IsolatedAsyncioTestCase):
    async def test_consent(self):
        with patch.object(ag, "ask") as ask, patch.object(ag, "status") as status:
            for op in ("agy_usage", "agy_ask"):
                with self.assertRaises(Rejected):
                    await server.dispatch(dict(op=op))
            ask.assert_not_called()
            status.assert_not_called()

    async def test_no_history(self):
        with patch.object(ag, "ask", new=AsyncMock(return_value={"text": "答复"})) as ask:
            result = await server.dispatch(dict(op="agy_ask", question="问题", confirm=True,
                                                history="不应传送", sid="会话"))
            self.assertEqual(result["text"], "答复")
            ask.assert_awaited_once_with("问题")

    async def test_account_required(self):
        with patch.object(ag, "require_account", side_effect=Rejected("账号不匹配")), patch.object(ag, "adapter") as adapter:
            with self.assertRaises(Rejected):
                await ag.ask("问题")
            adapter.assert_not_called()

    def test_login(self):
        with patch.object(ag, "check_install"), patch.object(ag, "metadata", return_value="未登录"):
            with self.assertRaises(Rejected):
                ag.status()

    def test_quota(self):
        data = {"command":{"data":{"groups":[{"buckets":[
            {"id":"gemini-weekly","remaining_fraction":.9},
            {"id":"gemini-5h","remaining_fraction":.8}]}]}}}
        with patch.object(ag, "check_install"), patch.object(ag, "metadata",
                side_effect=["(Google OAuth)", json.dumps(data)]):
            self.assertEqual(ag.status(), dict(week=.9, hours=.8))

    def test_unlimited_meeting_adapter(self):
        with patch.object(ag, "AcpClient") as client:
            ag.adapter()
            self.assertIsNone(client.call_args.kwargs["timeout"])
            ag.adapter(timeout=75)
            self.assertEqual(client.call_args.kwargs["timeout"], 75)

    def test_flags(self):
        self.assertIs(ag.SETTINGS["useG1Credits"], False)
        self.assertEqual(ag.SETTINGS["modelProvider"], "")
        self.assertEqual(ag.SPEC.pricing.mode, "unknown")
        self.assertFalse(ag.SPEC.pricing.fallback_to_paid)
