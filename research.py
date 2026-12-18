"""单次可选检索，材料去重与摘录匹配。只向固定服务发送主持人确认的检索词。"""
import http.client
import json
import re
from datetime import datetime,timezone
from urllib.parse import urlsplit,parse_qsl,urlencode

PRICE=5000


def canonical(url):
    try:
        p=urlsplit(url)
        if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443):
            return ""
        if len(url)>450 or re.search(r'[\s\\<>"]',url):
            return ""
        pairs=[(k,v) for k,v in parse_qsl(p.query) if not k.lower().startswith(("utm_","fbclid","gclid"))]
        return "https://"+p.hostname+p.path.rstrip("/")+("?" + urlencode(pairs) if pairs else "")
    except ValueError:
        return ""


def search(query,key):
    c=http.client.HTTPSConnection("api.deepseek.com",timeout=22)
    try:
        body=json.dumps({"query":query,"count":5,"need_content":True}).encode()
        c.request("POST","/v1/tools/search",body,{"Authorization":"Bearer "+key,"Content-Type":"application/json"})
        r=c.getresponse()
        if r.status!=200:
            raise OSError(r.status)
        return json.loads(r.read(5000000))["results"]
    finally:
        c.close()


def excerpts(results,query,existing):
    seen=set()
    for m in existing:
        for url in re.findall(r'https://\S+',m["text"]):
            seen.add(canonical(url))
    words=set(re.findall(r"[a-z0-9_]{4,}|[\u4e00-\u9fff]{2,4}",query.lower()))
    domains=re.findall(r"(?:^|\s)site:([\w.-]+)",query.lower())
    output=[]
    for row in results:
        url=canonical(row.get("url",""))
        host=urlsplit(url).hostname
        if not url or url in seen or (domains and not any(host==d or host.endswith("."+d) for d in domains)):
            continue
        raw=row.get("content") or row.get("snippet") or row.get("summary") or ""
        chunks=re.split(r"\n+|(?<=[。！？])",raw[:120000])
        chunks=[s.strip() for s in chunks if len(s.strip())>=12]
        if not chunks:
            continue
        top=max(range(len(chunks)),key=lambda i:sum(w in chunks[i].lower() for w in words))
        passage=" ".join(" ".join(chunks[top:top+5]).split())[:460]
        if passage in seen:
            continue
        seen.update([url,passage])
        output.append(dict(id="E"+str(len(existing)+len(output)+1),url=url,
                           title=str(row.get("title") or host)[:85],text=passage,
                           origin="网页节选" if row.get("content") else "搜索摘要",
                           retrieved=datetime.now(timezone.utc).isoformat(timespec="minutes")))
        if len(output)==3:
            break
    return output


def matches(data,ctx):
    # 字符级匹配只说明引文在材料中出现，不能据此判定推论为真。
    sources={r["id"]:r["text"] for r in ctx["materials"]}
    raw=data.get("quotes")
    if not isinstance(raw,dict):
        return {}
    result={}
    for ref in data["refs"]:
        s=raw.get(ref)
        if isinstance(s,str) and 6<=len(s.strip())<=100 and s.strip() in sources[ref]:
            result[ref]=s.strip()
    return result
