"""调度独立提交、证据检查和后续发言。"""
import asyncio
import brainstorm
import tiers
import re
from difflib import SequenceMatcher
from copy import deepcopy
from providers import D, G, P, Exhausted


def public_context(room, note, plan=None):
    """只发送本版讨论需要的信息，避免把展示标记、重复引文送回模型。"""
    records = []
    history = room.log[:-1] if note else room.log
    for m in history:
        if m["version"] != room.version or m["kind"] not in ("观点","复核","插话","点名","未决"):
            continue
        entry = {k:m[k] for k in ("name","text","action","doubt","refs") if m.get(k)}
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


def repeated(room, item):
    for old in reversed(room.log):
        if old["version"] != room.version or old["kind"] != "观点":
            continue
        if not similar(item["text"], old["text"]):
            continue
        if set(item["refs"]) - set(old.get("refs", [])):
            continue
        if any(old.get("quotes", {}).get(k) != v for k,v in item["quotes"].items()):
            continue
        basis = old.get("reason_simple", old.get("basis", ""))
        if item["basis"] and not similar(basis, item["basis"]):
            continue
        if item["action"] and not similar(old.get("action"), item["action"]):
            continue
        return True
    return False


async def batch(room,names,note,independent):
    room.ready=[]
    progress=room.ready
    plan = brainstorm.brief(room, names[0]) if room.storm and not independent else None
    ctx=dict(original=room.question,topic=room.topic,independent=independent,note=note,
             materials=room.evidence,
             public=[] if independent else public_context(room, note, plan))
    if plan:
        ctx["storm"] = plan
    if room.calls + len(names) > room.limit:
        raise ValueError("次数不足")
    jobspec=room.meter.reserve(names,ctx) if room.meter else {}
    if plan:
        room.idea_step += 1
    if not independent:
        room.followups += 1
    room.calls+=len(names)
    room.checkpoint()
    async def ask(n):
        try:
            item=(await room.meter.reply(n,ctx,jobspec[n]) if room.meter
                  else await room.members[n](deepcopy(ctx)))
            if not item or not item.get("text","").strip():
                return None
            meta = {} if not plan else dict(stage=plan["stage"], parents=[p["id"] for p in plan["ideas"]])
            return dict(**meta,refs=item.get("refs",[]),quotes=item.get("quotes",{}),gain=max(0,min(3,int(item.get("gain",1)))),
                        **{k:str(item.get(k,"")).strip()[:1800] for k in
                           ("text","basis","doubt","action","change")})
        except Exception:
            return None
        finally:
            if room.gate.is_set():
                progress.append(n)
    jobs={asyncio.create_task(ask(n)):n for n in names}
    try:
        done,pending=await asyncio.wait(jobs,timeout=room.timeout)
        for t in pending:
            t.cancel()
        await room.gate.wait()
        return [(n,t.result() if t in done and not t.cancelled() else None) for t,n in jobs.items()]
    finally:
        for t in jobs:
            if not t.done():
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
                if not any(i for _,i in results):
                    return room.finish("没有有效提交")
                if room.meter and not room.short_cycle and len(room.members)-len(room.unavailable)<2:
                    return room.finish("有效成员不足两位，仅保留独立判断，未开展交叉讨论")
                room.checkpoint()
                await review(room)
            room.checkpoint()
            while room.calls<room.limit:
                if room.tier and room.pace == "auto" and not room.pending and room.followups >= (2 if room.short_cycle else 3):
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
                # 每次只请一人回答。点名优先，否则轮到上一位之外发言较少的人。
                speaker = target or min(room.members, key=lambda n: (
                    n == last, sum(m["name"] == n for m in points)
                ))
                if not target and room.short_cycle:
                    speaker = P if room.tier == "balanced" and room.followups % 3 == 0 else D
                room.last_speaker = speaker
                if room.rounds:
                    room.rounds -= 1
                [(n, item)] = await batch(room, [speaker], note, False)
                room.ready = []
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
                    if room.tier and room.pace == "auto" and room.followups < (2 if room.short_cycle else 3):
                        continue
                    if room.calls < room.limit and not room.rounds:
                        return room.wait_for_host("这位成员暂时没有新建议，可以补充条件或请下一位回答")
            room.finish("达到调用上限")
    except Exhausted:
        room.finish("下一批请求将超过预算，未发出该批请求")
    except TimeoutError:
        room.finish("达到时间上限")
    except asyncio.CancelledError:
        raise
    except Exception:
        room.finish("讨论中断，已保留公开记录")
