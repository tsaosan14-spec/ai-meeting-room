"""秘书只使用已公开的发言，不向外部服务额外发送内容。"""

from tiers import LABELS

TITLES = {"10 秒": "看重点", "1 分钟": "听理由", "5 分钟": "查原话"}


def summarize(log, version):
    current = [m for m in log if m["version"] == version]
    points = [m for m in current if m["kind"] == "观点"]
    reviews = [m for m in current if m["kind"] == "复核"]
    short, reasons, detail = [], [], []
    if points:
        lead = max(points, key=lambda m: (m["gain"], m["id"]))
        if points[-1].get("stage"):
            lead = points[-1]
        def show(item, label, field):
            if item.get(field):
                short.append((item["id"], label, item[field]))

        show(lead, lead.get("stage", "先看这个建议"), "text")
        show(lead, "新在哪里" if lead.get("stage") else "为什么", "reason_simple" if lead.get("reason_simple") else "basis")
        latest = points[-1]
        if latest is not lead and latest["phase"] == "自由讨论":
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
            known = sum(r.get("estimated",0) for r in room.meter.public(room.phase=="独立判断")["rows"])
            lines.append(f"{LABELS[room.tier]}档 · 已知用量估算 {known/1e6:.6f} 元")
        lines+=["## 用量记录",f"累计预留 {room.meter.reserved/1e6:.4f} 元，非实际账单"]
        for row in room.meter.public(room.phase=="独立判断")["rows"]:
            amount = f'{row["estimated"]/1e6:.6f} 元' if "estimated" in row else "费用未知"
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
