"""本机智囊团，正式场次需要先报价和确认。"""
import asyncio
import antigravity_client
import codex_client
import hmac
import storage
import tiers
import time
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from engine import Council
from research import PRICE
from members import sample
from member_directory import DEMO, Directory, demo_team
from providers import CODEX,SUBSCRIPTIONS,NEON,D,G,P,Meter, PAIRS, Rejected, credentials, materials

directory = Directory()
agy_busy = False
ROOT=Path(__file__).resolve().parent
REPORTS=ROOT/"reports"
HOST="127.0.0.1:18774"
TOKEN=secrets.token_hex(24)
SIGNING_KEY=secrets.token_bytes(32)
room=Council({},REPORTS)


def participants(models):
    members = dict.fromkeys(models)
    if NEON in members:
        members[NEON] = antigravity_client.adapter()
    if CODEX in members:
        members[CODEX] = codex_client.adapter()
    return members


def meeting_keys(models):
    if G in models:
        raise Rejected("已关闭 Gemini 付费 API，旧会议可结束归档，请新建订阅三人组")
    return credentials(tuple(n for n in models if n not in SUBSCRIPTIONS))


def recover(folder):
    try:
        data = storage.load_progress(folder)
        if not data:
            return Council({}, folder)
        budget = data["budget"]
        if budget is None:
            names = data.get("names", [])
            # 旧版允许自定义演练名称，沿用原来的默认演练恢复路径。
            team = demo_team(names if len(names) >= 2 and all(n in DEMO for n in names) else DEMO)
            candidate = Council({n: sample(i) for n, i in team.items()}, folder)
        else:
            names = tuple(data["names"])
            meter = Meter(names, budget["cap"], {})
            meter.tier = budget.get("tier")
            meter.reserved = budget["reserved"]
            meter.ledger = budget["rows"]
            for row in meter.ledger:
                if row["status"] == "等待返回":
                    row["status"] = "中断，扣费未知"
            meter.audit = budget["audit"] is True
            meter.fallback = budget["fallback"] is True
            candidate = Council(participants(names), folder, wait=3, timeout=None, meter=meter)
        candidate.restore(data)
        candidate.persist = True
        return candidate
    except (ValueError, TypeError, KeyError, OSError, AttributeError, IndexError):
        candidate = Council({}, folder)
        candidate.warning = "无法读取上次进度。新建会议会替换旧进度，请先备份 reports/current.json。"
        return candidate


def quote(req):
    models=PAIRS.get(req.get("pair"))
    if not models:
        raise Rejected("请选择可用模型组合")
    tier = req.get("tier","balanced") if req["pair"] == "deepseek" else None
    if req["pair"] == "deepseek" and tier not in tiers.LABELS:
        raise Rejected("请选择讨论档位")
    if tier == "economy":
        models = (D,)
    cap=req.get("fen")
    if type(cap) is not int or not 1<=cap<=100:
        raise Rejected("单场预算须为 1 至 100 分")
    question=req["text"].strip()
    topic=req.get("topic","").strip() or question
    evidence=materials(req.get("sources",""))
    if not question or max(len(question),len(topic))>4000:
        raise Rejected("请填写问题，最多 4000 字")
    ctx=dict(original=question,topic=topic,independent=True,note="",materials=evidence,public=[])
    meter=Meter(models,cap*10000,{})
    meter.tier=tier
    meter.fallback=req.get("fallback") is True and G in models
    meter.audit=req.get("audit") is True
    meter.query=req.get("query","").strip()
    if len(meter.query)>240:
        raise Rejected("检索词最多 240 字")
    cost=sum(x[2] for x in meter.plan(meter.opening(),ctx))+(PRICE if meter.query else 0)
    if req.get("limit",18)<len(meter.opening())+int(meter.audit)+int(bool(meter.query)):
        raise Rejected("调用次数不足以覆盖检索、首轮及证据复核")
    if cost>meter.cap:
        raise Rejected(f"首轮预留约 {cost/1e6:.4f} 元，超出预算，未发出请求")
    return meter,evidence,cost


def signature(req,expires):
    data={k:v for k,v in req.items() if k not in ("op","token","expires","confirm")}
    raw=json.dumps([data,expires],sort_keys=True,allow_nan=False).encode()
    return hmac.digest(SIGNING_KEY,raw,"sha256").hex()


