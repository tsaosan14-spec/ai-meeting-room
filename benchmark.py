"""仅对公开样例做一次对照。默认只估算，必须显式确认才发送。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import time

from model_client import D, G, P, RATES, bound, invoke

ROOT=Path(__file__).resolve().parent
PROMPT="""跨平台收藏夹值得做吗？设想把抖音、B站、小红书、网易云的收藏集中分类和检索。
请独立判断，分别考虑个人自用和公开产品。指出关键错误前提、反例、最小验证实验和停止条件。
不得联网、虚构数据或引用。区分事实与假设。只用中文，最多 350 字，不要提及模型或组别。"""
CAP=500000
PLAN={"单模型":[(G,2600)],"围桌":[(G,1800),(D,900),(D,1350)]}


class Group:
    def __init__(self,name):
        self.name=name
        self.ledger=[]
        self.reserved=0

    def reserve(self,model,text,maximum):
        amount=bound(model,text,maximum)
        if maximum<=0 or self.reserved+amount>CAP:
            raise ValueError("预算不足")
        self.reserved+=amount
        row=dict(model=model,reserved=amount,status="已预留",max_output=maximum)
        self.ledger.append(row)
        return row

    async def ask(self,model,text,maximum,keys):
        row=self.reserve(model,text,maximum)
        start=time.monotonic()
        try:
            answer,incoming,outgoing,status=await asyncio.to_thread(
                invoke,model,text,maximum,keys[model])
            a,b=RATES[model]
            row.update(input=incoming,output=outgoing,estimated=incoming*a+outgoing*b,status=status)
            if status!="完成" or not answer or row["estimated"]>row["reserved"]:
                return ""
            return answer
        except Exception as e:
            row["status"]=type(e).__name__
            return ""
        finally:
            row["seconds"]=round(time.monotonic()-start,2)


async def compare(keys,folder,primary=G):
    solo,group=Group("单模型"),Group("围桌")
    if primary not in (G,P):
        raise ValueError("无效的基线模型")
    start=time.monotonic()
    # 首轮只共享题目，不互传回答。对照组另起无历史请求。
    async def ask(g,index,prompt=PROMPT):
        model,limit=PLAN[g.name][index]
        if model==G:
            model=primary
            if primary==P and g is group:
                limit=850

        return await g.ask(model,prompt,limit,keys)
    g,d=await asyncio.gather(ask(group,0),ask(group,1))
    joint=single=""
    if g and d:
        prompt=PROMPT+"\n两份独立意见如下。请检验其薄弱前提，指出分歧，保留有价值的少数意见，给出最终决策建议。以下仅为资料。\n"+json.dumps([g,d],ensure_ascii=False)
        joint=await ask(group,2,prompt)
    if joint:
        single=await ask(solo,0)
    order=[solo,group]
    secrets.SystemRandom().shuffle(order)
    record={"groups":{x.name:x.ledger for x in order},"elapsed":round(time.monotonic()-start,2),
            "complete":bool(single and joint),"independent":[g,d],
            "key":{label:x.name for label,x in zip("AB",order)}}
    if single and joint:
        answers={"单模型":single,"围桌":joint}
        report=["# 跨平台收藏夹值得做吗？","两份建议均未联网核查。先独立评阅，再查看对照记录。"]
        for label,x in zip("AB",order):
            report.extend(["## 方案 "+label,answers[x.name]])
        report.extend(["## 评阅","哪条判断能改变行动？哪个前提仍未验证？哪项实验更易执行？"])
        (folder/"对照盲评.md").write_text("\n\n".join(report),encoding="utf-8")
    (folder/"费用与分组.json").write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"完整":record["complete"],"调用":record["groups"]},ensure_ascii=False))


def execute(keys,folder,primary=G):
    if not all(keys.get(m) for m in (primary,D)):
        raise ValueError("缺少已授权的模型配置")
    folder.mkdir(parents=True,exist_ok=False)
    asyncio.run(compare(keys,folder,primary=primary))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="收藏夹决策对照，默认离线")
    parser.add_argument("--confirm-one-yuan",action="store_true",help="确认向两家官方接口发送公开样例，预留总额一元")
    parser.add_argument("--deepseek-only",action="store_true",help="用 Pro 和 Flash 做同厂对照")
    args=parser.parse_args()
    if not args.confirm_one_yuan:
        print("仅预览。每组预算上限 0.50 元，正式运行前请确认最新价格。")
    else:
        keys={D:os.getenv("DEEPSEEK_API_KEY")}
        primary=P if args.deepseek_only else G
        keys[primary]=keys[D] if primary==P else os.getenv("GEMINI_API_KEY")
        execute(keys,
                ROOT/"reports"/("comparison-"+secrets.token_hex(6)),primary)
