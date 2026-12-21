"""调度独立提交、证据检查和后续发言。"""
import asyncio
import brainstorm
import tiers
import re
import uuid
from difflib import SequenceMatcher
from copy import deepcopy
from providers import D, G, P, NEON, CODEX, SUBSCRIPTIONS, Exhausted, Rejected
import antigravity_client


def _alias_map(room):
    """为匿名评审生成稳定的中性代号，仅对模型隐藏真实模型/成员身份。"""
    labels = {}
    for m in room.log:
        if m["version"] != room.version or m["kind"] != "观点":
            continue
        name = m["name"]
        if name not in labels:
            idx = len(labels)
            suffix = chr(ord("A") + idx) if idx < 26 else str(idx + 1)
            labels[name] = "观点方 " + suffix
    return labels


def public_context(room, note, plan=None):
    """只发送本版讨论需要的信息，避免把展示标记、重复引文送回模型。"""
    records = []
    aliases = _alias_map(room) if getattr(room, "anonymous_review", False) else {}
    history = room.log[:-1] if note else room.log
    for m in history:
        if m["version"] != room.version or m["kind"] not in ("观点","复核","插话","点名","未决"):
            continue
        entry = {k:m[k] for k in ("name","text","action","doubt","refs") if m.get(k)}
        if aliases:
            if m["kind"] == "观点":
                entry["name"] = aliases.get(m["name"], "观点方")
            elif m["name"] == "我":
                entry["name"] = "主持人"
        basis = m.get("reason_simple", m.get("basis"))
        if basis:
            entry["basis"] = basis
        if room.tier:
            entry.update(id=m["id"],kind=m["kind"])
        records.append(entry)
    if room.tier:
        return tiers.compact(records, room.tier, [p["id"] for p in (plan or {}).get("ideas",[])])
    for entry in records[:-4]:
        entry.pop("basis", None)
        entry.pop("doubt", None)
    return records[-12:]


def similar(a, b):
    if not a or not b:
        return False
    def clean(text):
        return re.sub(r"[\s，。！？、；,!?;]+", "", text.casefold())
    a, b = clean(a), clean(b)
    if a == b:
        return True
    # 数量、限制或立场发生变化时，保留可能改变决策的意见。
    important = r"\d+(?:\.\d+)?%?|[零一二三四五六七八九十百千万两不无否未别勿没非仅才禁停降增减高低大小多少上下正反可需应<>≤≥]"
    if re.findall(important, a) != re.findall(important, b):
        return False
    return SequenceMatcher(None, a, b).ratio() >= .83


_STOP_CHARS = set("的了在是和与可以吧吗呢啊把对让会能很更也都就先再而但从被向着过用为")


def _content_chars(text):
    clean = re.sub(r"[\s，。！？、；：,.!?;:（）()【】\[\]\"'“”]+", "", (text or "").casefold())
    return {ch for ch in clean if ch not in _STOP_CHARS}


def _dice(a, b):
    sa, sb = _content_chars(a), _content_chars(b)
    if not sa or not sb:
        return 0.0
    return (2.0 * len(sa & sb)) / (len(sa) + len(sb))


def _same_premise(old, item):
    """识别仅换措辞附和同一前提、却未带来新依据或新验证动作的重复发言。"""
    neg = r"[不无否未别勿没非禁停反]"
    num = r"\d+(?:\.\d+)?%?"
    old_text, new_text = old.get("text", ""), item.get("text", "")
    if re.findall(neg, old_text) != re.findall(neg, new_text):
        return False
    if re.findall(num, old_text) != re.findall(num, new_text):
        return False
    old_act, new_act = old.get("action", ""), item.get("action", "")
    if re.findall(num, old_act) != re.findall(num, new_act):
        return False
    if _dice(old_text, new_text) < 0.62:
        return False
    old_basis = old.get("reason_simple", old.get("basis", ""))
    new_basis = item.get("basis", "")
    if new_basis and old_basis and _dice(old_basis, new_basis) < 0.35:
        return False
    if new_act and old_act and _dice(old_act, new_act) < 0.55:
        return False
    return True


