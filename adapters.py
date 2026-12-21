"""最小统一成员接入层：区分模型、供应商、客户端、成员配置与独立会话。"""
import asyncio
from copy import deepcopy
from dataclasses import dataclass, field
import uuid

from model_client import D, G, P, RATES


class IsolationError(RuntimeError):
    """执行端无法保证独立会话隔离时抛出。"""


@dataclass(frozen=True)
class Permissions:
    """成员权限边界，默认关闭所有本地、终端、联网与写入能力。"""
    files: bool = False
    terminal: bool = False
    network: bool = False
    write: bool = False

    def allows(self, tool: str) -> bool:
        """仅明确授权的权限类型返回 True，未识别或未授权一律拒绝。"""
        mapping = {
            "files": self.files,
            "file": self.files,
            "read_file": self.files,
            "terminal": self.terminal,
            "shell": self.terminal,
            "exec": self.terminal,
            "network": self.network,
            "web": self.network,
            "write": self.write,
            "write_file": self.write,
        }
        return mapping.get(str(tool).strip().lower(), False) is True


@dataclass(frozen=True)
class Pricing:
    """成员计价声明。未知费用绝不按 0 元处理，且禁止自动回退到付费 API。"""
    mode: str = "free"  # "free" | "metered" | "unknown"
    rates: tuple[int, int] | None = None
    fallback_to_paid: bool = False

    def __post_init__(self):
        if self.mode not in ("free", "metered", "unknown"):
            raise ValueError("不支持的计价模式")
        if self.mode == "metered" and (not self.rates or len(self.rates) != 2):
            raise ValueError("按量计费必须提供输入输出单价")
        if self.fallback_to_paid:
            raise ValueError("禁止自动回退到付费接口")

    def estimate(self, incoming: int | None, outgoing: int | None) -> int | None:
        """按百万分之一元估算费用；费用未知时返回 None，绝不返回 0。"""
        if self.mode == "free":
            return 0
        if self.mode == "unknown":
            return None
        if type(incoming) is not int or type(outgoing) is not int or incoming < 0 or outgoing < 0:
            return None
        a, b = self.rates
        return incoming * a + outgoing * b


@dataclass(frozen=True)
class Capabilities:
    """执行端能力声明。不支持独立会话隔离的执行端会被自动禁用。"""
    isolated_session: bool = True
    streaming: bool = False
    cancellable: bool = True
    reports_usage: bool = False


@dataclass(frozen=True)
class MemberSpec:
    """统一成员声明，显式区分稳定 ID、展示名、底层模型、供应商与客户端。"""
    id: str
    name: str
    model: str
    provider: str
    client: str
    capabilities: Capabilities = field(default_factory=Capabilities)
    pricing: Pricing = field(default_factory=Pricing)
    permissions: Permissions = field(default_factory=Permissions)
    enabled: bool = True

    @property
    def usable(self) -> bool:
        """仅在启用且满足独立会话隔离要求时允许派发。"""
        return bool(self.enabled and self.capabilities.isolated_session)

    def public_info(self) -> dict:
        """可安全展示给界面的成员摘要，不包含任何密钥或凭据。"""
        return {
            "id": self.id,
            "name": self.name,
            "model": self.model,
            "provider": self.provider,
            "client": self.client,
            "enabled": self.enabled,
            "usable": self.usable,
            "isolated_session": self.capabilities.isolated_session,
            "streaming": self.capabilities.streaming,
            "cancellable": self.capabilities.cancellable,
            "reports_usage": self.capabilities.reports_usage,
            "pricing": self.pricing.mode,
            "permissions": {
                "files": self.permissions.files,
                "terminal": self.permissions.terminal,
                "network": self.permissions.network,
                "write": self.permissions.write,
            },
        }


@dataclass(frozen=True)
class Event:
    """所有成员接入端统一映射出的生命周期事件。"""
    kind: str
    session_id: str
    member_id: str
    turn_id: str = ""
    payload: dict = field(default_factory=dict)


