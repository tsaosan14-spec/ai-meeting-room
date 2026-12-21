"""订阅三人会议只使用本机替身，不启动 CLI 或访问供应商。"""
import asyncio
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import antigravity_client as ag
from adapters import EventClientAdapter
from engine import Council
from member_directory import Directory
from providers import NEON, D, P, G, Meter, Rejected
import server
import storage


class TrioTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.paid = []
        self.contexts = []
        self.saved = {}
        self.fail = False

        def invoke(name, text, limit, key):
            self.paid.append(name)
            item = dict(text="独立判断 " + name, basis="理由", doubt="疑问", action="行动", gain=2)
            return json.dumps(item), 50, 50, "完成"

        def meter(names, cap, keys):
            return Meter(names, cap, keys, invoke)

        def save(folder, data):
            self.saved = json.loads(json.dumps(data))

        for name, value in (("room", Council({})), ("directory", Directory()),
                            ("Meter", meter), ("serving", True)):
            self.enterContext(patch.object(server, name, value))
        self.keys = self.enterContext(patch.object(server, "credentials", return_value={D:"d", P:"p"}))
        self.original_status = ag.verify_account
        self.login = self.enterContext(patch.object(ag, "verify_account"))
        self.quota = self.enterContext(patch.object(ag, "status", return_value=dict(week=.5, hours=.6)))
        self.enterContext(patch.object(ag, "adapter", lambda: EventClientAdapter(ag.SPEC, self)))
        self.enterContext(patch.object(storage, "save_progress", save))
        self.enterContext(patch.object(storage, "save_report", return_value="测试"))
        self.req = dict(op="quote", mode="live", pair="trio", text="原问题", fen=70, pace="manual")

    async def send(self, sid, tid, ctx, emit):
        self.contexts.append(ctx)
        if self.fail:
            emit(dict(type="failed", reason="超时"))
            return
        emit(dict(type="completed", item=dict(text="第三种做法", basis="理由",
                                              doubt="分歧", action="验证", gain=3)))

    async def start(self, after_quote=None):
        q = await server.dispatch(self.req)
        self.assertEqual(q["models"], (P, D, NEON))
        self.assertIs(q["subscription"], True)
        self.quota.assert_not_called()
        self.assertFalse(self.paid)
        if after_quote:
            after_quote()
        await server.dispatch(dict(self.req, op="start", token=q["token"], expires=q["expires"], confirm=True))
        room = server.room
        await room.task
        return room

    async def test_unlimited_across_rounds(self):
        self.req["seconds"] = None
        room = await self.start()
        self.assertIsNone(room.deadline)
        self.assertIsNone(room.timeout)
        self.assertIsNone(room.state()["left"])
        self.assertIsNone(self.saved["seconds"])
        with patch.object(storage, "load_progress", return_value=self.saved):
            restored = server.recover(Path("reports"))
        self.assertIsNone(restored.timeout)
        self.assertIsNone(restored.remaining())
        restored.restart({})
        restored.command("next", name=NEON, sid=restored.sid, version=restored.version)
        await restored.task
        self.assertIsNone(restored.deadline)
        self.assertEqual(restored.phase, "等你继续")
        self.assertEqual(restored.calls, 4)

    async def test_unlimited_manual_end(self):
        started = asyncio.Event()
        stopped = asyncio.Event()
        async def slow(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
        with patch.object(self, "send", slow):
            q = await server.dispatch(self.req)
            await server.dispatch(dict(self.req, op="start", confirm=True, token=q["token"], expires=q["expires"]))
            room = server.room
            task = room.task
            await asyncio.wait_for(started.wait(), 3)
            args = dict(sid=room.sid, version=room.version)
            room.command("pause", **args)
            self.assertIsNone(room.remaining())
            self.assertFalse(task.done())
            room.command("resume", **args)
            room.command("end", **args)
            await asyncio.gather(task, return_exceptions=True)
            await asyncio.wait_for(stopped.wait(), 3)
            self.assertFalse(room.active)
            self.assertEqual(room.calls, 3)

    async def test_old_timed_meeting(self):
        self.req["seconds"] = 60
        room = await self.start()
        self.assertGreater(room.remaining(), 0)
        self.assertLessEqual(room.remaining(), 60)
        self.saved["seconds"] = 0
        with patch.object(storage, "load_progress", return_value=self.saved):
            restored = server.recover(Path("reports"))
        with self.assertRaises(Rejected):
            restored.restart({})

    async def test_time_validation(self):
        for invalid in (0, True, -5, "无限", 1000):
            with self.assertRaises(Rejected):
                await server.dispatch(dict(self.req, seconds=invalid))
        self.quota.assert_not_called()

    async def test_open_and_call_neon(self):
        room = await self.start()
        self.keys.assert_called_once_with((P, D))
        self.assertCountEqual(self.paid, [P, D])
        self.assertEqual(self.contexts[0]["public"], [])
        self.assertEqual(room.phase, "等你继续")
        self.assertEqual(room.calls, 3)
        self.assertEqual({m["name"] for m in room.log if m["kind"] == "观点"}, {P, D, NEON})
        row = next(r for r in room.meter.ledger if r.get("subscription"))
        self.assertEqual(row["reserved"], 0)
        self.assertNotIn("estimated", row)
        self.assertIn("Google 订阅", room.markdown())
        room.command("next", name=NEON, text="换个角度", sid=room.sid, version=room.version)
        await room.task
        self.assertEqual(len(self.contexts), 2)
        self.assertEqual(self.contexts[-1]["note"], "换个角度")
        self.assertTrue(all(m["name"].startswith("观点方") for m in self.contexts[-1]["public"]))
        self.assertEqual(len(self.paid), 2)

    async def test_restored_neon(self):
        await self.start()
        with patch.object(storage, "load_progress", return_value=self.saved):
            room = server.recover(Path("reports"))
        self.assertTrue(room.recovering)
        self.assertEqual(room.adapter_for(NEON).spec.client, "acp-stdio")
        room.restart({})
        room.command("next", name=NEON, sid=room.sid, version=room.version)
        await room.task
        self.assertEqual(len(self.contexts), 2)

    async def test_no_automatic_balance(self):
        self.quota.side_effect = OSError()
        room = await self.start()
        self.assertEqual(room.phase, "等你继续")
        self.login.assert_called_once_with(meeting=True)
        self.quota.assert_not_called()

    async def test_identity_lost_between_quote_and_start(self):
        self.login.side_effect = OSError()
        room = await self.start()
        self.assertFalse(room.active)
        self.assertIn("账号", room.reason)
        self.assertEqual(self.paid, [])
        self.assertEqual(self.contexts, [])

    async def test_no_replacement(self):
        self.fail = True
        room = await self.start()
        self.assertFalse(room.active)
        self.assertIn("Neon", room.reason)
        self.assertCountEqual(self.paid, [P, D])
        self.assertEqual(len(self.contexts), 1)

    async def test_api_blocked(self):
        for extra in (dict(pair="mixed"), dict(fallback=True), dict(limit=3,query="资料")):
            with self.assertRaises(Rejected):
                await server.dispatch({**self.req, **extra})
        with self.assertRaises(Rejected):
            server.meeting_keys((G,D))
        self.keys.assert_not_called()
        self.quota.assert_not_called()

    async def test_account_changed(self):
        with patch.object(ag, "check_install"), patch.object(ag, "identity", return_value="不同账号"), \
                patch.object(Path, "is_file", return_value=True), patch.object(Path, "read_bytes", return_value=bytes(64)), \
                patch.object(ag, "metadata") as cli, self.assertRaises(Rejected):
            # 使用原函数独立验证账号检查先于额度读取。
            self.original_status(meeting=True)
        cli.assert_not_called()
