"""STOCKPICK Morning 리소스 API. (Day006~016 백엔드·인증, Day107 클라이언트 연동, Day111 운영)

실행: uvicorn app.main:app --port 8040   (인가 서버 :8041, 제휴사 A2A 에이전트 :8042)

scope 와 화면
  briefing:read                고객 앱(내 브리핑·포트폴리오·문의) / 임직원 공통 조회
  chat:ask                     브리핑 문의 챗
  briefing:review · approve    PB 워크스테이션(승인 큐·검토·승인·수정·반려)
  compliance:approve           준법 2차 승인
  run:create                   브리핑 생성·아침 배치
  ops:read / ops:admin         운영 콘솔(실행 추적·Gateway·A2A·비용·품질) / 장애 주입·전환(step-up)
  audit:read                   준법 감사 로그(step-up)
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import queue
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .config import ROOT, settings
from .domain import CLASS_LABEL, CLASS_RANK, ROLE_LABEL, Principal, can_access_customer, customers, data, stock_name, stocks, visible_customers
from .security.clients import client_for
from .security.ratelimit import TokenBucket
from .security.tokens import TokenError, verify

log = logging.getLogger("stockpick")
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
bucket = TokenBucket(settings.bucket_capacity, settings.bucket_refill_per_sec)


class State:
    ready = False
    boot_ms = 0.0
    last_batch: str = ""
    batch_result: list = []


state = State()


async def scheduler_loop():
    """아침 배치 스케줄러: 지정 시각이 지나면 하루 한 번, 서비스 토큰(client_credentials)으로 전 고객 브리핑을 만든다."""
    while True:
        try:
            now = dt.datetime.now()
            hh, mm = map(int, settings.morning_batch.split(":"))
            if now.time() >= dt.time(hh, mm) and state.last_batch != settings.today.isoformat():
                await asyncio.to_thread(run_batch_as_service)
        except Exception as e:  # 배치 실패는 다음 주기에 다시 시도한다
            log.info(json.dumps({"event": "batch_error", "error": str(e)[:200]}))
        await asyncio.sleep(60)


def run_batch_as_service() -> list:
    from .agents import runner
    from .security.tokens import service_token
    tok = service_token()
    p, _ = verify(tok)
    state.last_batch = settings.today.isoformat()
    state.batch_result = runner.batch(p, tok)
    log.info(json.dumps({"event": "morning_batch", "runs": len(state.batch_result)}))
    return state.batch_result


@asynccontextmanager
async def lifespan(app: FastAPI):
    t = time.perf_counter()
    from .gateway.gateway import gateway
    from .lake.runtime import lake
    await asyncio.to_thread(lake)
    await asyncio.to_thread(gateway)
    state.ready, state.boot_ms = True, round((time.perf_counter() - t) * 1000)
    log.info(json.dumps({"event": "ready", "ms": state.boot_ms}))
    task = asyncio.create_task(scheduler_loop()) if settings.scheduler_on and settings.morning_batch else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="STOCKPICK Morning API", version="1.0.0", lifespan=lifespan,
              description="한빛증권 고객 아침 브리핑 멀티에이전트 플랫폼 API (교육용 가상 데이터)")


@app.middleware("http")
async def access_log(request: Request, call_next):
    rid = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
    t = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    log.info(json.dumps({"event": "http", "rid": rid, "method": request.method, "path": request.url.path,
                         "status": response.status_code, "ms": round((time.perf_counter() - t) * 1000, 1)}))
    return response


# ---------------------------------------------------------------- 인가
PRM_PATH = "/.well-known/oauth-protected-resource"
SCOPES = ["briefing:read", "chat:ask", "briefing:review", "briefing:approve", "compliance:approve", "run:create", "ops:read",
          "ops:admin", "audit:read", "lake:read"]
bearer = HTTPBearer(auto_error=False)


def oauth_challenge(e: TokenError, prm_url: str) -> HTTPException:
    parts = [f'resource_metadata="{prm_url}"', f'error="{e.error}"']
    if e.status == 403 and e.scope:
        parts.append(f'scope="{e.scope}"')
    return HTTPException(e.status, {"error": e.error, "error_description": e.desc, "scope": e.scope or None},
                         headers={"WWW-Authenticate": "Bearer " + ", ".join(parts)})


class Caller:
    def __init__(self, p: Principal, token: str):
        self.p, self.token = p, token


def require(*scopes: str):
    def dep(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Caller:
        prm_url = str(request.base_url).rstrip("/") + PRM_PATH
        if cred is None:
            raise oauth_challenge(TokenError("invalid_token", "Bearer 토큰이 필요합니다"), prm_url)
        try:
            p, claims = verify(cred.credentials, set(scopes))
            if p.role != "service" and claims.get("client_id") != client_for(p.role):   # 고객 앱 토큰으로 임직원 API 를 못 쓴다(그 반대도)
                raise TokenError("invalid_token", "이 로그인 창용으로 발급된 토큰이 아닙니다(client 불일치)")
        except TokenError as e:
            raise oauth_challenge(e, prm_url) from e
        if not bucket.allow(p.username):
            wait = max(1, round(bucket.retry_after(p.username)))
            raise HTTPException(429, "요청이 너무 많습니다. 잠시 후 다시 시도하세요", headers={"Retry-After": str(wait)})
        return Caller(p, cred.credentials)
    return dep


def _run_error(e) -> HTTPException:
    return HTTPException(e.status, e.desc)


# ---------------------------------------------------------------- 공개
def _boot_build() -> str:
    try:
        from .buildsig import code_hash
        return code_hash()
    except Exception:
        return ""


BUILD = _boot_build()  # 기동 시점의 코드 해시 — 요청마다 계산하면 옛 프로세스도 새 해시를 보고해 화면이 좀비 서버를 채택한다


@app.get("/health")
def health():
    from .agents.llm import LLM
    return {"status": "ok" if state.ready else "starting", "build": BUILD, "model": LLM.name, "today": settings.today.isoformat(),
            "boot_ms": state.boot_ms, "scheduler": settings.morning_batch if settings.scheduler_on else "off"}


@app.get(PRM_PATH)
def prm():
    return {"resource": settings.resource_uri, "authorization_servers": [settings.as_url], "scopes_supported": SCOPES,
            "bearer_methods_supported": ["header"], "resource_name": "STOCKPICK Morning API"}


@app.get("/public/overview")
def public_overview():
    """로그인 화면용 공개 지표(고객 정보 없음): 서비스 규모·품질 게이트 결과·시세 전광판(지수와 종목의 전일 종가 — 공개 시장 정보)."""
    rep = _report()
    from .mcp.servers import quote
    tape = [{k: q[k] for k in ("name", "close", "change_pct")} for q in (quote(c) for c in ["KOSPI", *stocks()])]
    return {"today": settings.today.isoformat(), "customers": len(customers()), "stocks": len(stocks()),
            "gate": rep.get("release", {}).get("release"), "golden": rep.get("golden", {}).get("pass_rate"),
            "agents": 7, "mcp_servers": 5, "tape": tape}


# ---------------------------------------------------------------- 공통
@app.get("/me")
def me(c: Caller = Depends(require("briefing:read"))):
    from .security.aserver import USERS
    p = c.p
    u = USERS.get(p.username, {})
    out = {"username": p.username, "name": p.name, "role": p.role, "role_label": ROLE_LABEL.get(p.role, p.role),
           "title": u.get("title", ""), "scope": sorted(p.scope), "max_class": p.max_class, "class_label": CLASS_LABEL[p.max_class],
           "today": settings.today.isoformat()}
    if p.role == "customer":
        cu = customers()[p.customer_id]
        out |= {"customer_id": p.customer_id, "risk_profile": cu["risk"], "channel": cu["channel"],
                "pb": USERS.get(cu["pb"], {}).get("name", ""), "since": cu["since"]}
    else:
        out["customers"] = visible_customers(p)
    return out


# ---------------------------------------------------------------- 고객
@app.get("/feed")
def feed(c: Caller = Depends(require("briefing:read"))):
    from .agents.runner import STORE
    if c.p.role != "customer":
        raise HTTPException(403, "고객 전용")
    return {"items": STORE.feed(c.p.customer_id)}


def _portfolio_view(cid: str) -> dict:
    from .mcp.servers import quote
    rows, total, prev, cost = [], 0.0, 0.0, 0.0
    for h in data()["holdings"].get(cid, []):
        q = quote(h["code"])
        val = q["close"] * h["qty"]
        total, prev, cost = total + val, prev + q["prev_close"] * h["qty"], cost + h["avg_price"] * h["qty"]
        rows.append({"code": h["code"], "name": stock_name(h["code"]), "qty": h["qty"], "avg_price": h["avg_price"], "close": q["close"],
                     "change_pct": q["change_pct"], "value": val, "pnl": val - h["avg_price"] * h["qty"],
                     "pnl_pct": round((q["close"] / h["avg_price"] - 1) * 100, 2), "spark": q["spark"],
                     "sector": stocks()[h["code"]]["sector"], "volatility": stocks()[h["code"]]["volatility"]})
    for r in rows:
        r["weight"] = round(r["value"] / total * 100, 1) if total else 0
    return {"customer_id": cid, "as_of": rows[0]["spark"] and quote(rows[0]["code"])["date"] if rows else "", "total": total,
            "day_change": total - prev, "day_change_pct": round((total / prev - 1) * 100, 2) if prev else 0, "pnl": total - cost,
            "pnl_pct": round((total / cost - 1) * 100, 2) if cost else 0, "holdings": rows}


@app.get("/portfolio")
def portfolio(customer_id: str = "", c: Caller = Depends(require("briefing:read"))):
    cid = c.p.customer_id if c.p.role == "customer" else customer_id
    if not cid or not can_access_customer(c.p, cid):
        raise HTTPException(404, "없는 고객")
    return _portfolio_view(cid)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=300)


@app.post("/chat")
def chat(body: AskIn, c: Caller = Depends(require("chat:ask"))):
    from .agents.runner import STORE
    from .chat.service import ask
    feed_items = STORE.feed(c.p.customer_id) if c.p.role == "customer" else []
    return ask(body.question, c.p, feed_items)


class FeedbackIn(BaseModel):
    run_id: str
    score: float = Field(ge=0, le=1)
    comment: str = Field("", max_length=300)


@app.post("/feedback")
def feedback(body: FeedbackIn, c: Caller = Depends(require("briefing:read"))):
    from .agents.runner import STORE
    if c.p.role != "customer" or not any(f["run_id"] == body.run_id for f in STORE.feed(c.p.customer_id)):
        raise HTTPException(404, "내 브리핑이 아닙니다")
    STORE.add_feedback(body.run_id, c.p.customer_id, c.p.username, "thumbs", body.score, body.comment)
    return {"ok": True}


# ---------------------------------------------------------------- 임직원: 실행·승인
def _scope_runs(p: Principal) -> list[str] | None:
    if p.role in ("compliance", "ops"):
        return None
    return visible_customers(p)


@app.get("/customers")
def customer_list(c: Caller = Depends(require("briefing:review"))):
    from .agents.runner import STORE
    from .security.aserver import USERS
    out = []
    for cid in visible_customers(c.p):
        cu = customers()[cid]
        pv = _portfolio_view(cid)
        last = STORE.latest_for(cid)
        out.append({"customer_id": cid, "name": cu["name"], "risk_profile": cu["risk"], "channel": cu["channel"],
                    "pb": USERS.get(cu["pb"], {}).get("name", ""), "total": pv["total"], "day_change_pct": pv["day_change_pct"],
                    "holdings": [h["name"] for h in pv["holdings"]], "detail": [{k: h[k] for k in ("name", "change_pct", "weight", "pnl_pct", "volatility")}
                                                                                for h in pv["holdings"]], "last_run": last})
    return {"customers": out}


@app.get("/runs")
def runs(status: str = "", c: Caller = Depends(require("briefing:read"))):
    from .agents.runner import STORE
    if c.p.role == "customer":
        raise HTTPException(403, "임직원 전용")
    rows = STORE.list(_scope_runs(c.p), status or None)
    names = {cid: cu["name"] for cid, cu in customers().items()}
    return {"runs": [r | {"customer": names.get(r["customer_id"], "")} for r in rows if r["status"] != "archived"]}


def _visible_run(run_id: str, p: Principal) -> dict:
    from .agents.runner import STORE
    row = STORE.get(run_id)
    if not row or p.role == "customer" or not (p.role in ("compliance", "ops") or can_access_customer(p, row["customer_id"])):
        raise HTTPException(404, "없는 실행")       # 남의 고객 실행은 '없음'과 같은 응답
    return row


@app.get("/runs/{run_id}")
def run_view(run_id: str, c: Caller = Depends(require("briefing:read"))):
    from .agents import runner
    _visible_run(run_id, c.p)
    v = runner.view(run_id)
    v["customer"] = customers()[v["customer_id"]]["name"]
    return v


@app.get("/runs/{run_id}/trace")
def run_trace(run_id: str, c: Caller = Depends(require("briefing:read"))):
    from .ops import tracing
    _visible_run(run_id, c.p)
    return {"run_id": run_id, "tree": tracing.tree(run_id)}


class RunIn(BaseModel):
    customer_id: str


@app.post("/runs")
def create_run(body: RunIn, c: Caller = Depends(require("run:create"))):
    from .agents import runner
    try:
        return runner.start(body.customer_id, c.p, c.token)
    except runner.RunError as e:
        raise _run_error(e) from e


@app.post("/runs/stream")
def create_run_stream(body: RunIn, c: Caller = Depends(require("run:create"))):
    """SSE: 노드가 끝날 때마다 진행 이벤트, 마지막에 결과 요약. (Day008)"""
    from .agents import runner
    q: queue.Queue = queue.Queue()

    def work():
        try:
            v = runner.start(body.customer_id, c.p, c.token, progress=lambda n: q.put({"event": "node", "node": n}))
            q.put({"event": "done", "run_id": v["run_id"], "status": v["status"]})
        except Exception as e:
            q.put({"event": "error", "error": getattr(e, "desc", str(e))[:200]})
        q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def events():
        while (item := q.get()) is not None:
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")


class DecisionIn(BaseModel):
    action: str = Field(pattern="^(approve|edit|revise|reject)$")
    comment: str = Field("", max_length=300)
    edits: dict | None = None


@app.post("/runs/{run_id}/decision")
def decide(run_id: str, body: DecisionIn, c: Caller = Depends(require("briefing:review"))):
    from .agents import runner
    _visible_run(run_id, c.p)
    try:
        return runner.resume(run_id, body.model_dump(exclude_none=True), c.p, c.token)
    except runner.RunError as e:
        raise _run_error(e) from e


class BatchIn(BaseModel):
    customer_ids: list[str] | None = None


@app.post("/batch")
def batch(body: BatchIn, c: Caller = Depends(require("run:create"))):
    from .agents import runner
    ids = body.customer_ids
    if c.p.role == "pb":
        ids = [x for x in (ids or visible_customers(c.p)) if can_access_customer(c.p, x)]
    return {"results": runner.batch(c.p, c.token, ids)}


# ---------------------------------------------------------------- 운영 콘솔
def _report() -> dict:
    p = ROOT / "eval" / "report.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


@app.post("/ops/demo/reset")
def ops_demo_reset(c: Caller = Depends(require("ops:admin"))):
    """데모 상태 초기화(시연용) — 실행을 지우지 않고 보관 처리하고, 고객 앱에 나간 브리핑은 발송 취소로 내리고,
    장애 주입을 해제한 뒤 아침 배치를 다시 돌린다. 발송 원장(outbox·retracted)·실행 원장 기록은 지우지 않는다."""
    import httpx

    from .a2a import client as a2ac
    from .a2a.client import BREAKER
    from .a2a.partner import ADMIN_KEY
    from .agents import runner
    archived = runner.archive_all(c.p.username)
    BREAKER.reset()
    try:
        http = a2ac.TRANSPORT["http"] or httpx.Client(timeout=4)
        base = a2ac.TRANSPORT["base"] or settings.partner_url
        http.post(f"{base}/admin/faults", json={"mode": "none"}, headers={"X-Admin-Key": ADMIN_KEY})
    except Exception:
        pass  # 제휴사 서버가 안 떠 있으면 장애 해제는 건너뜀
    results = run_batch_as_service()
    log.info(json.dumps({"event": "demo_reset", "by": c.p.username} | archived))
    return {"archived": archived, "batch": results}


@app.get("/ops/overview")
def ops_overview(c: Caller = Depends(require("ops:read"))):
    from .a2a.client import BREAKER, CALLS
    from .agents.runner import GRAPH, STORE
    from .chat.service import CACHE, HISTORY
    from .gateway.gateway import gateway
    from .ops import tracing
    from .ops.ledger import LEDGER
    rows = [r for r in STORE.list(None) if r["status"] != "archived"]   # 시연 초기화로 보관된 실행은 대시보드에서 뺀다(원장에는 남음)
    by_status: dict = {}
    for r in rows:
        by_status[r["status_label"]] = by_status.get(r["status_label"], 0) + 1
    g = gateway()
    lat = sorted(r["ms"] for r in rows if r["ms"])
    return {"today": settings.today.isoformat(), "runs": len(rows), "by_status": by_status,
            "p50_ms": lat[len(lat) // 2] if lat else 0, "p95_ms": lat[int(len(lat) * 0.95) - 1] if lat else 0,
            "cost": LEDGER.summary(), "cache": CACHE.stats(), "otel": tracing.otel_summary(),
            "backends": {"store": STORE.backend, "checkpoint": type(GRAPH.checkpointer).__name__,
                         "cache": CACHE.backend, "history": HISTORY.backend},
            "gateway": {"calls": len(g.audit), "denied": sum(1 for a in g.audit if a["decision"] == "deny"),
                        "security_events": len(g.security_events)},
            "a2a": {"breaker": BREAKER.state(), "calls": len(CALLS), "failures": sum(1 for x in CALLS if x["status"] != "completed")},
            "feedback": STORE.feedback_summary(), "last_batch": state.last_batch, "batch": state.batch_result,
            "scheduler": settings.morning_batch if settings.scheduler_on else "off", "recent": rows[:12]}


@app.get("/ops/gateway")
def ops_gateway(c: Caller = Depends(require("ops:read"))):
    from .gateway.gateway import gateway
    from .gateway.security import review_marketplace
    g = gateway()
    return {"registry": g.registry_view(), "attestation": g.attestation(), "audit": g.audit[-60:][::-1],
            "security_events": g.security_events[-30:][::-1], "marketplace": review_marketplace(), "per_min": g.per_min}


@app.get("/ops/a2a")
def ops_a2a(c: Caller = Depends(require("ops:read"))):
    from .a2a.client import BREAKER, CALLS, TRUST, A2AClient, Permanent, Transient
    from .agents.briefing import PARTNER_MODE
    try:
        card, err = A2AClient().discover(), ""
    except (Permanent, Transient) as e:
        card, err = None, str(e)
    return {"card": card, "error": err, "breaker": BREAKER.state(), "failures": BREAKER.failures, "mode": PARTNER_MODE["mode"],
            "calls": CALLS[::-1][:20], "trust": {k: {kk: vv for kk, vv in v.items() if kk != "public_pem"} for k, v in TRUST.items()}}


class FaultIn(BaseModel):
    mode: str = Field(pattern="^(none|slow|error503|bad_card|tampered_card)$")


@app.post("/ops/a2a/fault")
def ops_fault(body: FaultIn, c: Caller = Depends(require("ops:admin"))):
    """제휴사 장애 주입(시연용) — 운영자 step-up(ops:admin) 필요."""
    import httpx

    from .a2a import client as a2ac
    from .a2a.partner import ADMIN_KEY
    http = a2ac.TRANSPORT["http"] or httpx.Client(timeout=4)
    base = a2ac.TRANSPORT["base"] or settings.partner_url
    r = http.post(f"{base}/admin/faults", json={"mode": body.mode}, headers={"X-Admin-Key": ADMIN_KEY})
    return {"partner": r.json()}


class ModeIn(BaseModel):
    mode: str = Field(pattern="^(stream|poll|webhook)$")


@app.post("/ops/a2a/mode")
def ops_mode(body: ModeIn, c: Caller = Depends(require("ops:admin"))):
    from .agents.briefing import PARTNER_MODE
    PARTNER_MODE["mode"] = body.mode
    return PARTNER_MODE


@app.post("/ops/a2a/reset")
def ops_reset(c: Caller = Depends(require("ops:admin"))):
    from .a2a.client import BREAKER
    BREAKER.reset()
    return {"breaker": BREAKER.state()}


@app.get("/ops/costs")
def ops_costs(c: Caller = Depends(require("ops:read"))):
    from .ops.ledger import LEDGER, PRICES
    return LEDGER.summary() | {"prices": PRICES}


@app.get("/ops/quality")
def ops_quality(c: Caller = Depends(require("ops:read"))):
    from .agents.runner import STORE
    return {"report": _report(), "feedback": STORE.feedback_summary()}


@app.get("/ops/lake")
def ops_lake(c: Caller = Depends(require("briefing:read"))):
    from .lake.runtime import lake
    if c.p.role == "customer":
        raise HTTPException(403, "임직원 전용")
    L = lake()
    return {"layers": L.report.summary(), "documents": L.documents(c.p.max_class), "max_class": c.p.max_class,
            "chunks": sum(1 for x in L.chunks if CLASS_RANK[x.cls] <= CLASS_RANK[c.p.max_class])}


@app.get("/ops/graph")
def ops_graph(c: Caller = Depends(require("briefing:read"))):
    from .agents.runner import GRAPH
    g = GRAPH.get_graph()
    return {"nodes": [n for n in g.nodes if not n.startswith("__")],
            "edges": [{"from": e.source, "to": e.target, "conditional": e.conditional} for e in g.edges],
            "mermaid": g.draw_mermaid()}


@app.get("/audit")
def audit(c: Caller = Depends(require("audit:read"))):
    """준법 감사(step-up): 승인·반려 기록, Gateway 감사 로그, 로그인·권한 상승 기록(인가 서버가 남긴 파일)."""
    from .agents.runner import STORE
    from .gateway.gateway import gateway
    from .security.aserver import recent_audit
    rows = STORE.list(None)
    decisions = [{"run_id": r["run_id"], "customer_id": r["customer_id"], **e} for r in rows for e in r["log"]]
    return {"decisions": decisions, "gateway": gateway().audit[-100:][::-1], "security_events": gateway().security_events[::-1],
            "auth": recent_audit()}


# ---------------------------------------------------------------- A2A 웹훅 수신
@app.post("/a2a/webhook")
async def a2a_webhook(request: Request):
    from .a2a.client import WEBHOOK_INBOX, verify_webhook
    raw = await request.body()
    if not verify_webhook(raw, request.headers.get("X-A2A-Signature", "")):
        raise HTTPException(401, "서명 검증 실패")
    body = json.loads(raw)
    WEBHOOK_INBOX[body["id"]] = body
    return {"ok": True}
