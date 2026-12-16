"""실행기 — 브리핑 실행 시작·재개·조회·아침 배치. (Day060 체크포인터, Day061 HITL, Day017 OBO, Day090 Batch)

- 시작: 요청자 토큰을 인가 서버에서 '에이전트 위임 토큰'으로 교환(OBO)해 메모리에만 두고 그래프를 돌린다
- 재개: 승인 단계마다 권한을 확인한다. PB 단계는 그 고객의 담당 PB(briefing:approve)만, 준법 단계는 준법감시인(compliance:approve)만
  최종 승인 순간에만 승인 토큰(60초, notify:send + 내용 해시)을 받아 발송 노드에 넘긴다
- 체크포인터: DATABASE_URL 이 있으면 PostgresSaver, 없으면 SqliteSaver(파일). 서버가 재시작돼도 승인 대기 브리핑이 그대로 남고, 재개하면 대기 지점부터 이어진다
"""
from __future__ import annotations

import concurrent.futures
import logging
import sqlite3
import time
import uuid

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from ..config import settings
from ..domain import Principal, can_access_customer, customers
from ..ops import tracing
from ..ops.ledger import LEDGER
from ..security.aserver import AGENT_SCOPES
from ..security.tokens import exchange
from . import briefing as bf
from .store import make_store

STORE = make_store()
CHECKPOINT_DB = settings.state_dir / "checkpoints.sqlite"


def _make_checkpointer(database_url: str | None = None):
    """DATABASE_URL 이 있으면 PostgresSaver(같은 PostgreSQL), 없거나 실패하면 SqliteSaver(파일). 둘 다 재시작에 견딘다.

    PostgreSQL 은 연결 1개가 아니라 풀로 연다 — Neon 은 유휴 시 컴퓨트를 멈추며 연결을 끊는데, 연결 1개를 쥐고 있으면
    그 뒤로 모든 상태 조회가 실패한다(원장은 보이는데 교정쇄가 비는 증상). 풀은 꺼낼 때마다 연결을 검사해 끊긴 것을 새로 연다.
    """
    url = settings.database_url if database_url is None else database_url
    if url:
        pool = None
        try:
            import psycopg
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            psycopg.connect(url, connect_timeout=5).close()   # 접속할 수 없으면 풀 대기(timeout) 없이 바로 SQLite 로
            pool = ConnectionPool(url, min_size=1, max_size=4, timeout=10, open=True, check=ConnectionPool.check_connection,
                                  kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row, "connect_timeout": 5})
            saver = PostgresSaver(pool)
            saver.setup()
            logging.getLogger(__name__).info("LangGraph 체크포인터: PostgreSQL")
            return saver
        except Exception as e:
            if pool is not None:
                pool.close()
            logging.getLogger(__name__).warning("PostgreSQL 체크포인터 준비 실패 — SQLite 파일로 대체합니다: %s", type(e).__name__)
    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    return SqliteSaver(conn)


GRAPH = bf.build(_make_checkpointer())


class RunError(Exception):
    def __init__(self, status: int, desc: str):
        super().__init__(desc)
        self.status, self.desc = status, desc