def repeated(room, item):
    for old in reversed(room.log):
        if old["version"] != room.version or old["kind"] != "观点":
            continue
        if set(item["refs"]) - set(old.get("refs", [])):
            continue
        if any(old.get("quotes", {}).get(k) != v for k,v in item["quotes"].items()):
            continue
        basis = old.get("reason_simple", old.get("basis", ""))
        strict_match = (
            similar(item["text"], old["text"])
            and (not item["basis"] or similar(basis, item["basis"]))
            and (not item["action"] or similar(old.get("action"), item["action"]))
        )
        if strict_match or _same_premise(old, item):
            return True
    return False


def host_constraints(room, note=""):
    """收集本版中所有主持人插话/点名要求，作为全场硬约束持续传给后续每一轮。"""
    items = []
    for m in room.log:
        if m["version"] != room.version or m["kind"] not in ("插话", "点名"):
            continue
        text = m.get("text", "").strip()
        if m["kind"] == "点名" and text.startswith("@"):
            parts = text.split(" ", 1)
            text = parts[1].strip() if len(parts) == 2 else text
        if text and text not in items:
            items.append(text)
    extra = (note or "").strip()
    if extra and extra not in items:
        items.append(extra)
    return items[-6:]


async def batch(room,names,note,independent):
    room.ready=[]
    progress=room.ready
    plan = brainstorm.brief(room, names[0], note) if room.storm and not independent else None
    constraints = [] if independent else host_constraints(room, note)
    ctx=dict(original=room.question,topic=room.topic,independent=independent,note=note,
             materials=room.evidence,
             public=[] if independent else public_context(room, note, plan))
    if constraints:
        ctx["constraints"] = constraints
    if plan:
        # 匿名评审开启时，仅在送给模型的上下文副本里隐藏参考发言者的真实身份。
        if getattr(room, "anonymous_review", False):
            aliases = _alias_map(room)
            ctx["storm"] = {
                "stage": plan["stage"],
                "ideas": [{**idea, "name": aliases.get(idea["name"], "观点方")} for idea in plan["ideas"]],
            }
        else:
            ctx["storm"] = plan
    # 无法满足隔离要求或已停用的成员直接禁用，不向其派发也不计入本次预留。
    active_names = []
    for n in names:
        if room.adapter_for(n).spec.usable:
            active_names.append(n)
        else:
            room.unavailable.add(n)
    if room.calls + len(active_names) > room.limit:
        raise ValueError("次数不足")
    if NEON in names:
        if NEON not in active_names or room.adapter_for(NEON).spec.client != "acp-stdio":
            raise Rejected("Neon 订阅通道不可用，本轮未派发")
        await antigravity_client.require_account()
        await room.gate.wait()
    jobspec=room.meter.reserve(active_names,ctx) if (room.meter and active_names) else {}
    if plan:
        room.idea_step += 1
    if not independent:
        room.followups += 1
    room.calls+=len(active_names)
    room.checkpoint()
    turn_ids = {n: uuid.uuid4().hex[:12] for n in active_names}
    active_sessions = {}

    async def ask(n):
        try:
            adapter = room.adapter_for(n)
            session = room.session_for(n)
            active_sessions[n] = (adapter, session)
            result = await adapter.send(session, deepcopy(ctx), job=jobspec.get(n), turn_id=turn_ids[n])
            if n in SUBSCRIPTIONS:
                jobspec[n][1]["status"] = result.status if result.item else "订阅回复失败"
            item = result.item
            if not item or not item.get("text","").strip():
                return None
            meta = {} if not plan else dict(stage=plan["stage"], parents=[p["id"] for p in plan["ideas"]])
            return dict(**meta,refs=item.get("refs",[]),quotes=item.get("quotes",{}),gain=max(0,min(3,int(item.get("gain",1)))),
                        **{k:str(item.get(k,"")).strip()[:6000] for k in
                           ("text","basis","doubt","action","change")})
        except asyncio.CancelledError:
            raise
        except Exception:
            if n == CODEX and n in jobspec:
                jobspec[n][1]["status"] = "Codex 无有效回复"
            return None
        finally:
            if room.gate.is_set():
                progress.append(n)

    jobs={asyncio.create_task(ask(n)):n for n in active_names}
    try:
        done,pending=await asyncio.wait(jobs,timeout=room.timeout) if jobs else (set(),set())
        for t in pending:
            n = jobs[t]
            if n in active_sessions:
                _, sess = active_sessions[n]
                sess.cancelled_turns.add(turn_ids[n])
            t.cancel()
        if pending:
            try:
                await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout=0.5)
            except TimeoutError:
                pass
        await room.gate.wait()
        outcome = {n: (t.result() if t in done and not t.cancelled() else None) for t,n in jobs.items()}
        return [(n, outcome.get(n)) for n in names]
    finally:
        for t in jobs:
            if not t.done():
                n = jobs[t]
                if n in active_sessions:
                    _, sess = active_sessions[n]
                    sess.cancelled_turns.add(turn_ids[n])
                t.cancel()

