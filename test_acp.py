"""使用真实子进程和管道验证协议，测试替身不读密钥、不联网。"""
import asyncio
import json
from pathlib import Path
import sys
import unittest


def peer(case):
    def read():
        return json.loads(sys.stdin.buffer.readline())

    def write(**data):
        print(json.dumps(dict(jsonrpc="2.0", **data)), flush=True)

    def chunk(text, session="one", kind="agent_message_chunk"):
        write(method="session/update", params=dict(sessionId=session, update=dict(
            sessionUpdate=kind, content=dict(type="text", text=text))))

    hello = read()
    assert hello["method"] == "initialize" and hello["params"]["clientCapabilities"] == {}
    write(id=hello["id"], result=dict(protocolVersion=9 if case == "version" else 1))
    if case == "version":
        return
    new = read()
    assert new["method"] == "session/new" and new["params"]["mcpServers"] == []
    write(id=new["id"], result=dict(sessionId="one"))
    req = read()
    assert req["method"] == "session/prompt"
    if case == "disconnect":
        return
    if case == "timeout":
        read()
        return
    if case == "cancel":
        chunk("开始")
        assert read()["method"] == "session/cancel"
        chunk("迟到的消息")
        write(id=req["id"], result=dict(stopReason="cancelled"))
        return
    if case == "permissions":
        write(id=15, method="session/request_permission", params=dict(sessionId="one", options=[
            dict(kind="allow_once", optionId="yes"), dict(kind="reject_once", optionId="no")]))
        assert read()["result"]["outcome"]["optionId"] == "no"
        write(id=16, method="fs/read_text_file", params={})
        assert read()["error"]["code"] == -32601
    chunk("不属于本场", "other")
    chunk("忽略隐藏内容", kind="agent_thought_chunk")
    data = json.dumps(dict(text=case, basis="依据", doubt="疑问", action="下一步", gain=2))
    chunk(data[:10])
    chunk(data[10:] if case != "invalid" else "错误")
    write(id=req["id"], result=dict(stopReason="max_tokens" if case == "limit" else "end_turn"))


class ChannelTests(unittest.IsolatedAsyncioTestCase):
    def adapter(self, case):
        from acp_client import make_adapter
        path = Path(__file__).resolve()
        return make_adapter([sys.executable, "-B", "-S", str(path), "--peer", case],
                            path.parent, name="测试成员", model="测试模型", provider="本机",
                            timeout=.8 if case == "timeout" else 5)

    def context(self):
        return dict(original="议题", topic="议题", independent=True, note="", public=[], materials=[])

    async def run_case(self, case):
        adapter = self.adapter(case)
        session = adapter.open_session("会议")
        result = await adapter.send(session, self.context(), turn_id="t")
        await adapter.close_session(session)
        return adapter, result

    async def test_messages_and_isolation(self):
        adapter = self.adapter("ok")
        sessions = [adapter.open_session(x) for x in ("第一场", "第二场")]
        results = await asyncio.gather(*(adapter.send(s, self.context()) for s in sessions))
        for result in results:
            self.assertEqual(result.item["text"], "ok")
            self.assertEqual(sum(e.kind == "delta" for e in result.events), 2)
        self.assertEqual(len(adapter.ledger), 2)
        self.assertEqual(adapter.spec.pricing.mode, "unknown")
        self.assertFalse(adapter._client.active)

    async def test_permissions(self):
        _, result = await self.run_case("permissions")
        self.assertEqual(result.status, "完成")
        self.assertTrue(any(e.kind == "permission_denied" for e in result.events))

    async def test_cancel(self):
        adapter = self.adapter("cancel")
        session = adapter.open_session("会议")
        task = asyncio.create_task(adapter.send(session, self.context(), turn_id="t"))
        async with asyncio.timeout(5):
            while not any(e.kind == "delta" for e in session.events):
                await asyncio.sleep(.01)
        self.assertFalse(await adapter.cancel(session, "另一轮"))
        self.assertTrue(await adapter.cancel(session, "t"))
        self.assertIsNone((await task).item)
        self.assertFalse(adapter.ledger)
        self.assertEqual(sum(e.kind == "delta" for e in session.events), 1)

    async def test_council(self):
        from engine import Council
        room = Council([self.adapter("进入会议")], wait=.001, timeout=6)
        room.command("start", text="测试议题", pace="manual")
        await room.task
        self.assertEqual(room.phase, "等你继续")
        self.assertTrue(any(m["text"] == "进入会议" for m in room.log))

    async def test_task_cancellation(self):
        adapter = self.adapter("cancel")
        session = adapter.open_session("取消")
        task = asyncio.create_task(adapter.send(session, self.context(), turn_id="t"))
        async with asyncio.timeout(5):
            while not any(e.kind == "delta" for e in session.events):
                await asyncio.sleep(.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(adapter._client.active)
        self.assertFalse(adapter.ledger)

    async def test_timeout(self):
        adapter, result = await self.run_case("timeout")
        self.assertEqual(result.status, "超时")
        self.assertFalse(adapter._client.active)

    async def test_fail_closed(self):
        for case in ("version", "disconnect", "invalid", "limit"):
            with self.subTest(case=case):
                adapter, result = await self.run_case(case)
                self.assertIsNone(result.item)
                self.assertFalse(adapter.ledger)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--peer":
        peer(sys.argv[2])
    else:
        unittest.main()
