"""头脑风暴只改变后续发言任务，不改变主持人的轮数、费用和节奏。"""

STAGES = ("换个角度", "挑战假设", "组合新方案")
TASKS = {
    "换个角度": "从指定发言里挑一个限制，反过来利用它，提出机制不同的办法。",
    "挑战假设": "针对指定办法举一个会失败的具体场景，提出能绕开这个问题的改法。不要只批评。",
    "组合新方案": "从两条发言各取一个可用部分，解决两者冲突，做出第三种具体方案，给出可测的成功或放弃标准。",
}


def brief(room, speaker):
    points = [m for m in room.log if m["version"] == room.version and m["kind"] == "观点"]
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
    return ("正在头脑风暴。优先回应主持人的补充，遵守已提出的限制。"
            + TASKS[plan["stage"]]
            + "围绕 storm.ideas 回答。text 写新做法，basis 具体说借用了谁的哪一点、改动了什么。"
              "action 写最小实验和可观察的判断标准。新点子只能算假设，不能虚构证据。"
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
