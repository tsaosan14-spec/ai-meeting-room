"""秘书只使用已公开的发言，不向外部服务额外发送内容。"""
import re

from tiers import LABELS

TITLES = {"10 秒": "看重点", "1 分钟": "听理由", "5 分钟": "查原话"}
CHALLENGE_MARKERS = (
    "不建议", "反对", "质疑", "反例", "未必", "并不", "不是", "暂缓",
    "谨慎", "风险", "前提", "救不了", "很难", "不要", "别", "停止",
    "放弃", "失效", "漏洞", "误判", "盲区",
)


def _bigrams(text):
    clean = re.sub(r"[\s，。！？、；：,.!?;:（）()【】\[\]\"'“”]+", "", (text or "").casefold())
    if len(clean) < 2:
        return set(clean)
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _overlap(a, b):
    sa, sb = _bigrams(a), _bigrams(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(len(sa), len(sb))


def _has_challenge(item):
    if item.get("stance") in ("质疑", "异议", "反对", "反例"):
        return True
    text = item.get("text", "")
    return any(marker in text for marker in CHALLENGE_MARKERS)


def _pick_dissent(points, lead):
    """从非主建议观点中挑出最具代表性的关键质疑或不同看法，避免摘要误判共识。"""
    if len(points) < 2:
        return None
    lead_challenge = _has_challenge(lead)
    lead_body = lead.get("text", "") + lead.get("reason_simple", lead.get("basis", ""))
    best = None
    best_score = None
    for m in points:
        if m is lead:
            continue
        body = m.get("text", "") + m.get("reason_simple", m.get("basis", ""))
        sim = _overlap(lead_body, body)
        # 几乎复述主建议的发言不算不同看法。
        if sim >= 0.72:
            continue
        is_challenge = _has_challenge(m)
        opposite_polarity = is_challenge != lead_challenge
        different_speaker = m.get("name") != lead.get("name")
        # 优先保留立场相反/明确质疑、独立差异大、增益高且不偏袒后发顺序的少数意见。
        score = (
            1 if opposite_polarity else 0,
            1 if is_challenge else 0,
            1 if different_speaker else 0,
            int(m.get("gain", 0)),
            round(1.0 - sim, 4),
        )
        if best_score is None or score > best_score:
            best = m
            best_score = score
    return best


def summarize(log, version):
    current = [m for m in log if m["version"] == version]
    points = [m for m in current if m["kind"] == "观点"]
    reviews = [m for m in current if m["kind"] == "复核"]
    short, reasons, detail = [], [], []
    if points:
        lead = max(points, key=lambda m: (m["gain"], m["id"]))
        if points[-1].get("stage"):
            lead = points[-1]
        dissent = _pick_dissent(points, lead)

        def show(item, label, field):
            if item.get(field):
                short.append((item["id"], label, item[field]))

        show(lead, lead.get("stage", "先看这个建议"), "text")
        show(lead, "新在哪里" if lead.get("stage") else "为什么", "reason_simple" if lead.get("reason_simple") else "basis")
        if dissent is not None:
            dissent_label = "关键质疑 · 未共识" if _has_challenge(dissent) else "不同看法 · 未共识"
            show(dissent, dissent_label, "text")
        latest = points[-1]
        if latest is not lead and latest is not dissent and latest["phase"] == "自由讨论":
            show(latest, "刚才又提到", "text")
        show(lead, "还没弄清楚", "doubt")
        show(lead, "下一步可以试试", "action")
        gap = next((m for m in reviews if m.get("verdict") != "材料支持"), None)
        if gap:
            show(gap, "有个说法还缺证据", "why" if gap.get("why") else "text")

    for m in points:
        reasons.append((m["id"], m["name"] + " 的看法", m["text"] + "\n" + m["basis"]))
        if m.get("doubt"):
            reasons.append((m["id"], "还要确认", m["doubt"]))
        body = "\n".join(m[k] for k in ("text","basis","doubt","action","change") if m.get(k))
        detail.append((m["id"], m["name"], body))
    for m in reviews:
        entry = (m["id"], "材料能支持这个说法吗？", m["text"])
        reasons.append(entry)
        detail.append(entry)
    unresolved = [m for m in current if m["kind"] == "未决"]
    for m in unresolved[-1:] + [m for m in current if m["kind"] == "最终决定"]:
        short.append((m["id"], "你的决定" if m["kind"] == "最终决定" else "还没解决", m["text"]))
    return {"10 秒": short, "1 分钟": reasons, "5 分钟": detail}


def markdown(room):
    lines = ["# 围桌 · "+room.mode,room.question,"## 当前议题",room.topic,room.reason or room.phase]
    lines.append("## 材料与出处（摘录与结论需分别复核）")
    for e in room.evidence:
        lines.append("　".join([e["id"],e.get("origin","主持人提供"),e.get("title",""),e["text"],
                                e.get("url",""),e.get("retrieved","")]))
    if room.meter:
        if room.tier:
            known = sum(r["estimated"] for r in room.meter.public(room.phase=="独立判断")["rows"]
                        if r.get("estimated") is not None)
            lines.append(f"{LABELS[room.tier]}档 · 已知用量估算 {known/1e6:.6f} 元")
        lines+=["## 用量记录",f"预算占用 {room.meter.public(room.phase=='独立判断')['reserved']/1e6:.4f} 元，非实际账单"]
        for row in room.meter.public(room.phase=="独立判断")["rows"]:
            amount = f'{row["estimated"]/1e6:.6f} 元' if row.get("estimated") is not None else "费用未知"
            if row.get("subscription"):
                amount = "ChatGPT 用量另计" if row["model"]=="Codex" else "Google 订阅额度 · 不转用付费 API"
            lines.append(row["model"]+" · "+row["status"]+" · "+amount)
    for title,entries in room.report().items():
        lines += ["## "+TITLES[title]]+[f"[{i}] {label}　{body}" for i,label,body in entries]
    lines.append("## 公开记录")
    for m in room.log:
        lines.append(f'### [{m["id"]}] v{m["version"]} · {m["name"]} · {m["kind"]}')
        if m.get("stage"):
            lines.append(m["stage"] + " · 参考发言 " + "、".join("#"+str(i) for i in m["parents"]))
        lines += [m[k] for k in ("text","basis","doubt","action","change") if m.get(k)]
    return "\n\n".join(lines)