async def replace_missing(room,results):
    # 补位模型仍在独立提交区作答，不得看到先前成功的回复。
    if not room.meter or not room.meter.fallback or (G,None) not in results:
        return results
    if not any(n==D and v for n,v in results) or room.calls>=room.limit:
        return results
    try:
        new=await batch(room,[P],"",True)
    except Exhausted:
        return results
    if not new[0][1]:
        return results
    room.members=dict.fromkeys((P,D))
    room.meter.models=(P,D)
    room.pending=[(P if n==G else n,t) for n,t in room.pending]
    room.add("秘书","成员变更","Gemini 未能提交，按本场授权由 DeepSeek V4 Pro 独立补位。本轮为同厂双模型。")
    return [new[0] if n==G else (n,v) for n,v in results]

async def review(room):
    if not room.meter or not room.meter.audit:
        return
    if not room.evidence or room.calls>=room.limit:
        room.add("秘书","未决","无可用材料或已达次数上限，跳过证据复核。")
        return
    claims=[{k:m[k] for k in ("id","text","basis","refs")}
            for m in room.log if m["version"]==room.version and m["kind"]=="观点"]
    ctx=dict(claims=claims,materials=room.evidence)
    try:
        spec=room.meter.reserve([D],ctx)
    except Exhausted:
        room.add("秘书","未决","剩余预算不足，未发出复核请求。")
        return
    room.calls+=1
    room.phase="证据复核"
    room.checkpoint()
    result=await room.meter.reply(D,ctx,spec[D])
    await room.gate.wait()
    if not result:
        room.add("秘书","未决","未取得完整的复核结果，保留待核查状态。")
    else:
        for check in result["checks"]:
            room.add("Flash 复核","复核",
                     f'第 {check["id"]} 条 · {check["verdict"]}。{check["why"]} 核验建议：{check["action"]}',
                     verdict=check["verdict"],why=check["why"],refs=check["refs"],claim=check["id"])
    room.phase="自由讨论"

