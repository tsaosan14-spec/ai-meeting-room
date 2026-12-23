"""可供新会议选择的成员。只保存停用的公开编号，不接触凭据。"""
import json
from dataclasses import replace
from pathlib import Path

from adapters import MeterMemberAdapter
from providers import D, G, P, PAIRS, Rejected
from antigravity_client import SPEC
import codex_client

DEMO = ("模拟甲", "模拟乙", "模拟丙")
LABELS = {D: "DeepSeek Flash", P: "DeepSeek V4 Pro", G: "Gemini 3.8 Flash"}
SPECS = tuple(MeterMemberAdapter(n, None).spec for n in (D, P)) + (SPEC, codex_client.SPEC)
IDS = {s.id for s in SPECS}
COMBOS = {"economy": (D,), "balanced": PAIRS["deepseek"],
          "deep": PAIRS["deepseek"], "trio": PAIRS["trio"], "quad": PAIRS["quad"]}


def demo_team(names):
    if not isinstance(names, (tuple, list)) or any(n not in DEMO for n in names):
        raise Rejected("请选择已有的演练成员")
    if not 2 <= len(names) <= 3 or len(set(names)) != len(names):
        raise Rejected("演练需要两到三位不同成员")
    return {n: i for i, n in enumerate(DEMO) if n in names}


class Directory:
    def __init__(self, folder=None):
        self.path = Path(folder) / "member-preferences.json" if folder else None
        self.disabled = set()
        self.warning = ""
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                saved = data["disabled"]
                if not isinstance(saved, list):
                    raise ValueError()
                legacy = {"local:" + n for n in DEMO} | {"meter:" + G}
                self.disabled = self.validate([i for i in saved if i not in legacy])
            except (ValueError, TypeError, KeyError, OSError, Rejected):
                self.disabled = IDS.copy()
                self.warning = "未能读取成员偏好，已暂停新会议。请重新选择并保存。"

    @staticmethod
    def validate(ids):
        if not isinstance(ids, list) or any(not isinstance(i, str) or i not in IDS for i in ids):
            raise Rejected("成员编号无效，请刷新后再试")
        return set(ids)

    def public(self):
        return dict(items=[dict(replace(s, enabled=s.id not in self.disabled).public_info(),
                                label=LABELS.get(s.name, s.name)) for s in SPECS],
                    combinations=COMBOS, backup=P, warning=self.warning)

    def save(self, disabled, previous):
        if self.validate(previous) != self.disabled:
            raise Rejected("其他窗口已修改成员，请关闭成员中心后重新打开")
        updated = self.validate(disabled)
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temp = self.path.with_suffix(".tmp")
                temp.write_text(json.dumps({"disabled": sorted(updated)}, ensure_ascii=False),
                                encoding="utf-8")
                temp.replace(self.path)
            except OSError as exc:
                raise Rejected("成员偏好保存失败，请检查本机目录写入权限") from exc
        self.disabled = updated
        self.warning = ""
        return self.public()

    def require(self, names):
        usable = {s.name for s in SPECS if s.usable and s.id not in self.disabled}
        missing = [LABELS.get(n, n) for n in names if n not in usable]
        if missing:
            raise Rejected("请先在成员中心启用 " + "、".join(missing))
