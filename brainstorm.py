"""头脑风暴只改变后续发言任务，不改变主持人的轮数、费用和节奏。"""

STAGES = ("换个角度", "挑战假设", "组合新方案")
TASKS = {
    "换个角度": "若前文已钻进细枝末节，先拉回原问；从现实限制出发提出机制完全不同的落地办法。",
    "挑战假设": "针对指定办法举出最容易在现实中翻车的场景，提出绕开这个问题的真实改法。不要只批评。",
    "组合新方案": "吸收前文合理部分和批评，解决冲突，做出现实中一个人就能起步的具体方案，并说清什么时候该止损放弃。",
}
VETO_MARKERS = (
    "傻逼", "太傻", "太蠢", "弱智", "离谱", "扯淡", "没用", "跑偏",
    "别搞", "别做", "不要做", "不要再", "别再", "别找", "不要找",
    "换方向", "换思路", "重来", "停下", "打住", "否决", "不对",
    "不是这个", "不用调研", "别调研", "不做调研",
)


def is_veto(text):
    """判断主持人插话是否属于明确纠偏或否决旧路线。"""
    clean = (text or "").strip()
    return any(marker in clean for marker in VETO_MARKERS)


def last_veto_id(room):
    """返回当前版本中最近一条主持人的纠偏/否决消息编号，没有则返回 0。"""
    for m in reversed(room.log):
        if m["version"] != room.version or m["kind"] not in ("插话", "点名"):
            continue
        if is_veto(m.get("text", "")):
            return m["id"]
    return 0


def brief(room, speaker, note=""):
    # 主持人当轮直接纠偏或否决旧方向时，打断旧的 parents 接龙，让模型先服从主持人并拉回原问。
    if note and is_veto(note):
        return None
    cutoff = last_veto_id(room)
    points = [
        m for m in room.log
        if m["version"] == room.version and m["kind"] == "观点" and m["id"] > cutoff
    ]
    if not points:
        return None
    stage = STAGES[room.idea_step % len(STAGES)]
    if room.short_cycle:
        stage = ("挑战假设","组合新方案","换个角度")[room.idea_step % 3]
        return dict(stage=stage, ideas=[{k:m[k] for k in ("id","name","text","action")} for m in points[-2:]])
    other = next((m for m in reversed(points) if m["name"] != speaker), points[-1])
    if stage == "换个角度" and not room.meter:
        other = next((m for m in points if "轻量索引" in m["text"]), other)
    targets = [other]
    if stage == "组合新方案":
        second = next((m for m in reversed(points) if m["name"] != other["name"]), None)
        if second:
            targets.append(second)
        else:
            stage = "换个角度"
    return dict(stage=stage, ideas=[{k:m[k] for k in ("id","name","text","action")} for m in targets])


def instruction(plan):
    return ("正在头脑风暴。必须以主持人的硬约束与补充为最高优先级；主持人否决的路线立刻放弃，不得在其上继续修补。"
            + TASKS[plan["stage"]]
            + "可参考 storm.ideas，但若发现方向跑偏必须直接拉回原问重起炉灶。text 写落地做法，basis 说明现实原因与改动点。"
              "action 写今天一个人就能动手的真实一步，禁止编造找陌生人填问卷、猜卡片或拍视频等脱离实际的调研。新点子只能算假设，不能虚构证据。"
              '只有附和或重复时只输出 {"gain":0}。')


def demo(plan, topic):
    # 仅用于离线演示，演练内容绝不作为真实模型输出。
    if "收藏" not in topic:
        return None
    rows = {
        "换个角度": ("给每个收藏夹做一张路标卡，只记它在哪个应用、适合解决什么问题。",
                   "沿用只存链接的思路，但把记录单位从每条内容改成整个收藏夹。",
                   "一个收藏夹里混了多个主题怎么办？","给三个收藏夹做卡片，试着找回五条旧内容。"),
        "挑战假设": ("同名收藏夹容易指错路。每张卡加一个真实使用场景，允许同时推荐两处。",
                   "例如两个应用都有“装修”，找防水教程时，只看名字无法区分施工和选材。",
                   "填场景会不会太麻烦？","用十个旧问题比较只看名字和加场景的命中次数。"),
        "组合新方案": ("做一个会记路的搜索框。先推荐两个收藏夹，找到后点一下，记住这次问题和去向。",
                   "保留路标卡，但把手填场景换成每次成功查找时留下的线索。",
                   "第一次搜索时还没有记录，推荐靠什么？","先用文件夹名匹配。用十个问题试一周，前两名命中不足七次就改方案。"),
    }
    return dict(zip(("text","basis","doubt","action"),rows[plan["stage"]]),gain=3)