async def run(room,sid,version):
    try:
        async with asyncio.timeout_at(room.deadline):
            await room.gate.wait()
            if room.phase == "独立判断":
                if version==1 and room.meter and room.meter.query:
                    if NEON in room.members:
                        await antigravity_client.require_account()
                        await room.gate.wait()
                    room.researching=True
                    room.calls+=1
                    found=await room.meter.retrieve(room.evidence, room.checkpoint)
                    await room.gate.wait()
                    room.researching=False
                    for source in found:
                        ctx=dict(original=room.question,topic=room.topic,independent=True,note="",
                                 materials=room.evidence+[source],public=[])
                        if room.meter.reserved+sum(x[2] for x in room.meter.plan(room.opening,ctx))<=room.meter.cap:
                            room.evidence.append(source)
                    room.add("秘书","检索",f"共纳入 {sum('url' in r for r in room.evidence)} 条外部材料，可在「查看资料和花费」里找到。未采纳的结果不进入讨论。")
                results=await batch(room,list(room.opening),"",True)
                if (sid,version)!=(room.sid,room.version):
                    return
                results=await replace_missing(room,results)
                for n,item in results:
                    if not item:
                        if room.meter:
                            room.unavailable.add(n)
                        room.add(n,"缺席","超时或无有效提交")
                        continue
                    prior=next((m for m in reversed(room.log) if m["name"]==n and
                                m["kind"]=="观点" and m["phase"]=="独立判断"),None)
                    if prior:
                        label="维持原判" if prior["text"]==item["text"] else "判断变化"
                        item["change"]=f'对照 #{prior["id"]} · {label}　'+(item["change"] or item["basis"])
                    room.add(n,"观点",**item)
                room.phase,room.ready="自由讨论",[]
                if NEON in room.unavailable:
                    return room.finish("Neon 未能完成订阅回答，已停止；未转用付费 API")
                if not any(i for _,i in results):
                    return room.finish("没有有效提交")
                if room.meter and not room.short_cycle and len(room.members)-len(room.unavailable)<2:
                    return room.finish("有效成员不足两位，仅保留独立判断，未开展交叉讨论")
                room.checkpoint()
                await review(room)
            room.checkpoint()
            while room.calls<room.limit:
                if (room.tier or NEON in room.members) and room.pace == "auto" and not room.pending and room.followups >= room.auto_followups:
                    return room.wait_for_host("本组讨论已完成，可插话或继续")
                if room.pace == "manual" and not room.rounds and not room.pending:
                    return room.wait_for_host("本轮已完成，可补充问题或再开一轮")
                await asyncio.sleep(room.wait if room.pace != "manual" else 0)
                await room.gate.wait()
                target,note=room.pending.pop(0) if room.pending else ("","")
                if note:
                    room.add("我","点名" if target else "插话",("@"+target+" " if target else "")+note)
                points = [m for m in room.log if m["version"] == version and m["kind"] == "观点"]
                last = room.last_speaker or (points[-1]["name"] if points else "")
                # 每次只请一人回答。点名优先，否则轮到上一位之外发言较少且可用的成员。
                candidates = [n for n in room.members if room.adapter_for(n).spec.usable
                              and not (n == CODEX and n in room.unavailable)] or list(room.members)
                speaker = target or min(candidates, key=lambda n: (
                    n == last, sum(m["name"] == n for m in points)
                ))
                if not target and room.short_cycle:
                    speaker = D
                elif not target and room.tier == "balanced" and room.followups == 0 and D in candidates:
                    # 均衡档双盲开场后，优先由 Flash 执行一次匿名交叉质疑，保持 3 次总预算不高于旧版。
                    speaker = D
                room.last_speaker = speaker
                if room.rounds:
                    room.rounds -= 1
                [(n, item)] = await batch(room, [speaker], note, False)
                room.ready = []
                if n == CODEX and item is None and room.meter:
                    room.unavailable.add(n)
                    room.add(n,"缺席","Codex 未回复，已跳过。可检查登录后重新点名。")
                    room.checkpoint()
                    continue
                if n == CODEX and item:
                    room.unavailable.discard(n)
                if item is None and room.meter:
                    return room.finish("本轮未取得有效回复，请检查调用记录")
                if item and item["gain"] and (note or not repeated(room, item)) and not (
                    item.get("stage") and any(similar(item["text"], m["text"]) for m in points)
                ):
                    room.add(n, "观点", **item)
                    room.checkpoint()
                elif note:
                    room.add("秘书","未决","暂无新增依据，保留问题")
                    room.checkpoint()
                elif not room.pending:
                    if room.pace == "legacy":
                        return room.finish("没有新的有效观点，保留分歧")
                    if (room.tier or NEON in room.members) and room.pace == "auto" and room.followups < room.auto_followups:
                        continue
                    if room.calls < room.limit and not room.rounds:
                        return room.wait_for_host("这位成员暂时没有新建议，可以补充条件或请下一位回答")
            room.finish("达到调用上限")
    except Rejected as exc:
        room.finish(str(exc))
    except Exhausted as exc:
        room.finish(str(exc))
    except TimeoutError:
        room.finish("达到时间上限")
    except asyncio.CancelledError:
        raise
    except Exception:
        room.finish("讨论中断，已保留公开记录")
