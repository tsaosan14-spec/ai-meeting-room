"""官方 Codex CLI 纯讨论通道。每次提交使用独立的临时会话。"""
import asyncio
import json
import os
from pathlib import Path
import subprocess

from adapters import EventClientAdapter, MemberSpec, Pricing
from providers import CODEX, Rejected, parse, prompt

SPEC = MemberSpec(id="cli:codex", name=CODEX, model="Codex", provider="openai",
                  client="codex-cli", pricing=Pricing("unknown"))
DISABLED = ("shell_tool", "unified_exec", "shell_snapshot", "view_image", "apps",
            "computer_use", "image_generation", "hooks", "plugins", "multi_agent",
            "multi_agent_v2", "memories", "in_app_browser", "skill_mcp_dependency_install")
OPTIONS = ("exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules",
           "--skip-git-repo-check", "--sandbox", "read-only", "--strict-config",
           "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"',
           "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
           "-c", "project_doc_max_bytes=0", "-c", "project_root_markers=[]",
           "-c", "mcp_servers={}", "-c", "skills.bundled.enabled=false",
           "-c", 'developer_instructions="仅作独立讨论。禁止调用任何工具、访问文件或执行操作。"',
           *(arg for name in DISABLED for arg in ("--disable", name)), "-")


def environment():
    # 不继承围桌的密钥、接口地址、代理或宿主会话设置。
    allowed = ("SYSTEMROOT", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
               "TEMP", "TMP", "HOMEDRIVE", "HOMEPATH", "USERNAME")
    return {key: os.environ[key] for key in allowed if key in os.environ}


def local_cli():
    env = environment()
    if os.name != "nt" or not env.get("APPDATA"):
        raise Rejected("当前仅支持 Windows 官方 npm 安装的 Codex")
    root = Path(env["APPDATA"]) / "npm/node_modules/@openai/codex/node_modules/@openai"
    exe = root / "codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe"
    # 工作目录必须为空，拒绝软链接和目录联接。
    folder = Path(__file__).resolve().parent
    for name in ("reports", "codex-empty"):
        folder /= name
        folder.mkdir(exist_ok=True)
        if folder.resolve() != folder:
            raise Rejected("Codex 工作目录异常")
    if any(folder.iterdir()) or not exe.is_file():
        raise Rejected("请检查 Codex 安装与空工作目录")
    return str(exe), dict(cwd=folder, env=env, creationflags=subprocess.CREATE_NO_WINDOW)


def check_login():
    try:
        exe, opts = local_cli()
        def status(*args):
            proc = subprocess.run([exe, *args], stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=3, check=True, **opts)
            return (proc.stdout + proc.stderr).strip()
        if status("--version") != b"codex-cli 0.178.0":
            raise Rejected("Codex 版本尚未验证，请使用 0.178.0")
        if status("login", "status") != b"Logged in using ChatGPT":
            raise Rejected("请使用 ChatGPT 登录 Codex，不能用 API 密钥")
        return exe, opts
    except (OSError, subprocess.SubprocessError):
        raise Rejected("无法确认 Codex 的 ChatGPT 登录，未转用 API") from None


def decode(raw, ctx):
    result = None
    started = done = False
    for line in raw.splitlines():
        event = json.loads(line)
        kind = event["type"]
        if done:
            raise ValueError()
        if kind == "thread.started" and not started:
            continue
        if kind == "turn.started" and not started:
            started = True
        elif kind == "turn.completed" and started:
            done = True
        elif kind in ("item.started", "item.updated", "item.completed") and started:
            item = event["item"]
            if item["type"] == "reasoning":
                continue
            if item["type"] != "agent_message":
                raise ValueError()
            if kind == "item.completed" and item.get("phase") != "commentary":
                result = item["text"]
        else:
            raise ValueError()
    if not done or not result:
        raise ValueError()
    return parse(result, ctx)


class Client:
    def __init__(self):
        self.running = {}

    async def send(self, sid, tid, ctx, emit):
        exe, opts = await asyncio.to_thread(check_login)
        proc = await asyncio.create_subprocess_exec(
            exe, *OPTIONS, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, **opts)
        key = (sid, tid)
        self.running[key] = proc
        try:
            raw, _ = await proc.communicate(prompt(CODEX, ctx).encode("utf-8"))
            if proc.returncode or len(raw) > 2000000:
                raise ValueError()
            emit(dict(type="completed", item=decode(raw, ctx)))
        finally:
            await self.cancel(sid, tid)

    async def cancel(self, sid, tid):
        proc = self.running.pop((sid, tid), None)
        if proc and proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
            return True
        return False

    async def close_session(self, sid):
        for session, tid in list(self.running):
            if sid == session:
                await self.cancel(sid, tid)


def adapter():
    return EventClientAdapter(SPEC, Client())
