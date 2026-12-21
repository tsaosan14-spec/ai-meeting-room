"""独立判断区与公开讨论区分离。只有公开事件可进入报告。"""
import asyncio
import time
import uuid
from providers import Rejected
import adapters
import brainstorm
import scheduler
import tiers
import secretary
import storage
from copy import deepcopy


class Council:
    def __init__(self, members, folder=None, wait=1.8, timeout=None, meter=None, evidence=None):
        self.pace = "legacy"
        self.rounds = 0
        self.last_speaker = ""
        self.storm = False
        self.followups = 0
        self.idea_step = 0
        self.persist = False
        self.recovering = False
        self.warning = ""
        self.revision = 0
        self.meter=meter
        self.evidence=evidence or []
        self.unavailable=set()
        self.researching=False
        self.mode="正式讨论" if meter else "离线演练"
        # 正式讨论默认对模型匿名展示他人身份，避免权威锚定；用户侧仍保留真实姓名与原话编号。
        self.anonymous_review = bool(meter)
        if isinstance(members, (list, tuple)):
            members = {m.spec.name: m for m in members}
        self.members = members
        self._adapters = {}
        self._sessions = {}
        self.folder, self.wait, self.timeout = folder, wait, timeout
        self.log, self.pending, self.ready = [], [], []
        self.task = None
        self.sid = self.question = self.topic = self.reason = self.saved = ""
        self.version = self.calls = self.limit = 0
        self.phase = "待开始"
        self.gate = asyncio.Event()
        self.gate.set()

    @property
    def tier(self):
        return self.meter.tier if self.meter else None

    @property
    def opening(self):
        return self.meter.opening() if self.meter else tuple(self.members)

    @property
    def short_cycle(self):
        return self.tier == "economy"

    @property
    def auto_followups(self):
        """分档自动讨论的默认后续发言次数：节省 1+2=3、均衡 2+1=3、深度 2+3=5。"""
        return {"economy": 2, "balanced": 1, "deep": 3}.get(self.tier, 3)

    @property
    def active(self):
        return self.phase in ("独立判断","自由讨论","证据复核","等你继续")

    def adapter_for(self, name):
        """返回指定成员的统一接入适配器，自动兼容旧版函数、Meter 模型与新适配器。"""
        target = self.members.get(name)
        if isinstance(target, adapters.MemberAdapter):
            self._adapters[name] = target
            return target
        cached = self._adapters.get(name)
        if cached is not None:
            if self.meter is not None and isinstance(cached, adapters.MeterMemberAdapter) and cached._meter is self.meter:
                return cached
            if self.meter is None and isinstance(cached, adapters.LocalMemberAdapter) and cached._fn is target:
                return cached
        adapter = adapters.adapt_member(name, target, self.meter)
        self._adapters[name] = adapter
        return adapter

    def session_for(self, name):
        """按 (会议 sid, 成员名) 获取独立会话，确保不同会议和不同成员绝不串上下文。"""
        meeting_id = self.sid or "init"
        key = (meeting_id, name)
        session = self._sessions.get(key)
        if session is None or session.closed:
            session = self.adapter_for(name).open_session(meeting_id)
            self._sessions[key] = session
        return session

    def close_sessions(self):
        """结束会议或切换新场次时关闭并清理当前已打开的成员会话。"""
        sessions = list(self._sessions.items())
        self._sessions.clear()
        for (_, name), session in sessions:
            if session.closed:
                continue
            adapter = self._adapters.get(name)
            if adapter is None:
                session.closed = True
                continue
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(adapter.close_session(session))
            except RuntimeError:
                session.closed = True
                session.active_turns.clear()
                session.emit("closed")

    def member_specs(self):
        """返回所有成员的公开能力、计价与权限声明（不含密钥）。"""
        return [self.adapter_for(n).spec.public_info() for n in self.members]

    def add(self, name, kind, text, **fields):
        if kind=="观点" and self.meter:
            refs=fields.get("refs",[])
            quotes=fields.get("quotes",{})
            fields["reason_simple"]=fields["basis"]
            if refs:
                fields["basis"]="【引用 "+", ".join(refs)+" · 待核实】"+fields["basis"]
            for ref,quote in quotes.items():
                fields["basis"]+=f"\n{ref} 原文匹配 · “{quote}”"
        self.log.append(dict(id=len(self.log)+1, name=name, kind=kind, text=text,
                             version=self.version, phase=self.phase, **fields))

    def report(self):
        return secretary.summarize(self.log, self.version)

    def markdown(self):
        return secretary.markdown(self)

    def checkpoint(self):
        if not self.persist or not self.folder:
            return
        try:
            data = {}
            if self.active or not self.saved:
                data = dict(schema=1, followups=self.followups, storm=self.storm, idea_step=self.idea_step, pace=self.pace, rounds=self.rounds, last_speaker=self.last_speaker, sid=self.sid, version=self.version, revision=self.revision,
                            question=self.question, topic=self.topic, log=self.log,
                            phase=self.phase, calls=self.calls, limit=self.limit,
                            pending=self.pending, evidence=self.evidence, names=list(self.members),
                            seconds=self.remaining() if self.active else 0,
                            budget=self.meter.public(False) if self.meter else None)
            storage.save_progress(self.folder, data)
            self.warning = ""
        except (OSError, ValueError, TypeError):
            self.warning = "进度保存失败，请先导出报告。"

    def set_timer(self, seconds):
        # None 表示不限时。旧记录的 0 表示已到期，不能混用。
        self.deadline = None if seconds is None else time.monotonic() + seconds

    def remaining(self):
        if self.recovering or self.phase == "等你继续":
            return self.remaining_seconds
        return None if self.deadline is None else max(0, int(self.deadline - time.monotonic()))

    def restore(self, data):
        for field in ("sid","version","revision","question","topic","log","calls",
                      "limit","pending","evidence"):
            setattr(self, field, data[field])
        for entry in self.log:
            if entry.get("kind") == "观点" and "basis" in entry:
                entry["basis"] = entry["basis"].removeprefix("【模型推断 · 未核实】")
        self.phase = "独立判断" if data["phase"] == "独立判断" else "自由讨论"
        self.followups = data.get("followups",0)
        self.storm = data.get("storm") is True
        self.idea_step = int(data.get("idea_step", 0))
        self.pace = data.get("pace", "legacy")
        self.rounds = data.get("rounds", 0)
        self.last_speaker = data.get("last_speaker", "")
        if data["phase"] == "等你继续":
            self.phase = "等你继续"
        self.remaining_seconds = data["seconds"]
        self.recovering = True
        self.gate.clear()
        self.revision += 1
        self.add("秘书", "恢复", "已找回上次公开的讨论。中断时未公开的回答不保留，已预留的费用不退回。")
        if data["phase"] == "证据复核":
            self.add("秘书", "未决", "上次检查材料时中断了，尚未得到结果。")
        self.report()
        self.markdown()

    def restart(self, keys):
        if not self.recovering:
            raise Rejected("当前没有待恢复的讨论")
        required = len(self.opening) if self.phase == "独立判断" else 1
        if self.calls + required > self.limit or (self.remaining_seconds is not None and self.remaining_seconds < 1):
            raise Rejected("剩余时间或次数不够，请结束并保存本场。")
        if self.meter:
            self.meter.keys = keys
        self.set_timer(self.remaining_seconds)
        self.recovering = False
        self.revision += 1
        self.gate.set()
        self.checkpoint()
        if self.phase != "等你继续":
            self.task = asyncio.create_task(scheduler.run(self, self.sid, self.version))
        return self.state()

    def wait_for_host(self, message):
        self.remaining_seconds = self.remaining()
        if self.remaining_seconds == 0:
            return self.finish("达到时间上限")
        self.phase = "等你继续"
        self.reason = message
        self.rounds = 0
        self.pace = "manual"
        self.revision += 1
        self.checkpoint()

    def continue_rounds(self, count):
        if self.phase != "等你继续" or self.recovering:
            raise Rejected("请在本轮结束后再开启下一轮")
        if type(count) is not int or not 1 <= count <= min(10, self.limit-self.calls):
            raise Rejected("请选择 1 到 10 轮，且不能超过剩余调用次数")
        self.set_timer(self.remaining_seconds)
        self.phase, self.reason = "自由讨论", ""
        self.rounds = count
        self.task = asyncio.create_task(scheduler.run(self, self.sid, self.version))

    def state(self):
        return deepcopy(dict(opening=len(self.opening),followups=self.followups,storm=self.storm, nextIdea=(tiers.STEPS if self.short_cycle else brainstorm.STAGES)[(self.idea_step + int(self.short_cycle)) % 3], pace=self.pace,rounds=self.rounds,revision=self.revision,recovering=self.recovering,warning=self.warning,mode=self.mode,evidence=self.evidence,researching=self.researching,
            budget=self.meter.public(self.phase=="独立判断") if self.meter else None,sid=self.sid,version=self.version,active=self.active,
            phase=self.phase,paused=not self.gate.is_set(),question=self.question,
            topic=self.topic,reason=self.reason,ready=self.ready,names=list(self.members),
            calls=self.calls,limit=self.limit,saved=self.saved,log=self.log,
            left=self.remaining() if self.active else 0,
            report=self.report(),pending=len(self.pending)))

    def finish(self, reason):
        if self.task and self.task is not asyncio.current_task():
            self.task.cancel()
        self.close_sessions()
        self.recovering=False
        self.phase,self.reason,self.ready="已结束",reason,[]
        if self.meter:
            self.meter.keys.clear()
            self.researching=False
            for row in self.meter.ledger:
                if row["status"]=="等待返回":
                    row["status"]="停止等待，扣费未知"
        self.gate.set()
        for n,t in self.pending:
            self.add("我","未处理",n+" "+t)
        self.pending.clear()
        if self.folder:
            try:
                self.saved=storage.save_report(self.folder, self.sid, self.markdown())
            except OSError:
                self.reason+=" · 归档失败，请导出报告"

        self.checkpoint()

    def begin(self):
        if self.meter:
            self.meter.blind_reserve=self.meter.reserved
        self.followups = 0
        self.idea_step = 0
        self.rounds, self.last_speaker, self.reason = 0, "", ""
        self.phase,self.ready="独立判断",[]
        self.unavailable.clear()
        self.add("我","议题",self.topic)
        self.task=asyncio.create_task(scheduler.run(self,self.sid,self.version))

    def command(self,op,text="",name="",topic="",limit=18,seconds=None,**kw):
        if op=="state":
            return self.state()
        if (kw.get("sid",""),kw.get("version",0))!=(self.sid,self.version):
            raise ValueError("议题已更新，请刷新")
        if op=="export":
            return {"markdown":self.markdown()}
        text=text.strip()
        if op in ("start","turn","input") and not 1<=len(text)<=4000:
            raise ValueError("请输入 1 至 4000 字")
        if name and name not in self.members:
            raise ValueError("成员不存在")
        if op=="start":
            if self.active:
                raise ValueError("请先结束当前讨论")
            if not len(self.members)<=limit<=36 or (seconds is not None and (type(seconds) is not int or not 10<=seconds<=900)):
                raise ValueError("请核对调用次数和时间上限")
            self.storm = kw.get("storm") is True
            self.pace = kw.get("pace", "legacy")
            if self.pace not in ("manual","auto","legacy"):
                raise Rejected("请选择讨论节奏")
            self.sid=uuid.uuid4().hex
            self.close_sessions()
            self.log,self.pending=[],[]
            self.unavailable.clear()
            self.version,self.calls,self.limit=1,0,limit
            self.set_timer(seconds)
            self.reason=self.saved=""
            self.gate.set()
            self.question,self.topic=text,topic.strip()[:4000] or text
            self.add("我","原始问题",text)
            self.begin()
        elif not self.active:
            raise ValueError("讨论已经结束")
        elif op=="end":
            if text:
                self.add("我","最终决定",text[:4000])
            self.finish("主持人结束，未公开的提交已排除")
        elif self.recovering:
            raise Rejected("请先恢复或结束上次讨论")
        elif op=="storm":
            if type(kw.get("enabled")) is not bool:
                raise Rejected("请选择是否开启头脑风暴")
            self.storm = kw["enabled"]
        elif op=="next":
            if len(text) > 4000:
                raise Rejected("补充内容最多 4000 字")
            self.continue_rounds(kw.get("rounds", 1))
            if name or text:
                self.pending.append((name,text))
        elif self.phase == "等你继续" and op in ("pause", "resume"):
            raise Rejected("会议正在等你，请点击下一轮")
        elif op=="pause":
            self.gate.clear()
        elif op=="resume":
            self.gate.set()
        elif op=="input":
            if len(self.pending) >= 30:
                raise Rejected("待处理的消息太多，请等团队回复")
            if self.calls + len(self.pending) >= self.limit:
                raise Rejected("剩余次数不足，无法再接收插话")
            if self.phase == "等你继续":
                self.continue_rounds(1)
            self.pending.append((name,text))
        elif op=="turn":
            if self.calls+len(self.opening)>self.limit:
                raise ValueError("剩余调用不足一轮独立复评")
            if self.meter:
                ctx=dict(original=self.question,topic=text,independent=True,note="",materials=self.evidence,public=[])
                if self.meter.reserved+sum(x[2] for x in self.meter.plan(self.opening,ctx))>self.meter.cap:
                    raise Rejected("预算不足以开展复评，当前议题保持不变")
            if self.phase == "等你继续":
                self.set_timer(self.remaining_seconds)
            if self.task:
                self.task.cancel()
            for n,t in self.pending:
                self.add("我","转向前未处理",n+" "+t)
            self.pending.clear()
            self.researching=False
            self.version+=1
            self.topic=text
            self.begin()
        else:
            raise ValueError("未知操作")
        self.revision += 1
        if self.active:
            self.checkpoint()
        return self.state()