@dataclass
class SessionHandle:
    """绑定单一会议与单一成员的独立会话句柄，防止跨会议或跨成员串上下文。"""
    session_id: str
    meeting_id: str
    member_id: str
    closed: bool = False
    events: list[Event] = field(default_factory=list)
    active_turns: set[str] = field(default_factory=set)
    finished_turns: set[str] = field(default_factory=set)
    cancelled_turns: set[str] = field(default_factory=set)
    cancel_dispatched: set[str] = field(default_factory=set)
    settled_turns: set[str] = field(default_factory=set)

    def emit(self, kind: str, turn_id: str = "", **payload) -> Event:
        event = Event(
            kind=kind,
            session_id=self.session_id,
            member_id=self.member_id,
            turn_id=turn_id,
            payload=payload,
        )
        self.events.append(event)
        return event


@dataclass
class TurnResult:
    """单次发言回合的统一返回结果。"""
    item: dict | None
    status: str
    usage: dict | None = None
    cancel_confirmed: bool = False
    events: list[Event] = field(default_factory=list)


class MemberAdapter:
    """统一成员接入基类：屏蔽本地函数、HTTP API 与外部 Agent 客户端差异。"""

    def __init__(self, spec: MemberSpec):
        self.spec = spec
        self.ledger: list[dict] = []

    def open_session(self, meeting_id: str) -> SessionHandle:
        if not self.spec.capabilities.isolated_session:
            raise IsolationError(f"成员 {self.spec.name} 无法提供独立会话隔离，已禁用")
        if not self.spec.enabled:
            raise IsolationError(f"成员 {self.spec.name} 已停用")
        sid = f"{meeting_id}:{self.spec.id}:{uuid.uuid4().hex[:8]}"
        session = SessionHandle(session_id=sid, meeting_id=meeting_id, member_id=self.spec.id)
        session.emit("session_opened", model=self.spec.model, provider=self.spec.provider)
        return session

    def check_permission(self, session: SessionHandle, turn_id: str, tool: str, detail: str = "") -> bool:
        """校验工具权限请求。模型内容不得修改权限边界，未授权一律默认拒绝。"""
        session.emit("permission_request", turn_id=turn_id, tool=tool, detail=detail)
        if self.spec.permissions.allows(tool):
            return True
        session.emit("permission_denied", turn_id=turn_id, tool=tool, reason="未授权默认拒绝")
        return False

    def record_usage(self, session: SessionHandle, turn_id: str, status: str,
                     incoming: int | None = None, outgoing: int | None = None) -> dict | None:
        """幂等入账：同一回合只结算一次；取消后的迟到回复不入账；未知费用记为 None。"""
        if turn_id in session.cancelled_turns or turn_id in session.settled_turns:
            return None
        session.settled_turns.add(turn_id)
        estimated = self.spec.pricing.estimate(incoming, outgoing)
        row = {
            "turn_id": turn_id,
            "member_id": self.spec.id,
            "model": self.spec.model,
            "status": status,
            "pricing": self.spec.pricing.mode,
            "estimated": estimated,
        }
        if type(incoming) is int and incoming >= 0:
            row["input"] = incoming
        if type(outgoing) is int and outgoing >= 0:
            row["output"] = outgoing
        self.ledger.append(row)
        return row

    async def send(self, session: SessionHandle, ctx: dict, *, job=None, turn_id: str = "") -> TurnResult:
        raise NotImplementedError

    async def cancel(self, session: SessionHandle, turn_id: str) -> bool:
        """请求取消回合。返回 True 表示对方确认已取消，False 表示仅本地停止派发。"""
        session.cancelled_turns.add(turn_id)
        session.active_turns.discard(turn_id)
        if turn_id in session.cancel_dispatched:
            return False
        session.cancel_dispatched.add(turn_id)
        session.emit("cancel_requested", turn_id=turn_id)
        return False

    async def close_session(self, session: SessionHandle) -> None:
        if not session.closed:
            session.closed = True
            session.active_turns.clear()
            session.emit("closed")