def _cfg(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def pending(run_id: str) -> dict | None:
    snap = GRAPH.get_state(_cfg(run_id))
    for t in snap.tasks:
        if t.interrupts:
            return t.interrupts[0].value
    return None


def _finish(run_id: str, t0: float) -> None:
    p = pending(run_id)
    row = STORE.get(run_id) or {}
    STORE.update(run_id, ms=round(row.get("ms", 0) + (time.perf_counter() - t0) * 1000, 1))
    if p:
        tracing.mark_open(run_id)
    else:
        st = GRAPH.get_state(_cfg(run_id)).values.get("status", "")
        tracing.end_trace(run_id, "ok" if st in ("published", "rejected") else "error", outcome=st,
                          cost_usd=LEDGER.run_cost(run_id))


def _drive(inp, run_id: str, progress=None) -> None:
    """그래프를 노드 단위로 진행시키며 진행 상황을 알린다(SSE·화면 진행 표시용, Day008 스트리밍)."""
    for upd in GRAPH.stream(inp, _cfg(run_id), stream_mode="updates"):
        if progress:
            for name in upd:
                if not name.startswith("__"):
                    progress(name)


def start(customer_id: str, requester: Principal, subject_token: str, mode: str = "on_demand", progress=None) -> dict:
    if customer_id not in customers():
        raise RunError(404, "없는 고객")
    if not (requester.role in ("service", "ops") or (requester.role == "pb" and can_access_customer(requester, customer_id))):
        raise RunError(403, "담당 고객의 브리핑만 만들 수 있습니다")
    run_id = f"BR-{settings.today.strftime('%m%d')}-{customer_id}-{uuid.uuid4().hex[:4].upper()}"
    bf.AGENT_TOKENS[run_id] = exchange(subject_token, " ".join(sorted(AGENT_SCOPES)))
    STORE.create(run_id, customer_id, customers()[customer_id]["pb"], mode, requester.username)
    tracing.start_trace(run_id, "briefing", customer=customer_id, mode=mode, requested_by=requester.username)
    t0 = time.perf_counter()
    try:
        _drive({"run_id": run_id, "customer_id": customer_id, "requested_by": requester.username, "mode": mode,
                "as_of": settings.today.isoformat()}, run_id, progress)
    except Exception as e:
        STORE.update(run_id, status="failed")
        STORE.append_log(run_id, {"stage": "error", "text": f"{type(e).__name__}: {e}"[:200]})
        tracing.end_trace(run_id, "error", error=str(e)[:200])
        raise
    finally:
        bf.AGENT_TOKENS.pop(run_id, None)
    _finish(run_id, t0)
    return view(run_id)


ACTIONS = {"pb": {"approve", "edit", "revise", "reject"}, "compliance": {"approve", "reject"}}


def resume(run_id: str, decision: dict, approver: Principal, subject_token: str, progress=None) -> dict:
    row = STORE.get(run_id)
    if not row:
        raise RunError(404, "없는 실행")
    if row["status"] == "archived":
        raise RunError(409, "시연 초기화로 보관된 실행입니다 — 새로 시작해 주세요")
    p = pending(run_id)
    if not p:
        raise RunError(409, "승인 대기 중인 실행이 아닙니다")
    stage, action = p["stage"], decision.get("action")
    if action not in ACTIONS[stage]:
        raise RunError(400, f"{stage} 단계에서 할 수 없는 동작: {action}")
    if stage == "pb" and not (approver.role == "pb" and "briefing:approve" in approver.scope
                              and can_access_customer(approver, row["customer_id"])):
        raise RunError(403, "담당 PB 만 승인할 수 있습니다")
    if stage == "compliance" and not (approver.role == "compliance" and "compliance:approve" in approver.scope):
        raise RunError(403, "준법감시인만 2차 승인할 수 있습니다")
    vals = GRAPH.get_state(_cfg(run_id)).values
    final = action == "approve" and (stage == "compliance" or not vals.get("needs_compliance"))
    if final:
        bf.APPROVAL_TOKENS[run_id] = exchange(subject_token, "notify:send",
                                              approval={"run_id": run_id, "content_hash": vals["content_hash"]})
    if action in ("edit", "revise"):
        bf.AGENT_TOKENS[run_id] = exchange(subject_token, " ".join(sorted(AGENT_SCOPES)))
    if tracing.TRACES.get(run_id) is None:
        tracing.load(run_id)
    with tracing.bind(run_id):
        tracing.event(f"human:{stage}:{action}", "human", by=approver.username, comment=decision.get("comment", "")[:80])
    STORE.append_log(run_id, {"stage": stage, "action": action, "by": approver.username, "comment": decision.get("comment", "")})
    t0 = time.perf_counter()
    try:
        _drive(Command(resume=decision | {"by": approver.username}), run_id, progress)
    finally:
        bf.AGENT_TOKENS.pop(run_id, None)
        bf.APPROVAL_TOKENS.pop(run_id, None)
    _finish(run_id, t0)
    return view(run_id)


def view(run_id: str) -> dict:
    row = STORE.get(run_id)
    if not row:
        raise RunError(404, "없는 실행")
    vals = GRAPH.get_state(_cfg(run_id)).values
    p = pending(run_id)
    partner = vals.get("partner") or {}
    tin, tout = LEDGER.run_tokens(run_id)
    return row | {"pending": p, "draft": vals.get("draft"), "refs": vals.get("refs", {}), "issues": vals.get("issues", []),
                  "history": vals.get("history", []), "plan": vals.get("plan", []), "profile": vals.get("profile", {}),
                  "tainted": vals.get("tainted", False), "result": vals.get("result"),
                  "partner": {k: v for k, v in partner.items() if k != "outlooks"},
                  "cost_usd": LEDGER.run_cost(run_id), "tokens": {"in": tin, "out": tout}}


def batch(requester: Principal, subject_token: str, customer_ids: list[str] | None = None) -> list[dict]:
    """아침 배치: 오늘 브리핑이 없는 고객을 병렬로 만든다(최대 4개 동시)."""
    today = settings.today.strftime("%m%d")
    todo = [c for c in (customer_ids or sorted(customers()))
            if not any(r["run_id"].startswith(f"BR-{today}-{c}") and r["status"] not in ("failed", "archived") for r in STORE.list([c]))]
    out = []
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        futs = {ex.submit(start, c, requester, subject_token, "batch"): c for c in todo}
        for f in concurrent.futures.as_completed(futs):
            try:
                v = f.result()
                out.append({"customer_id": futs[f], "run_id": v["run_id"], "status": v["status"]})
            except Exception as e:
                out.append({"customer_id": futs[f], "error": str(e)[:200]})
    return sorted(out, key=lambda x: x["customer_id"])


def archive_all(by: str) -> dict:
    """시연 초기화(cafepick 방식) — 실행을 지우지 않고 '보관'으로 돌리고, 고객 앱에 나간 브리핑은 발송 취소(retract)로 내려
    아침 배치를 다시 돌릴 수 있게 한다. 발송 원장(outbox·retracted)·실행 원장 기록은 지우지 않는다."""
    from ..mcp import servers
    out = {"archived": 0, "retracted": 0}
    for cid in sorted(customers()):
        for msg in STORE.feed(cid):
            servers.retract_briefing(msg["message_id"], f"시연 초기화({by})")
            STORE.retract_feed(msg["message_id"])
            out["retracted"] += 1
    for row in STORE.list():
        if row["status"] == "archived":
            continue
        STORE.update(row["run_id"], status="archived")
        STORE.append_log(row["run_id"], {"stage": "archive", "text": f"시연 초기화로 보관 — {by}"})
        out["archived"] += 1
    return out
