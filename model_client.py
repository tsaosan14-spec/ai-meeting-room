"""正式讨论与对照实验共用的模型调用和预算计算。"""
import http.client
import json

G = "gemini-3.8-flash"
D = "deepseek-flash"
P = "deepseek-v4-pro"

# 每百万 token 的人民币预算单价，美元按十元预留。
RATES = {G: (15, 75), D: (2, 8), P: (9, 27)}


def bound(model: str, text: str, maximum: int) -> int:
    """按文本字节数、协议余量和最大输出预留费用，单位为百万分之一元。"""
    incoming, outgoing = RATES[model]
    return (len(text.encode("utf-8")) + 1024) * incoming + maximum * outgoing


def invoke(model: str, text: str, maximum: int, key: str) -> tuple[str, int, int, str]:
    if model==G:
        host="generativelanguage.googleapis.com"
        path="/v1beta/openai/chat/completions"
        headers={"Authorization":"Bearer "+key}
        data={"model":G,"messages":[{"role":"user","content":text}],"max_tokens":maximum,"stream":False}
    elif model in (D,P):
        host="api.deepseek.com"
        path="/v1/chat/completions"
        headers={"Authorization":"Bearer "+key}
        data={"model":model,"messages":[{"role":"user","content":text}],
              "max_tokens":maximum,"thinking":{"type":"disabled"},"stream":False}
    else:
        raise ValueError("未知模型")
    headers["Content-Type"]="application/json"
    conn=http.client.HTTPSConnection(host,timeout=70)
    try:
        conn.request("POST",path,json.dumps(data,ensure_ascii=False).encode(),headers)
        res=conn.getresponse()
        if res.status!=200:
            raw=res.read(32000).lower()
            reason=next((label for code,label in [(b"api_key_invalid","凭据无效"),(b"api key not valid","凭据无效"),(b"location is not supported","地区限制"),(b"expired","凭据过期"),(b"permission_denied","权限限制"),(b"invalid_argument","参数错误"),(b"resource_exhausted","额度限制")] if code in raw),"未分类")
            return "",0,0,"HTTP "+str(res.status)+" "+reason
        raw=json.loads(res.read())
    finally:
        conn.close()
    usage=raw["usage"]
    item=raw["choices"][0]
    answer=item["message"]["content"] or ""
    inc=usage["prompt_tokens"]
    out=max(usage["completion_tokens"],usage["total_tokens"]-inc)
    complete=item["finish_reason"]=="stop"
    return answer.strip(),inc,out,"完成" if complete and answer.strip() else "未完整返回"
