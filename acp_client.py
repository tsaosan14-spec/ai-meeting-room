"""ACP v1 标准输入输出通道。仅供受信的本机集成使用，不接收网页提供的命令。"""
import asyncio
import json
import os
from pathlib import Path
import subprocess

from adapters import Capabilities, EventClientAdapter, MemberSpec, Pricing
from providers import parse, prompt

LIMIT = 1024 * 1024


class Exchange:
    """每次发言独占进程，避免上轮上下文和迟到消息进入下一轮。"""

    def __init__(self, emit):
        self.emit = emit
        self.process = None
        self.remote = None
        self.cancelled = False
        self.confirmed = False
        self.done = asyncio.Event()
        self.parts = []
        self.size = 0

    async def write(self, message):
        raw = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False,
                         allow_nan=False, separators=(",", ":")).encode()
        if len(raw) > LIMIT:
            raise ValueError("消息过长")
        self.process.stdin.write(raw + b"\n")
        await self.process.stdin.drain()

    async def request(self, number, method, params):
        await self.write(dict(id=number, method=method, params=params))
        while True:
            raw = await self.process.stdout.readline()
            if not raw or not raw.endswith(b"\n"):
                raise ConnectionError("客户端断开")
            msg = json.loads(raw.decode("utf8"))
            if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
                raise ValueError("无效消息")
            if "method" in msg:
                await self.incoming(msg)
                continue
            if type(msg.get("id")) is not int or msg["id"] != number:
                continue
            if "error" in msg or not isinstance(msg.get("result"), dict):
                raise ConnectionError("客户端拒绝请求")
            return msg["result"]

    async def incoming(self, msg):
        method = msg["method"]
        params = msg.get("params", {})
        same = self.remote and params.get("sessionId") == self.remote
        if "id" in msg:
            if method == "session/request_permission":
                self.emit(dict(type="permission_request", tool="external"))
                decision = {"outcome": "cancelled"}
                if same and not self.cancelled:
                    for choice in params.get("options", []):
                        if choice.get("kind") == "reject_once" and isinstance(choice.get("optionId"), str):
                            decision = dict(outcome="selected", optionId=choice["optionId"])
                            break
                await self.write(dict(id=msg["id"], result=dict(outcome=decision)))
            else:
                await self.write(dict(id=msg["id"], error=dict(code=-32601, message="不支持此操作")))
            return
        if not same or self.cancelled or method != "session/update":
            return
        update = params.get("update", {})
        content = update.get("content", {})
        if update.get("sessionUpdate") != "agent_message_chunk" or content.get("type") != "text":
            return
        text = content["text"]
        self.size += len(text.encode("utf8"))
        if self.size > LIMIT:
            raise ValueError("回复过长")
        if text:
            self.parts.append(text)
            self.emit(dict(type="delta", text=text))

    async def run(self, command, cwd, text, ctx, expected_model=None):
        # 不继承项目凭据。工作目录与工具权限限制无法替代操作系统隔离。
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if k in os.environ}
        if expected_model:
            # 仅允许官方客户端定位已登录的用户配置，不继承任何 API 环境变量。
            env.update({k: os.environ[k] for k in ("USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA") if k in os.environ})
        self.process = await asyncio.create_subprocess_exec(
            *command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, limit=LIMIT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        init = await asyncio.wait_for(self.request(1, "initialize", dict(protocolVersion=1, clientCapabilities={})), 45)
        if init.get("protocolVersion") != 1:
            raise ValueError("不支持的协议版本")
        if self.cancelled:
            return
        info = await asyncio.wait_for(self.request(2, "session/new", dict(cwd=str(cwd), mcpServers=[])), 45)
        if self.cancelled:
            return
        if expected_model and info.get("models", {}).get("currentModelId") != expected_model:
            raise ValueError("当前模型不匹配，未发送问题")
        self.remote = info["sessionId"]
        if not isinstance(self.remote, str) or not self.remote:
            raise ValueError("无效会话")
        result = await self.request(3, "session/prompt", dict(
            sessionId=self.remote, prompt=[dict(type="text", text=text)]))
        self.confirmed = result.get("stopReason") == "cancelled"
        if self.cancelled:
            return
        if result.get("stopReason") != "end_turn":
            self.emit(dict(type="failed", reason="未正常结束"))
            return
        item = parse("".join(self.parts), ctx)
        self.emit(dict(type="completed", item={k: item[k] for k in
                       ("text", "basis", "action", "doubt", "gain", "refs", "quotes") if k in item}))

    async def notify_cancel(self):
        if not self.cancelled:
            self.cancelled = True
            if self.remote and not self.done.is_set():
                try:
                    await asyncio.wait_for(self.write(dict(method="session/cancel",
                        params=dict(sessionId=self.remote))), .5)
                except (OSError, RuntimeError, TimeoutError):
                    pass

    async def stop(self):
        await self.notify_cancel()
        try:
            await asyncio.wait_for(self.done.wait(), 1)
        except TimeoutError:
            await self.shutdown()
        return self.confirmed

    async def shutdown(self):
        p = self.process
        if p and p.returncode is None:
            p.stdin.close()
            try:
                await asyncio.wait_for(p.wait(), .3)
            except TimeoutError:
                if p.returncode is None:
                    try:
                        p.kill()
                    except ProcessLookupError:
                        pass
                await p.wait()


class AcpClient:
    def __init__(self, command, cwd, model, timeout=45, *, google_profile=False):
        if not command or not Path(command[0]).is_absolute():
            raise ValueError("必须指定受信客户端的绝对路径")
        self.command = tuple(command)
        self.cwd = Path(cwd).resolve(strict=True)
        self.model = model
        self.timeout = timeout
        self.expected_model = model if google_profile else None
        self.active = {}

    async def send(self, session_id, turn_id, ctx, on_event):
        if session_id in self.active:
            raise RuntimeError("该会话仍在等待回复")
        text = prompt(self.model, ctx)
        exchange = Exchange(on_event)
        self.active[session_id] = (turn_id, exchange)
        task = asyncio.create_task(exchange.run(self.command, self.cwd, text, ctx, self.expected_model))
        try:
            await asyncio.wait_for(asyncio.shield(task), self.timeout)
        except (asyncio.CancelledError, TimeoutError):
            if not task.done():
                await exchange.notify_cancel()
                if exchange.remote:
                    await asyncio.wait({task}, timeout=.5)
            raise
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            exchange.done.set()
            await exchange.shutdown()
            self.active.pop(session_id, None)

    async def cancel(self, session_id, turn_id):
        current = self.active.get(session_id)
        if not current or current[0] != turn_id:
            return False
        return await current[1].stop()

    async def close_session(self, session_id):
        current = self.active.get(session_id)
        if current:
            await current[1].stop()


def make_adapter(command, cwd, *, name, model, provider, timeout=45):
    spec = MemberSpec(id="acp:" + name, name=name, model=model, provider=provider,
                      client="acp-stdio", pricing=Pricing(mode="unknown"),
                      capabilities=Capabilities(streaming=True, cancellable=True))
    return EventClientAdapter(spec, AcpClient(command, cwd, model, timeout))