class LocalMemberAdapter(MemberAdapter):
    """将离线模拟函数或本地异步成员接入统一接口。"""

    def __init__(self, name: str, fn, *, member_id: str | None = None,
                 model: str = "offline-demo", provider: str = "local-demo"):
        spec = MemberSpec(
            id=member_id or f"local:{name}",
            name=name,
            model=model,
            provider=provider,
            client="local-fn",
            capabilities=Capabilities(
                isolated_session=True,
                streaming=False,
                cancellable=True,
                reports_usage=False,
            ),
            pricing=Pricing(mode="free"),
            permissions=Permissions(),
        )
        super().__init__(spec)
        self._fn = fn

    async def send(self, session: SessionHandle, ctx: dict, *, job=None, turn_id: str = "") -> TurnResult:
        turn_id = turn_id or uuid.uuid4().hex[:12]
        start_idx = len(session.events)
        if session.closed:
            session.emit("failed", turn_id=turn_id, reason="会话已关闭")
            return TurnResult(None, "会话已关闭", events=session.events[start_idx:])
        session.active_turns.add(turn_id)
        session.emit("sent", turn_id=turn_id, independent=bool(ctx.get("independent")))
        try:
            if not callable(self._fn):
                raise TypeError("成员回调不可调用")
            item = await self._fn(deepcopy(ctx))
            if turn_id in session.cancelled_turns:
                return TurnResult(None, "对方已确认取消", cancel_confirmed=True,
                                  events=session.events[start_idx:])
            session.active_turns.discard(turn_id)
            session.finished_turns.add(turn_id)
            status = "完成" if item else "无补充"
            session.emit("completed", turn_id=turn_id, status=status)
            return TurnResult(item, status, events=session.events[start_idx:])
        except asyncio.CancelledError:
            await self.cancel(session, turn_id)
            raise
        except Exception:
            session.active_turns.discard(turn_id)
            session.finished_turns.add(turn_id)
            session.emit("failed", turn_id=turn_id, reason="本地成员异常")
            return TurnResult(None, "连接异常", events=session.events[start_idx:])

    async def cancel(self, session: SessionHandle, turn_id: str) -> bool:
        session.cancelled_turns.add(turn_id)
        session.active_turns.discard(turn_id)
        if turn_id not in session.cancel_dispatched:
            session.cancel_dispatched.add(turn_id)
            session.emit("cancel_confirmed", turn_id=turn_id)
            session.emit("cancelled", turn_id=turn_id, confirmed=True)
        return True


def _provider_for_model(model: str) -> str:
    if model == G:
        return "google"
    if model in (D, P):
        return "deepseek"
    return "custom"