async def dispatch(req):
    global room
    op=req.get("op")
    if op in ("agy_usage", "agy_ask"):
        global agy_busy
        if req.get("confirm") is not True:
            raise Rejected("请先确认访问 Google Antigravity")
        if agy_busy:
            raise Rejected("已有 Antigravity 请求，请等待完成")
        agy_busy = True
        try:
            if op == "agy_usage":
                return await asyncio.to_thread(antigravity_client.status)
            return await antigravity_client.ask(req.get("question"))
        except Rejected:
            raise
        except Exception:
            raise Rejected("无法完成 Antigravity 请求，请检查登录、网络与额度。未自动重试。") from None
        finally:
            agy_busy = False
    if op == "codex_status":
        await asyncio.to_thread(codex_client.check_login)
        return dict(ready=True)
    if op == "directory":
        return directory.public()
    if op == "save_directory":
        return directory.save(req.get("disabled"), req.get("previous"))
    if op in ("history","read"):
        return await asyncio.to_thread(storage.archive,REPORTS,req)
    if op not in ("state", "export", "start", "quote"):
        if (req.get("sid"), req.get("version"), req.get("revision")) != (
            room.sid, room.version, room.revision
        ):
            raise Rejected("其他窗口已经操作过这场会议，请核对最新状态后再试。")
    if op == "recover":
        if not room.recovering or req.get("confirm") is not True:
            raise Rejected("请先确认恢复讨论")
        keys = {}
        if room.meter:
            if CODEX in room.meter.models and req.get("codexConsent") is not True:
                raise Rejected("请重新确认 Codex 积分和充值设置")
            keys = meeting_keys(room.meter.models)
            if room.meter.fallback:
                keys[P] = keys[D]
        return room.restart(keys)
    if op not in ("start","quote"):
        return room.command(**req)
    if room.active or (req.get("sid",""),req.get("version",0))!=(room.sid,room.version):
        raise Rejected("讨论状态已变化，请刷新")
    if req.get("pace","manual") not in ("manual","auto"):
        raise Rejected("请选择手动或自动讨论")
    limit,seconds=req.get("limit",18),req.get("seconds")
    if type(limit) is not int or not 3<=limit<=36 or (seconds is not None and (type(seconds) is not int or not 10<=seconds<=900)):
        raise Rejected("调用上限为 3 至 36 次，默认不限时。旧版时限须为 10 至 900 秒")
    if req.get("mode")!="live":
        raise Rejected("模式不正确")
    if req.get("pair") not in ("deepseek", "trio", "quad") or req.get("fallback"):
        raise Rejected("请使用已开放的参会组合，不允许付费补位")
    meter,evidence,cost=quote(req)
    directory.require(tuple(meter.models) + ((P,) if meter.fallback else ()))
    if op=="quote":
        expires=int(time.time())+120
        return dict(subscription=NEON in meter.models,tier=meter.tier,models=meter.models,audit=meter.audit,fallback=meter.fallback,query=meter.query,cap=meter.cap,first=cost,expires=expires,
                    token=signature(req,expires),sources=len(evidence))
    expires=req.get("expires",0)
    if (req.get("confirm") is not True or expires<time.time() or
            not hmac.compare_digest(req.get("token",""),signature(req,expires))):
        raise Rejected("配置已变更或确认过期，请重新预估")
    if CODEX in meter.models and req.get("codexConsent") is not True:
        raise Rejected("请先确认 Codex 积分和充值设置")
    meter.keys=meeting_keys(meter.models)
    if meter.fallback:
        meter.keys[P]=meter.keys["deepseek-flash"]
    candidate=Council(participants(meter.models),REPORTS,wait=3,timeout=None,
                      meter=meter,evidence=evidence)
    candidate.persist = serving
    result=candidate.command("start",text=req["text"],topic=req.get("topic",""),limit=limit,seconds=seconds,storm=req.get("storm") is True,pace=req.get("pace","manual"))
    room=candidate
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,body,status=200,mime="application/json"):
        if not isinstance(body,bytes):
            body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Council-Version","1.0")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host")!=HOST:
            return self.reply({},403)
        files={"/weizhuo.svg":("weizhuo.svg","image/svg+xml"),"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/app.css":("app.css","text/css")}
        if self.path not in files:
            return self.reply({},404)
        name,mime=files[self.path]
        self.reply((ROOT/name).read_bytes().replace(b"__TOKEN__",TOKEN.encode()),mime=mime)

    def do_POST(self):
        if (self.path!="/api" or self.headers.get("Host")!=HOST or
            self.headers.get("Origin")!="http://"+HOST or self.headers.get("X-Council")!=TOKEN):
            return self.reply({},403)
        try:
            n=int(self.headers.get("Content-Length",0))
            if not 0<n<=60000:
                return self.reply({},413)
            req=json.loads(self.rfile.read(n))
            timeout = 145 if req.get("op") in ("agy_ask", "agy_usage", "codex_status") else 5
            self.reply(asyncio.run_coroutine_threadsafe(dispatch(req),loop).result(timeout))
        except Rejected as exc:
            self.reply(dict(error=str(exc)),400)
        except Exception:
            self.reply(dict(error="操作未完成，请检查议题、次数或当前会议状态"),400)


serving = False


def serve():
    global loop, room, serving, directory
    directory = Directory(REPORTS)
    loop=asyncio.new_event_loop()
    server=ThreadingHTTPServer(("127.0.0.1",18774),Handler)
    serving = True
    room = recover(REPORTS)
    threading.Thread(target=loop.run_forever,daemon=True).start()
    server.serve_forever()


if __name__=="__main__":
    serve()
