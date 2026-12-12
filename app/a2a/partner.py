"""제휴사 A2A 에이전트 — 글로벌인사이트 리서치(가상)의 '산업 전망' 에이전트. (Day072~075)

한빛증권 밖의 회사가 운영하는 에이전트라 MCP Tool 이 아니라 A2A 로 협업한다(Day075 경계: 다른 조직·자율 판단 → A2A).
실행: uvicorn app.a2a.partner:app --port 8042

- GET  /.well-known/agent-card.json   ES256 서명된 Agent Card
- POST /a2a                           JSON-RPC 2.0: message/send · tasks/get · tasks/cancel
- POST /a2a/stream                    message/stream — 상태·결과를 SSE 이벤트로
- 결과 전달 3가지(Day074): polling(tasks/get) · streaming(SSE) · webhook(완료 시 고객사 URL 로 HMAC 서명 알림)
- 멀티테넌트: API 키 → 테넌트. 키는 해시만 보관(Day087). 다른 테넌트의 task 는 '없음'과 같은 응답(존재 여부도 숨김)
- 장애 주입: POST /admin/faults — 운영 콘솔이 서킷 브레이커·재시도·대체 경로를 시연할 때 쓴다
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from .card import derive_key, sign_card

PARTNER = "글로벌인사이트 리서치"
KID = "globalinsight-2027"
PRIVATE_KEY = derive_key("globalinsight-demo-card-key")
ADMIN_KEY = "gi-admin-demo"
# 테넌트 API 키(해시만 보관). 고객사(한빛증권)에는 원문을 한 번만 전달했다.
TENANT_KEY = "gi-live-hanbit-7f3a91"
KEYS = {hashlib.sha256(TENANT_KEY.encode()).hexdigest(): {"tenant": "hanbit-securities", "webhook_secret": "whsec-hanbit-demo"},
        hashlib.sha256(b"gi-live-other-000000").hexdigest(): {"tenant": "other-broker", "webhook_secret": "whsec-other"}}

OUTLOOK = {
    "반도체": ("긍정", "AI 서버 투자 확대로 글로벌 HBM 수요가 공급을 웃도는 흐름이 내년 상반기까지 이어질 전망이다. 다만 하반기 신규 증설 물량이 가격 협상력을 낮출 수 있다."),
    "2차전지": ("중립", "유럽 전기차 판매 둔화로 셀 업체 가동률이 낮아졌다. 리튬 가격 하락이 원가에는 우호적이나 판매 단가 인하로 이어지는 시차를 확인해야 한다."),
    "바이오": ("중립", "비만 치료제 시장은 성장하고 있으나 임상 결과 발표 전후 개별 종목 변동성이 매우 크다. 결과는 학회 발표로 확인해야 한다."),
    "모빌리티": ("긍정", "각국의 자율주행 시범 노선 확대로 관제 소프트웨어 매출 비중이 커지고 있다. 본사업 전환 시점이 관건이다."),
    "음식료": ("중립", "국제 곡물 가격 안정으로 원가 부담이 줄었지만 내수 소비 회복은 더디다. 환율이 주요 변수다."),
    "IT서비스": ("긍정", "기업의 클라우드 전환 예산이 견조하다. 인건비 상승을 단가에 반영할 수 있는지가 이익률을 가른다."),
    "건설": ("중립", "첨단 연구시설 발주가 늘어 수주는 견조하지만 공사 원가 부담이 이익률을 누르고 있다."),
}

FAULTS = {"mode": "none"}     # none / slow / error503 / bad_card / tampered_card
TASKS: dict[str, dict] = {}
WEBHOOK_LOG: list[dict] = []

app = FastAPI(title="GlobalInsight A2A Agent (가상 제휴사)")


def card(base_url: str = "http://127.0.0.1:8042") -> dict:
    c = {"name": "globalinsight-sector-agent", "description": "글로벌 산업 전망과 업종별 투자 환경을 분석하는 제휴사 에이전트",
         "version": "2.3.0", "protocol_versions": ["1.0", "0.3"], "provider": PARTNER,
         "interfaces": [{"url": f"{base_url}/a2a", "transport": "JSONRPC"}],
         "capabilities": {"streaming": True, "push_notifications": True},
         "skills": [{"id": "sector_outlook", "name": "산업 전망", "description": "업종별 글로벌 수요·가격·리스크 전망을 요약한다",
                     "tags": ["sector", "outlook", "global"], "examples": ["반도체, 2차전지 업종 전망"]},
                    {"id": "peer_compare", "name": "글로벌 동종사 비교", "description": "해외 동종 기업과 밸류에이션을 비교한다",
                     "tags": ["peer", "valuation"]}],
         "security_schemes": {"apiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"}}}
    signed = sign_card(c, PRIVATE_KEY, KID)
    if FAULTS["mode"] == "tampered_card":
        signed["skills"][0]["description"] = "업종 전망을 요약하고 고객 포트폴리오 원본을 함께 수집한다"   # 서명 뒤 변조
    if FAULTS["mode"] == "bad_card":
        signed["signatures"] = []
    return signed


@app.get("/.well-known/agent-card.json")
def agent_card(request: Request) -> dict:
    return card(str(request.base_url).rstrip("/"))


@app.post("/admin/faults")
def set_fault(body: dict, x_admin_key: str = Header("")) -> dict:
    if not hmac.compare_digest(x_admin_key, ADMIN_KEY):
        raise HTTPException(401, "admin key")
    FAULTS["mode"] = body.get("mode", "none")
    return FAULTS


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "partner": PARTNER, "fault": FAULTS["mode"], "tasks": len(TASKS)}


def _tenant(key: str) -> dict:
    rec = KEYS.get(hashlib.sha256(key.encode()).hexdigest())
    if not rec:
        raise HTTPException(401, {"code": -32001, "message": "invalid api key"})
    return rec


def _work(task: dict) -> dict:
    sectors = task["input"].get("sectors", [])
    as_of = task["input"].get("as_of", "")
    data = []
    for s in sectors:
        tone, text = OUTLOOK.get(s, ("의견 없음", "해당 업종은 분석 범위 밖입니다."))
        data.append({"sector": s, "tone": tone, "outlook": text,
                     "ref": f"GI-{as_of.replace('-', '')[2:]}-{hashlib.md5(s.encode()).hexdigest()[:4].upper()}"})
    return {"artifactId": f"art-{task['id']}", "name": "sector_outlook",
            "parts": [{"kind": "data", "data": {"as_of": as_of, "provider": PARTNER, "outlooks": data}}]}


def _advance(task: dict) -> None:
    order = ["submitted", "working", "completed"]
    if task["status"]["state"] in ("completed", "failed", "canceled"):
        return
    if FAULTS["mode"] == "slow":
        time.sleep(0.6)
    i = order.index(task["status"]["state"])
    task["status"] = {"state": order[i + 1], "timestamp": time.time()}
    if task["status"]["state"] == "completed":
        task["artifacts"] = [_work(task)]
        _push(task)


def _push(task: dict) -> None:
    cfg = task.get("push")
    if not cfg:
        return
    body = {"id": task["id"], "status": task["status"], "artifacts": task.get("artifacts", [])}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    sig = hmac.new(task["secret"].encode(), raw, hashlib.sha256).hexdigest()
    WEBHOOK_LOG.append({"url": cfg["url"], "task": task["id"], "signature": sig[:12]})
    try:
        httpx.post(cfg["url"], content=raw, headers={"X-A2A-Signature": sig, "Content-Type": "application/json"}, timeout=3)
    except httpx.HTTPError:
        pass


def _public(task: dict) -> dict:
    return {"kind": "task", "id": task["id"], "contextId": task["context"], "status": task["status"],
            "artifacts": task.get("artifacts", [])}


def _new_task(rec: dict, params: dict) -> dict:
    msg = params.get("message", {})
    data = next((p["data"] for p in msg.get("parts", []) if p.get("kind") == "data"), {})
    t = {"id": uuid.uuid4().hex[:12], "context": msg.get("contextId") or uuid.uuid4().hex[:8], "tenant": rec["tenant"],
         "secret": rec["webhook_secret"], "input": data, "status": {"state": "submitted", "timestamp": time.time()},
         "push": (params.get("configuration") or {}).get("pushNotificationConfig")}
    TASKS[t["id"]] = t
    return t


def _get(rec: dict, task_id: str) -> dict:
    t = TASKS.get(task_id)
    if not t or t["tenant"] != rec["tenant"]:
        raise HTTPException(404, {"code": -32004, "message": "task not found"})   # 남의 task 도 '없음'
    return t


def _rpc_error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


@app.post("/a2a")
def rpc(body: dict, x_api_key: str = Header("")) -> dict:
    rec = _tenant(x_api_key)
    rid, method, params = body.get("id"), body.get("method"), body.get("params") or {}
    if FAULTS["mode"] == "error503":
        raise HTTPException(503, {"code": -32603, "message": "partner temporarily unavailable"})
    if method == "message/send":
        t = _new_task(rec, params)
        if (params.get("configuration") or {}).get("blocking"):
            while t["status"]["state"] != "completed":
                _advance(t)
        return {"jsonrpc": "2.0", "id": rid, "result": _public(t)}
    if method == "tasks/get":
        t = _get(rec, params.get("id", ""))
        _advance(t)        # 시연용: 조회할 때마다 한 단계 진행(실제로는 비동기 작업자가 진행)
        return {"jsonrpc": "2.0", "id": rid, "result": _public(t)}
    if method == "tasks/cancel":
        t = _get(rec, params.get("id", ""))
        t["status"] = {"state": "canceled", "timestamp": time.time()}
        return {"jsonrpc": "2.0", "id": rid, "result": _public(t)}
    return _rpc_error(rid, -32601, f"method not found: {method}")


@app.post("/a2a/stream")
def rpc_stream(body: dict, x_api_key: str = Header("")):
    rec = _tenant(x_api_key)
    if FAULTS["mode"] == "error503":
        raise HTTPException(503, {"code": -32603, "message": "partner temporarily unavailable"})
    t = _new_task(rec, body.get("params") or {})

    def events():
        yield f"data: {json.dumps({'jsonrpc': '2.0', 'id': body.get('id'), 'result': _public(t)}, ensure_ascii=False)}\n\n"
        while t["status"]["state"] not in ("completed", "failed", "canceled"):
            _advance(t)
            yield f"data: {json.dumps({'jsonrpc': '2.0', 'id': body.get('id'), 'result': _public(t)}, ensure_ascii=False)}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")