class MeterMemberAdapter(MemberAdapter):
    """将现有 DeepSeek / Gemini HTTP 计量通道接入统一接口，保持旧报价与恢复兼容。"""

    def __init__(self, model: str, meter):
        rates = RATES.get(model)
        pricing = Pricing(mode="metered", rates=rates) if rates else Pricing(mode="unknown")
        spec = MemberSpec(
            id=f"meter:{model}",
            name=model,
            model=model,
            provider=_provider_for_model(model),
            client="http-api",
            capabilities=Capabilities(
                isolated_session=True,
                streaming=False,
                cancellable=False,  # 同步 HTTPS 发出后无法确认远端是否已取消扣费
                reports_usage=True,
            ),
            pricing=pricing,
            permissions=Permissions(),
        )
        super().__init__(spec)
        self._meter = meter

    async def send(self, session: SessionHandle, ctx: dict, *, job=None, turn_id: str = "") -> TurnResult:
        turn_id = turn_id or uuid.uuid4().hex[:12]
        start_idx = len(session.events)
        if session.closed:
            session.emit("failed", turn_id=turn_id, reason="会话已关闭")
            return TurnResult(None, "会话已关闭", events=session.events[start_idx:])
        session.active_turns.add(turn_id)
        session.emit("sent", turn_id=turn_id, independent=bool(ctx.get("independent")))
        try:
            item = await self._meter.reply(self.spec.model, ctx, job)
            if turn_id in session.cancelled_turns:
                return TurnResult(None, "停止等待，扣费未知", cancel_confirmed=False,
                                  events=session.events[start_idx:])
            session.active_turns.discard(turn_id)
            session.finished_turns.add(turn_id)
            row = job[1] if isinstance(job, tuple) and len(job) == 2 else {}
            status = row.get("status", "完成" if item else "连接异常")
            if item is None:
                session.emit("failed", turn_id=turn_id, status=status)
            else:
                session.emit("completed", turn_id=turn_id, status=status)
            usage = None
            if "estimated" in row:
                usage = {
                    "input": row.get("input"),
                    "output": row.get("output"),
                    "estimated": row.get("estimated"),
                }
            return TurnResult(item, status, usage=usage, events=session.events[start_idx:])
        except asyncio.CancelledError:
            await self.cancel(session, turn_id)
            raise

    async def cancel(self, session: SessionHandle, turn_id: str) -> bool:
        session.cancelled_turns.add(turn_id)
        session.active_turns.discard(turn_id)
        if turn_id not in session.cancel_dispatched:
            session.cancel_dispatched.add(turn_id)
            # 仅本地停止派发/等待，无法确认远端是否已取消
            session.emit("cancel_requested", turn_id=turn_id, confirmed=False)
            session.emit("cancelled", turn_id=turn_id, confirmed=False)
        return False


