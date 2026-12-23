"""会议文件仅保留公开内容、主持人输入和预算记录。"""
import json
import os
import re
import time
import uuid
from providers import Rejected, PAIRS, P, D
import tiers


def ensure_folder(folder):
    if folder.is_symlink():
        raise OSError("归档目录不能是软链接")
    folder.mkdir(exist_ok=True)


def save_report(folder, sid, markdown):
    ensure_folder(folder)
    path = folder / (sid + ".md")
    with path.open("x", encoding="utf-8") as stream:
        stream.write(markdown)
    return path.name


def save_progress(folder, data):
    ensure_folder(folder)
    temp = folder / (uuid.uuid4().hex + ".tmp")
    with temp.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, folder / "current.json")


def load_progress(folder):
    path = folder / "current.json"
    if folder.is_symlink() or path.is_symlink():
        raise ValueError("无法读取进度")
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not data:
        return None
    if data["schema"] != 1 or not re.fullmatch("[0-9a-f]{32}", data["sid"]):
        raise ValueError("进度格式错误")
    if (folder / (data["sid"] + ".md")).exists():
        return None
    seconds = data["seconds"]
    if not 0 <= data["calls"] <= data["limit"] <= 36 or (
        seconds is not None and (type(seconds) is not int or not 0 <= seconds <= 900)
    ):
        raise ValueError("进度超出限制")
    budget = data["budget"]
    if budget is not None:
        tier = budget.get("tier")
        names = tuple(data["names"])
        if tier is not None:
            if tier not in tiers.LABELS or names != ((D,) if tier == "economy" else (P,D)):
                raise ValueError("档位和成员不匹配")
        elif names not in PAIRS.values():
            raise ValueError("成员错误")
        if not (
            0 <= budget["reserved"] <= budget["cap"] <= 1000000
        ) or sum(row["reserved"] for row in budget["rows"]) != budget["reserved"]:
            raise ValueError("费用记录异常")
    return data


def archive(root, req):
    if root.is_symlink():
        raise Rejected("归档路径不可用")
    def valid(p):
        return re.fullmatch("[0-9a-f]{32}[.]md",p.name) and not p.is_symlink() and p.is_file()
    if req["op"]=="history":
        paths=sorted((p for p in root.glob("*.md") if valid(p)),
                     key=lambda p:p.stat().st_mtime,reverse=True)
        result=[]
        for path in paths[:100]:
            with path.open(encoding="utf-8") as stream:
                lines=stream.read(512).splitlines()
            result.append(dict(id=path.stem,title=next((l for l in lines[1:] if l.strip()),"未命名")[:100],
                               date=time.strftime("%Y-%m-%d %H:%M",time.localtime(path.stat().st_mtime))))
        return dict(items=result)
    key=req.get("id","")
    if not re.fullmatch("[0-9a-f]{32}",key):
        raise Rejected("无效报告编号")
    p=root/(key+".md")
    if not valid(p) or p.stat().st_size>4000000:
        raise Rejected("记录无法打开")
    return dict(markdown=p.read_text(encoding="utf-8"))
