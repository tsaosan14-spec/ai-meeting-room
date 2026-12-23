"""仅通过 Windows 官方 Antigravity CLI 的个人订阅通道单次请教。"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess

from acp_client import AcpClient
from adapters import Capabilities, EventClientAdapter, MemberSpec, Pricing
from providers import Rejected, NEON

ROOT = Path(__file__).resolve().parent / "reports" / "antigravity"
EXE = ROOT / "1.6.1" / "agy.exe"
WORK = ROOT / "empty"
MODEL = "gemini-4-neon-high"
# Google 官方 Windows x64 1.6.1 清单的公开校验值。升级后须重新核验。
DIGEST = ("1bc7d46da13a31c3520b108b31409274403a8dcb54266cd72e83e7415d5803d2"
          "542364e1880f0ddb51aa8de537a6e989bc4f0265a854c127e3ef2d5cfa31c410")
SETTINGS = {"useG1Credits": False, "modelProvider": "",
            "permissions": {"deny": ["command(*)", "read_file(*)", "write_file(*)", "read_url(*)"]}}
PROFILE = ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME")
SPEC = MemberSpec(id="acp:antigravity", name=NEON, model=MODEL,
                  provider="google", client="acp-stdio", pricing=Pricing(mode="unknown"),
                  capabilities=Capabilities(streaming=True, cancellable=True))


def check_install():
    if not EXE.is_file() or EXE.resolve() != EXE:
        raise Rejected("未找到项目内指定版本的 Antigravity CLI")
    with EXE.open("rb") as f:
        if hashlib.file_digest(f, "sha512").hexdigest() != DIGEST:
            raise Rejected("Antigravity CLI 校验失败，未启动")
    WORK.mkdir(exist_ok=True)
    if WORK.resolve() != WORK or any(WORK.iterdir()):
        raise Rejected("专用工作目录必须为空，请检查后再试")


def metadata(*args):
    env = {k: os.environ[k] for k in (*PROFILE, "SYSTEMROOT", "WINDIR", "TEMP", "TMP") if k in os.environ}
    result = subprocess.run([str(EXE), *args], cwd=WORK, env=env, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=25,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise Rejected("无法确认 Antigravity 登录或额度，请检查官方 CLI")
    return (result.stdout + result.stderr).decode("utf8", "replace")


def identity():
    login = metadata("login", "--status")
    if "(Google OAuth)" not in login:
        raise Rejected("仅支持 Google 个人账号登录，未调用模型")
    return login.strip().casefold()


def pin_account():
    """仅由本人在本机确认套餐后主动绑定。保存随机盐与摘要，不保存邮箱。"""
    check_install()
    salt = os.urandom(32)
    digest = hashlib.sha256(salt + identity().encode()).digest()
    with (ROOT / "meeting-account.pin").open("xb") as f:
        f.write(salt + digest)


def verify_account(*, meeting=False):
    check_install()
    login = identity()
    if meeting:
        pin = ROOT / "meeting-account.pin"
        if not pin.is_file():
            raise Rejected("请先在本机绑定已确认的 Google AI Pro 账号")
        saved = pin.read_bytes()
        if len(saved) != 64 or saved[32:] != hashlib.sha256(saved[:32] + login.encode()).digest():
            raise Rejected("当前 Google 账号与绑定的订阅账号不同，未派发本轮")


def status():
    """仅在用户手动点击查询时读取余额。"""
    verify_account()
    data = json.loads(metadata("usage", "--json"))["command"]["data"]
    buckets = {b["id"]: b["remaining_fraction"] for g in data["groups"]
               for b in g["buckets"] if b["id"] in ("gemini-weekly", "gemini-5h")}
    if len(buckets) != 2 or not all(type(v) in (int, float) and 0 <= v <= 1 for v in buckets.values()):
        raise Rejected("无法核实 Gemini 套餐剩余额度")
    return {"week": buckets["gemini-weekly"], "hours": buckets["gemini-5h"]}


async def require_account():
    try:
        await asyncio.to_thread(verify_account, meeting=True)
    except Rejected:
        raise
    except Exception:
        raise Rejected("无法核实 Neon 绑定账号，已停止，不转用 API") from None


def adapter(*, timeout=None):
    command = [str(EXE), "--settings", json.dumps(SETTINGS), "acp",
               "--disable-telemetry", "--include-default-customizations=false", "--sandbox"]
    client = AcpClient(command, WORK, MODEL, timeout=timeout, google_profile=True)
    return EventClientAdapter(SPEC, client)


async def ask(question):
    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        raise Rejected("请输入 1 至 2000 字的问题")
    await require_account()
    member = adapter(timeout=75)
    session = member.open_session("single")
    try:
        result = await member.send(session, dict(original=question, topic=question, independent=True,
                                                note="", public=[], materials=[]))
        if not result.item:
            raise Rejected("Antigravity 未返回有效答复，可能已消耗订阅额度，未重试")
        return {k: result.item[k] for k in ("text", "basis", "doubt", "action")}
    finally:
        await member.close_session(session)