class EventClientAdapter(MemberAdapter):
    """面向官方或模拟 Agent 客户端的事件驱动统一适配器。

    客户端协议约定：
    - open_session(session_id, meeting_id, spec) -> None (可选异步或同步)
    - send(session_id, turn_id, ctx, on_event) -> None (异步，推送事件字典给 on_event)
    - cancel(session_id, turn_id) -> bool (异步，True 表示对方确认已取消)
    - close_session(session_id) -> None (可选异步或同步)
    - reject_permission(session_id, turn_id, tool, reason) -> None (可选)
    """

    def __init__(self, spec: MemberSpec, client):
        super().__init__(spec)
        self._client = client
        self._opened: set[str] = set()

    async def _maybe_await(self, value):
        if asyncio.iscoroutine(value):
            return await value
        return value

    async def send(self, session: SessionHandle, ctx: dict, *, job=None, turn_id: str = "") -> TurnResult:
        turn_id = turn_id or uuid.uuid4().hex[:12]
        start_idx = len(session.events)
        if not self.spec.usable:
            session.emit("failed", turn_id=turn_id, reason="成员未启用或不支持会话隔离")
            return TurnResult(None, "隔离未就绪，已禁用", events=session.events[start_idx:])
        if session.closed:
            session.emit("failed", turn_id=turn_id, reason="会话已关闭")
            return TurnResult(None, "会话已关闭", events=session.events[start_idx:])

        if session.session_id not in self._opened:
            opener = getattr(self._client, "open_session", None)
            if opener:
                await self._maybe_await(opener(session.session_id, session.meeting_id, self.spec))
            self._opened.add(session.session_id)

        session.active_turns.add(turn_id)
        session.emit("sent", turn_id=turn_id, independent=bool(ctx.get("independent")))

        state = {
            "completed": False,
            "failed": False,
            "item": None,
            "status": "回复不完整",
            "usage": None,
            "chunks": [],
        }

        current_task = asyncio.current_task()

        def on_event(raw: dict):
            # 取消（含协程正在取消中）或已终结回合后收到的任何迟到/重复事件一律丢弃，绝不重复入账。
            cancelling = current_task is not None and getattr(current_task, "cancelling", lambda: 0)() > 0
            if cancelling or turn_id in session.cancelled_turns or turn_id in session.finished_turns:
                return
            if state["completed"] or state["failed"]:
                return
            kind = str(raw.get("type", "")).strip().lower()
            if kind == "delta":
                piece = str(raw.get("text", ""))
                state["chunks"].append(piece)
                session.emit("delta", turn_id=turn_id, length=len(piece))
            elif kind == "permission_request":
                tool = str(raw.get("tool", "unknown"))
                detail = str(raw.get("detail", ""))
                allowed = self.check_permission(session, turn_id, tool, detail)
                if not allowed:
                    rejector = getattr(self._client, "reject_permission", None)
                    if rejector:
                        rejector(session.session_id, turn_id, tool, "未授权默认拒绝")
            elif kind == "completed":
                state["completed"] = True
                item = raw.get("item")
                if not isinstance(item, dict) and state["chunks"]:
                    item = {"text": "".join(state["chunks"]).strip(), "gain": 1}
                state["item"] = item if isinstance(item, dict) else None
                usage_raw = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
                inc = usage_raw.get("input")
                out = usage_raw.get("output")
                status = "完成" if state["item"] and state["item"].get("gain", 1) else "无补充"
                state["status"] = status
                state["usage"] = self.record_usage(session, turn_id, status, inc, out)
                session.emit("completed", turn_id=turn_id, status=status)
            elif kind in ("failed", "disconnected", "error"):
                state["failed"] = True
                reason = str(raw.get("reason", "连接断开"))
                state["status"] = reason
                session.emit("failed", turn_id=turn_id, reason=reason)

        try:
            await self._client.send(session.session_id, turn_id, deepcopy(ctx), on_event)
            if turn_id in session.cancelled_turns:
                return TurnResult(None, "停止等待，扣费未知", events=session.events[start_idx:])
            session.active_turns.discard(turn_id)
            session.finished_turns.add(turn_id)
            if not state["completed"] and not state["failed"]:
                state["status"] = "回复不完整"
                session.emit("failed", turn_id=turn_id, reason="回复不完整")
            return TurnResult(
                item=state["item"] if state["completed"] else None,
                status=state["status"],
                usage=state["usage"],
                events=session.events[start_idx:],
            )
        except asyncio.CancelledError:
            confirmed = await self.cancel(session, turn_id)
            session.emit("cancelled", turn_id=turn_id, confirmed=confirmed)
            raise
        except TimeoutError:
            session.active_turns.discard(turn_id)
            session.finished_turns.add(turn_id)
            session.emit("failed", turn_id=turn_id, reason="超时")
            return TurnResult(None, "超时", events=session.events[start_idx:])
        except Exception:
            session.active_turns.discard(turn_id)
            session.finished_turns.add(turn_id)
            session.emit("failed", turn_id=turn_id, reason="连接异常")
            return TurnResult(None, "连接异常", events=session.events[start_idx:])

    async def cancel(self, session: SessionHandle, turn_id: str) -> bool:
        session.cancelled_turns.add(turn_id)
        session.active_turns.discard(turn_id)
        if turn_id in session.cancel_dispatched:
            return False
        session.cancel_dispatched.add(turn_id)
        session.emit("cancel_requested", turn_id=turn_id)
        confirmed = False
        canceller = getattr(self._client, "cancel", None)
        if canceller and self.spec.capabilities.cancellable:
            try:
                confirmed = bool(await self._maybe_await(canceller(session.session_id, turn_id)))
            except Exception:
                confirmed = False
        if confirmed:
            session.emit("cancel_confirmed", turn_id=turn_id)
        return confirmed

    async def close_session(self, session: SessionHandle) -> None:
        if not session.closed:
            closer = getattr(self._client, "close_session", None)
            if closer and session.session_id in self._opened:
                try:
                    await self._maybe_await(closer(session.session_id))
                except Exception:
                    pass
            self._opened.discard(session.session_id)
            await super().close_session(session)


def adapt_member(name: str, target, meter=None) -> MemberAdapter:
    """将任意旧成员定义（Meter 模型、本地异步函数、已有适配器）统一包装为 MemberAdapter。"""
    if isinstance(target, MemberAdapter):
        return target
    if meter is not None:
        return MeterMemberAdapter(name, meter)
    return LocalMemberAdapter(name, target)
