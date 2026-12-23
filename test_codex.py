"""Codex 接入离线验收，全程使用进程和模型替身。"""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch
from pathlib import Path

import codex_client as cli
from providers import CODEX, NEON, P, D, Rejected, credentials
import server
import storage
import test_trio


def output(kind="agent_message"):
    item=dict(text="另一种判断", basis="原因", doubt="疑问", action="行动", gain=3)
    return "\n".join(json.dumps(event) for event in [
        dict(type="thread.started"), dict(type="turn.started"),
        dict(type="item.completed", item=dict(type=kind, text=json.dumps(item))),
        dict(type="turn.completed")]).encode()


class CodexTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        test_trio.TrioTests.setUp(self)
        self.req.update(pair="quad",codexConsent=True)
        self.real_login=cli.check_login
        self.login_check=self.enterContext(patch.object(cli,"check_login",return_value=("codex",{})))
        self.proc=Mock(returncode=0)
        self.proc.communicate=AsyncMock(return_value=(output(),None))
        self.spawn=self.enterContext(patch.object(asyncio,"create_subprocess_exec",return_value=self.proc))

    send=test_trio.TrioTests.send

    async def start(self):
        quote=await server.dispatch(self.req)
        self.assertEqual(quote["models"],(P,D,NEON,CODEX))
        self.spawn.assert_not_called()
        await server.dispatch(dict(self.req,op="start",confirm=True,token=quote["token"],expires=quote["expires"]))
        await server.room.task
        return server.room

    async def test_independent_and_named(self):
        room=await self.start()
        self.keys.assert_called_once_with((P,D))
        self.assertEqual(self.paid,[P,D])
        self.assertEqual(len([m for m in room.log if m["kind"]=="观点"]),4)
        self.assertTrue(room.meter.ledger[3]["subscription"])
        initial=json.loads(self.proc.communicate.call_args.args[0].split(b"\n",1)[1])
        self.assertFalse(initial["public"])
        self.assertTrue(initial["independent"])
        room.command("next",name=CODEX,sid=room.sid,version=room.version)
        await room.task
        self.assertEqual(self.spawn.await_count,2)
        self.assertEqual(room.phase,"等你继续",room.reason)
        with patch.object(storage,"load_progress",return_value=self.saved):
            restored=server.recover(Path("reports"))
        self.assertEqual(restored.adapter_for(CODEX).spec.client,"codex-cli")

    async def test_consent(self):
        self.req.pop("codexConsent")
        with self.assertRaises(Rejected):
            await self.start()
        self.keys.assert_not_called()
        self.spawn.assert_not_called()

    async def test_failure_isolated(self):
        self.login_check.side_effect=Rejected("未登录")
        room=await self.start()
        self.assertEqual(room.phase,"等你继续")
        self.assertIn(CODEX,room.unavailable)
        room.command("next",name=CODEX,sid=room.sid,version=room.version)
        await room.task
        self.assertEqual(room.phase,"等你继续")
        self.assertEqual(self.paid,[P,D])
        self.spawn.assert_not_called()

    async def test_cancel(self):
        started=asyncio.Event()
        async def block(data):
            started.set()
            await asyncio.Event().wait()
        self.proc.returncode=None
        self.proc.wait=AsyncMock()
        self.proc.communicate=block
        client=cli.Client()
        task=asyncio.create_task(client.send("s","t",dict(independent=True),Mock()))
        await asyncio.wait_for(started.wait(),2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.proc.kill.assert_called_once()
        self.assertFalse(client.running)

    def test_boundaries(self):
        with self.assertRaises(Rejected):
            credentials([CODEX])
        with self.assertRaises(ValueError):
            cli.decode(output("command_execution"),dict(independent=True,materials=[]))
        with patch.dict("os.environ",{"OPENAI_API_KEY":"fake","DEEPSEEK_API_KEY":"fake"},clear=True):
            self.assertFalse(cli.environment())
        self.assertIn("--ephemeral",cli.OPTIONS)
        self.assertIn("read-only",cli.OPTIONS)
        self.assertIn('forced_login_method="chatgpt"',cli.OPTIONS)
        with patch.object(cli,"local_cli",return_value=("codex",{})), patch.object(
            cli.subprocess,"run",side_effect=[Mock(stdout=b"codex-cli 0.178.0",stderr=b""),
                                              Mock(stdout=b"",stderr=b"Logged in using an API key")]):
            with self.assertRaises(Rejected):
                self.real_login()
