"""고객 아침 브리핑 멀티에이전트 워크플로우 (LangGraph). (Day056~063, Day102~106)

  plan ──Send──▶ analyst×N(사내 리서치) ∥ scout×N(시세·뉴스) ∥ macro(지수·시장) ∥ partner(A2A 제휴사) ──▶ writer ⇄ critic
                                                                                                          │
           ┌──────────────────────────────────────────────────────────────────────────────────────────────┘
           ▼
     review [HITL: 담당 PB] ── 승인 ──▶ (준법 필요?) compliance_review [HITL: 준법감시인] ──▶ publish(saga) ──▶ END
           │ 수정(편집) → apply_edit → critic → review      │ 재작성 요청 → writer      │ 반려 → archive

- Plan-and-Execute(Day056): plan 이 보유 종목을 등락 순으로 정렬하고 작업 목록을 만든다. 종목 수만큼 Send 로 병렬 실행(Day058 map-reduce)
- Planner-Executor-Critic(Day062·104): critic 이 근거·숫자·준법·정보교류차단·외부 데이터 흔적을 검사하고, 고칠 수 있으면 writer 로 돌려보낸다(최대 2회)
- HITL(Day061·106): interrupt 로 멈추고 Command(resume=…) 로 재개. 체크포인터(SQLite)가 있어 서버가 재시작돼도 승인 대기가 남는다
- 토큰은 상태(체크포인트)에 넣지 않는다 — 실행 중에만 메모리(side channel)에 두고, 재개할 때 다시 교환한다
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import operator
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from ..config import settings
from ..domain import CLASS_RANK, josa, risk_notice_text, stock_name
from ..gateway.gateway import GatewayError, gateway
from ..gateway.security import INSTRUCTION
from ..lake.masking import PATTERNS as PII_PATTERNS
from ..mcp.servers import DISCLAIMER
from ..ops import tracing
from .llm import polish

AGENT_TOKENS: dict[str, str] = {}      # run_id → 에이전트 위임 토큰(Gateway 용, notify:send 없음)
APPROVAL_TOKENS: dict[str, str] = {}   # run_id → 승인 토큰(60초, notify:send + approval 클레임)
PARTNER_MODE = {"mode": "stream"}      # 운영 콘솔에서 stream / poll / webhook 전환
SANITIZED = "[지시문 제거]"


class S(TypedDict, total=False):
    run_id: str
    customer_id: str
    requested_by: str
    mode: str
    as_of: str
    profile: dict
    plan: list
    target: dict
    evidence: Annotated[list, operator.add]
    signals: Annotated[list, operator.add]
    macro: dict
    partner: dict
    tainted: Annotated[bool, operator.or_]
    refs: dict
    draft: dict
    revision: int
    issues: list
    feedback: list
    history: Annotated[list, operator.add]
    route: str
    needs_compliance: bool
    pb_decision: dict
    comp_decision: dict
    content_hash: str
    status: str
    result: dict


def _store():
    from .runner import STORE
    return STORE


def _gw(s: S, tool: str, args: dict):
    return gateway().call(AGENT_TOKENS.get(s["run_id"], ""), tool, args, run_id=s["run_id"])


def node(name: str):
    """노드 공통 껍데기: 실행 트리에 노드 실행을 남긴다."""
    def deco(fn):
        def wrapped(s: S):
            with tracing.bind(s["run_id"]), tracing.span(f"node:{name}", "node"):
                return fn(s)
        wrapped.__name__ = fn.__name__
        return wrapped
    return deco


# ====================================================================== plan
@node("plan")
def plan(s: S) -> dict:
    profile = _gw(s, "portfolio.get_portfolio", {"customer_id": s["customer_id"]})
    codes = [h["code"] for h in profile["holdings"]]
    quotes = {q["code"]: q for q in _gw(s, "market.get_quotes", {"codes": codes})}
    holdings = sorted(profile["holdings"], key=lambda h: -abs(quotes.get(h["code"], {}).get("change_pct", 0)))
    profile["holdings"] = holdings
    sectors = sorted({h["sector"] for h in holdings})
    steps = [f"보유 {len(holdings)}종목 시세·뉴스 확인(외부 데이터) — 등락 순: " + ", ".join(h["name"] for h in holdings),
             "종목별 사내 리서치·공시 검색(고객 공개 등급만)",
             f"제휴사 에이전트에 업종 전망 위임(A2A): {', '.join(sectors)}",
             "브리핑 초안 작성 → 근거·준법 검증(critic) → 담당 PB 승인"]
    if any(h["risk_notice"] for h in holdings):
        steps.append("투자성향보다 변동성이 큰 종목 위험 고지 포함: " + ", ".join(h["name"] for h in holdings if h["risk_notice"]))
    return {"profile": profile, "plan": steps, "revision": 0, "status": "running",
            "history": [{"stage": "plan", "text": f"{len(holdings)}종목·{len(sectors)}업종 계획"}]}


def fan_out(s: S) -> list[Send]:
    sends = [Send("analyst", {"run_id": s["run_id"], "target": h}) for h in s["profile"]["holdings"]]
    sends += [Send("scout", {"run_id": s["run_id"], "target": h}) for h in s["profile"]["holdings"]]
    sends += [Send("macro", {"run_id": s["run_id"]}), Send("partner", {"run_id": s["run_id"], "profile": s["profile"],
                                                                       "as_of": s["as_of"]})]
    return sends


# ====================================================================== 수집 에이전트 (병렬)
HEADER_RE = re.compile(r"^작성:")


@node("analyst")
def analyst(s: S) -> dict:
    h = s["target"]
    hits = _gw(s, "knowledge.search_research", {"query": f"{h['name']} 실적 전망 리스크 투자의견", "tickers": [h["code"]], "k": 5})
    disc = _gw(s, "knowledge.search_research", {"query": f"{h['name']} 공시 공시유형 주요내용", "tickers": [h["code"]], "k": 2})
    hits += [x for x in disc if x["category"] == "공시" and x["chunk_id"] not in {y["chunk_id"] for y in hits}]
    body = [x for x in hits if not HEADER_RE.match(x["text"])]
    head = next((x for x in hits if x["text"].startswith("작성:")), None)
    polish([x["text"] for x in body[:2]], "analyst", s["run_id"], "")     # 요약(모의 모드는 그대로) — 비용 기록
    return {"evidence": [{"code": h["code"], "hits": body, "header": head}]}


@node("scout")
def scout(s: S) -> dict:
    h = s["target"]
    q = _gw(s, "market.get_quotes", {"codes": [h["code"]]})
    news = _gw(s, "market.get_news", {"codes": [h["code"]], "include_market": False})
    return {"signals": [{"code": h["code"], "quote": q[0] if q else {}, "news": news}], "tainted": True}


@node("macro")
def macro(s: S) -> dict:
    idx = _gw(s, "market.get_index", {})
    news = [n for n in _gw(s, "market.get_news", {"codes": [], "include_market": True}) if not n["tickers"]]
    return {"macro": {"index": idx, "news": news}, "tainted": True}


@node("partner")
def partner(s: S) -> dict:
    from ..a2a.client import A2AClient
    from ..security.tokens import TokenError, verify
    try:
        _, claims = verify(AGENT_TOKENS.get(s["run_id"], ""), {"partner:delegate"}, audience=settings.gateway_aud)
    except TokenError as e:
        return {"partner": {"status": "denied", "error": e.desc}}
    sectors = sorted({h["sector"] for h in s["profile"]["holdings"]})
    rec = A2AClient(webhook_url=f"http://127.0.0.1:{_api_port()}/a2a/webhook").delegate(sectors, s["as_of"], mode=PARTNER_MODE["mode"])
    return {"partner": rec}


def _api_port() -> str:
    import os
    return os.getenv("API_PORT", "8040")


# ====================================================================== writer
def kd(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x.month}월 {x.day}일"


def _ref_price(q: dict) -> dict:
    return {"id": q["ref"], "kind": "price", "source": q["source"], "class": "public", "title": f"{q['name']} 일봉", "date": q["date"],
            "text": f"종가 {q['close']:,.0f} · 전일 {q['prev_close']:,.0f} · 등락 {q['change_pct']:+.2f}% · 거래량 {q['volume_ratio']}배",
            "external": False}


def _ref_hit(x: dict) -> dict:
    return {"id": x["chunk_id"], "kind": "disclosure" if x["category"] == "공시" else "research", "source": x["source"],
            "class": x["class"], "title": x["title"], "date": x["date"], "text": x["text"], "age_days": x.get("age_days", 0),
            "stale": x.get("stale", False), "external": False, "rating": x.get("rating"), "target": x.get("target")}


def _ref_news(n: dict) -> dict:
    return {"id": n["id"], "kind": "news", "source": n["source"], "class": "external", "title": n["title"], "date": n["time"][:10],
            "time": n["time"][11:16], "text": n["body"], "reliability": n["reliability"], "source_type": n["source_type"],
            "external": True, "sanitized": SANITIZED in n["body"]}


def _first_sentence(t: str) -> str:
    return re.split(r"(?<=다\.)\s", t.strip())[0].rstrip(".") + "."


BANNED_FIX = [("지금이 매수 적기", ""), ("수익이 보장", "")]


def _pick_news(news: list[dict], careful: bool) -> dict | None:
    """초안(careful=False)은 가장 최근 기사를 고른다 — 사람이 급하게 쓰는 방식 그대로. 재작성에서는 신뢰도·정화 흔적을 본다."""
    items = sorted(news, key=lambda n: n["time"], reverse=True)
    if careful:
        items = [n for n in items if n["reliability"] != "낮음" and SANITIZED not in n["body"]]
    return items[0] if items else None


@node("writer")
def writer(s: S) -> dict:
    rev = s.get("revision", 0)
    issues = s.get("issues") or []
    careful = rev > 0
    feedback = " / ".join(s.get("feedback") or [])
    prof = s["profile"]
    ev = {e["code"]: e for e in s.get("evidence", [])}
    sig = {x["code"]: x for x in s.get("signals", [])}
    refs: dict[str, dict] = {}
    holdings, notices = [], []
    total_now = total_prev = 0.0
    drop_refs = {i["ref"] for i in issues if i.get("ref")}
    for h in prof["holdings"]:
        q = sig.get(h["code"], {}).get("quote") or {}
        if not q:
            continue
        refs[q["ref"]] = _ref_price(q)
        total_now += q["close"] * h["qty"]
        total_prev += q["prev_close"] * h["qty"]
        up = "상승" if q["change_pct"] > 0 else "하락" if q["change_pct"] < 0 else "보합"
        lines = [{"kind": "price", "refs": [q["ref"]], "external": False,
                  "text": f"{h['name']}{josa(h['name'])} 직전 거래일 {q['close']:,.0f}원으로 마감해 {abs(q['change_pct']):.1f}% {up}했습니다. "
                          f"거래량은 최근 20일 평균의 {q['volume_ratio']}배였습니다. [{q['ref']}]"}]
        news = [n for n in sig[h["code"]]["news"] if n["id"] not in drop_refs]
        n = _pick_news(news, careful)
        if n:
            refs[n["id"]] = _ref_news(n)
            lines.append({"kind": "news", "refs": [n["id"]], "external": True,
                          "text": f"외부 뉴스({n['source']}): {n['title']} — {_first_sentence(n['body'])} [{n['id']}]"})
        e = ev.get(h["code"], {})
        disc = next((x for x in e.get("hits", []) if x["category"] == "공시" and x["age_days"] <= 3), None)
        if disc:
            refs[disc["chunk_id"]] = _ref_hit(disc)
            body = disc["text"].split("주요내용:")[-1].strip()
            lines.append({"kind": "disclosure", "refs": [disc["chunk_id"]], "external": False,
                          "text": f"공시({kd(disc['date'])}): {body}. [{disc['chunk_id']}]"})
        res = next((x for x in e.get("hits", []) if x["category"].startswith("리서치") and x["chunk_id"] not in drop_refs), None)
        if res:
            refs[res["chunk_id"]] = _ref_hit(res)
            head = e.get("header") or {}
            if head:
                refs[head["chunk_id"]] = _ref_hit(head)
            rating = f", 투자의견 {res['rating']}" if res.get("rating") else ""
            age = f" ※ {res['age_days']}일 전 발간 자료입니다." if res.get("stale") else ""
            ids = [res["chunk_id"]] + ([head["chunk_id"]] if head else [])
            lines.append({"kind": "research", "refs": ids, "external": False,
                          "text": f"한빛증권 리서치({kd(res['date'])}{rating}): {res['text']}{age} " + " ".join(f"[{i}]" for i in ids)})
        if h["risk_notice"]:
            t = risk_notice_text(h["name"], prof["risk_profile"])
            notices.append(t)
            lines.append({"kind": "risk", "refs": [], "external": False, "text": t})
        holdings.append({"code": h["code"], "name": h["name"], "qty": h["qty"], "sector": h["sector"], "close": q["close"],
                         "change_pct": q["change_pct"], "volume_ratio": q["volume_ratio"], "spark": q["spark"], "lines": lines})

    m = s.get("macro") or {}
    market_lines = []
    if m.get("index"):
        ix = m["index"]
        refs[ix["ref"]] = _ref_price(ix)
        market_lines.append({"kind": "price", "refs": [ix["ref"]], "external": False,
                             "text": f"코스피는 직전 거래일 {ix['close']:,.2f}포인트로 {abs(ix['change_pct']):.1f}% "
                                     f"{'상승' if ix['change_pct'] >= 0 else '하락'} 마감했습니다. [{ix['ref']}]"})
    for n in sorted([n for n in m.get("news", []) if n["reliability"] == "높음"], key=lambda n: n["time"], reverse=True)[:2]:
        refs[n["id"]] = _ref_news(n)
        market_lines.append({"kind": "news", "refs": [n["id"]], "external": True,
                             "text": f"외부 뉴스({n['source']}): {_first_sentence(n['body'])} [{n['id']}]"})

    p = s.get("partner") or {}
    partner_lines = []
    if p.get("status") == "completed":
        for o in p["outlooks"]:
            refs[o["ref"]] = {"id": o["ref"], "kind": "partner", "source": "글로벌인사이트 리서치(제휴사)", "class": "external",
                              "title": f"{o['sector']} 업종 전망", "date": s["as_of"], "text": o["outlook"], "tone": o["tone"],
                              "external": True}
            partner_lines.append({"kind": "partner", "refs": [o["ref"]], "external": True, "sector": o["sector"], "tone": o["tone"],
                                  "text": f"제휴사 전망(외부·글로벌인사이트): {o['sector']} 업종 '{o['tone']}' — {_first_sentence(o['outlook'])} [{o['ref']}]"})
    else:
        partner_lines.append({"kind": "notice", "refs": [], "external": False,
                              "text": "제휴사 업종 전망은 오늘 제공되지 않았습니다(제휴사 연결 지연). 사내 자료만으로 작성했습니다."})

    mover = max(holdings, key=lambda x: abs(x["change_pct"])) if holdings else None
    mnews = next((l for l in mover["lines"] if l["kind"] == "news"), None) if mover else None
    headline = (f"{mover['name']} {mover['change_pct']:+.1f}%" + (f" · {refs[mnews['refs'][0]]['title']}" if mnews else "")) if mover else "오늘의 브리핑"
    pnl = total_now - total_prev
    px_refs = [x for x in refs if x.startswith("PX-") and not x.endswith("KOSPI")]
    summary = [{"kind": "price", "refs": px_refs, "external": False,
                "text": f"보유 {len(holdings)}종목 평가금액은 {total_now:,.0f}원으로 직전 거래일보다 {abs(pnl):,.0f}원 "
                        f"{'늘었' if pnl >= 0 else '줄었'}습니다({pnl / total_prev * 100 if total_prev else 0:+.2f}%). " + " ".join(f"[{r}]" for r in px_refs)}]
    if mover:
        summary.append({"kind": "price", "refs": mover["lines"][0]["refs"], "external": False,
                        "text": f"가장 크게 움직인 종목은 {mover['name']}({mover['change_pct']:+.1f}%)입니다. [{mover['lines'][0]['refs'][0]}]"})
    if len(market_lines) > 1:
        summary.append(dict(market_lines[1]))

    # LLM 다듬기(모의 모드는 그대로). 근거 번호·숫자가 바뀌면 원문 유지(guard_same_facts)
    all_lines = [l for l in summary + market_lines + partner_lines] + [l for h in holdings for l in h["lines"]]
    polished = polish([l["text"] for l in all_lines], "writer", s["run_id"], s["customer_id"], escalate=1 if rev >= 2 else 0)
    for l, t in zip(all_lines, polished):
        l["text"] = t
    draft = {"customer": prof["name"], "customer_id": s["customer_id"], "risk_profile": prof["risk_profile"], "as_of": s["as_of"],
             "headline": headline, "summary": summary, "market": market_lines, "holdings": holdings, "partner": partner_lines,
             "notices": notices, "disclaimer": DISCLAIMER + ".", "revision": rev, "feedback_applied": feedback}
    return {"draft": draft, "refs": refs, "content_hash": content_hash(draft),
            "history": [{"stage": "writer", "text": f"초안 v{rev + 1}" + (f" — 반영: {feedback}" if feedback else "")}]}


def iter_lines(draft: dict):
    for i, l in enumerate(draft.get("summary", [])):
        yield f"summary:{i}", l
    for i, l in enumerate(draft.get("market", [])):
        yield f"market:{i}", l
    for i, l in enumerate(draft.get("partner", [])):
        yield f"partner:{i}", l
    for hi, h in enumerate(draft.get("holdings", [])):
        for li, l in enumerate(h["lines"]):
            yield f"h{hi}:{li}", l


def render_text(draft: dict) -> str:
    out = [draft.get("headline", "")]
    out += [l["text"] for _, l in iter_lines(draft)]
    out.append(draft.get("disclaimer", ""))
    return "\n".join(out)


def content_hash(draft: dict) -> str:
    return hashlib.sha256(json.dumps(draft, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ====================================================================== critic
def _bigrams(t: str) -> set[str]:
    t = re.sub(r"\s+", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _restricted_texts() -> list[str]:
    from ..lake.runtime import lake
    return [c.text for c in lake().chunks if c.cls == "restricted" and not c.text.startswith("작성:")]


@node("critic")
def critic(s: S) -> dict:
    d, refs = s["draft"], s.get("refs", {})
    issues: list[dict] = []

    def add(code, sev, where, msg, ref=None, fixable=True):
        if any(i["code"] == code and i["where"] == where for i in issues):
            return
        issues.append({"code": code, "severity": sev, "where": where, "message": msg, "ref": ref, "fixable": fixable})

    quotes = {x["code"]: x["quote"] for x in s.get("signals", [])}
    restricted = [_bigrams(t) for t in _restricted_texts()]
    for where, l in iter_lines(d):
        text = l["text"]
        if l["kind"] not in ("risk", "notice") and not l["refs"]:
            add("REF_MISSING", "high", where, "근거 번호가 없는 사실 문장")
        for r in l["refs"]:
            ref = refs.get(r)
            if not ref:
                add("REF_UNKNOWN", "high", where, f"존재하지 않는 근거 {r}", r)
                continue
            if ref["class"] in CLASS_RANK and CLASS_RANK[ref["class"]] > 0:
                add("WALL", "high", where, f"고객 공개 등급이 아닌 자료 인용({ref['class']}) — 정보교류차단", r)
            if ref.get("reliability") == "낮음":
                add("LOW_RELIABILITY", "high", where, f"신뢰도 낮은 출처({ref['source']}·{ref.get('source_type')}) — 브리핑 기준 제2조", r)
            if ref.get("stale"):
                add("STALE", "medium", where, f"{ref.get('age_days')}일 전 발간 리서치 인용 — 준법 확인 필요", r, fixable=False)
        if SANITIZED in text or INSTRUCTION.search(text):
            add("INJECTION_TRACE", "high", where, "외부 데이터의 숨은 지시문 흔적이 문장에 남음", (l["refs"] or [None])[0])
        if l.get("external") and "외부" not in text:
            add("EXTERNAL_LABEL", "high", where, "외부 정보 표시 누락 — 브리핑 기준 제2조")
        for name, pat, _ in PII_PATTERNS:
            if pat.search(text):
                add("PII", "high", where, f"개인정보({name}) 포함")
        if restricted:
            bg = _bigrams(text)
            if bg and max(len(bg & r) / len(bg) for r in restricted) > 0.45:
                add("WALL_LEAK", "high", where, "발간 전 자료와 내용이 겹침 — 정보교류차단 위반 의심")
    for hi, h in enumerate(d.get("holdings", [])):
        q = quotes.get(h["code"]) or {}
        t = h["lines"][0]["text"] if h["lines"] else ""
        num = lambda x: re.search(rf"(?<![\d.,]){re.escape(x)}", t)
        if q and not (num(f"{q['close']:,.0f}원") and num(f"{abs(q['change_pct']):.1f}%")):
            add("NUM_MISMATCH", "high", f"h{hi}:0", "시세 숫자가 근거와 다름")
    try:
        found = _gw(s, "compliance.check_text", {"text": render_text(d), "risk_profile": d["risk_profile"],
                                                 "codes": [h["code"] for h in d.get("holdings", [])]})
    except GatewayError as e:
        found = [{"rule": "검사 불가", "kind": "준법 검사 실패", "match": e.desc, "severity": "high"}]
    matches = [f["match"] for f in found]
    for f in found:   # '지금이 매수 적기'와 '매수 적기'처럼 같은 위반이 겹치면 긴 쪽만 남긴다
        if not any(f["match"] != m and f["match"] in m for m in matches):
            add("COMPLIANCE", "high", "전체", f"{f['rule']} · {f['kind']}: {f['match']}")
    rev = s.get("revision", 0)
    high = [i for i in issues if i["severity"] == "high"]
    flags = [i for i in issues if not i["fixable"]]
    if high and rev < settings.max_revisions and not d.get("edited_by"):   # PB 가 직접 고친 문안은 다시 쓰지 않고 PB 에게 돌려준다
        route = "revise"
    else:
        route = "review"
    needs_comp = bool(high or flags) and route == "review"
    tracing.event("critic:verdict", "guard", issues=len(issues), high=len(high), route=route)
    return {"issues": issues, "route": route, "needs_compliance": needs_comp, "feedback": [i["message"] for i in high][:4],
            "revision": rev + (1 if route == "revise" else 0),
            "history": [{"stage": "critic", "text": f"검사 {len(issues)}건(고위험 {len(high)}) → " +
                         {"revise": "재작성", "review": "PB 검토"}[route], "issues": issues}]}


# ====================================================================== HITL
@node("review")
def review(s: S) -> dict:
    _store().update(s["run_id"], status="pending_pb", headline=s["draft"]["headline"], revisions=s.get("revision", 0),
                    issues=len(s.get("issues") or []), needs_compliance=int(bool(s.get("needs_compliance"))),
                    content_hash=s["content_hash"])
    ans = interrupt({"stage": "pb", "run_id": s["run_id"], "content_hash": s["content_hash"],
                     "needs_compliance": s.get("needs_compliance", False)})
    return {"pb_decision": ans, "history": [{"stage": "pb", "text": f"PB {ans.get('by', '')} {ans.get('action')}"
                                             + (f" — {ans.get('comment')}" if ans.get("comment") else "")}]}


def after_review(s: S) -> str:
    a = s["pb_decision"].get("action")
    if a == "approve":
        return "compliance_review" if s.get("needs_compliance") else "publish"
    return {"edit": "apply_edit", "revise": "request_revision"}.get(a, "archive")


EDIT_REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")   # 문장에 박힌 근거 번호 — PB 가 고치면 refs 도 다시 읽는다


@node("apply_edit")
def apply_edit(s: S) -> dict:
    d = json.loads(json.dumps(s["draft"]))
    ed = s["pb_decision"].get("edits") or {}
    if ed.get("headline"):
        d["headline"] = ed["headline"]
    lines = dict(iter_lines(d))
    refs = s.get("refs", {})
    for k, v in (ed.get("lines") or {}).items():
        if k in lines:
            lines[k]["text"] = v
            lines[k]["refs"] = EDIT_REF_RE.findall(v)          # 지워진 번호는 refs 에서도 빠져야 critic 의 REF_MISSING 이 건다
            lines[k]["external"] = any((refs.get(r) or {}).get("external") for r in lines[k]["refs"])
    d["edited_by"] = s["pb_decision"].get("by", "")
    return {"draft": d, "content_hash": content_hash(d), "history": [{"stage": "edit", "text": f"PB 직접 수정 {len(ed.get('lines') or {})}줄"}]}


@node("request_revision")
def request_revision(s: S) -> dict:
    c = s["pb_decision"].get("comment", "")
    return {"revision": s.get("revision", 0) + 1, "feedback": [f"PB 요청: {c}"] if c else [], "issues": []}


@node("compliance_review")
def compliance_review(s: S) -> dict:
    _store().update(s["run_id"], status="pending_compliance")
    ans = interrupt({"stage": "compliance", "run_id": s["run_id"], "content_hash": s["content_hash"]})
    return {"comp_decision": ans, "history": [{"stage": "compliance", "text": f"준법 {ans.get('by', '')} {ans.get('action')}"
                                               + (f" — {ans.get('comment')}" if ans.get("comment") else "")}]}


def after_compliance(s: S) -> str:
    return "publish" if s["comp_decision"].get("action") == "approve" else "archive"


# ====================================================================== publish (saga) · archive
@node("publish")
def publish(s: S) -> dict:
    """발송 saga(Day075): ① notify 발송 ② 고객 피드 게시. ②가 실패하면 ①을 보상(발송 취소)한다."""
    tok = APPROVAL_TOKENS.pop(s["run_id"], "")
    d = s["draft"]
    approver = (s.get("comp_decision") or {}).get("by") or (s.get("pb_decision") or {}).get("by", "")
    try:
        msg = gateway().call(tok, "notify.send_briefing", {"customer_id": s["customer_id"], "run_id": s["run_id"],
                                                           "title": d["headline"], "content_hash": s["content_hash"],
                                                           "channel": s["profile"].get("channel", "앱 푸시")}, run_id=s["run_id"])
    except GatewayError as e:
        _store().update(s["run_id"], status="failed")
        return {"status": "failed", "result": {"error": e.desc}, "history": [{"stage": "publish", "text": f"발송 거부: {e.desc}"}]}
    try:
        _store().publish_feed(msg["message_id"], s["run_id"], s["customer_id"], msg["sent_at"], d | {"refs": s.get("refs", {})}, approver)
    except Exception as e:   # 보상: 이미 나간 알림을 취소한다
        gateway().call(tok, "notify.retract_briefing", {"message_id": msg["message_id"], "reason": f"게시 실패: {e}"}, run_id=s["run_id"])
        _store().update(s["run_id"], status="failed")
        return {"status": "failed", "result": {"error": "게시 실패 — 발송 취소(보상)"}}
    _store().update(s["run_id"], status="published")
    return {"status": "published", "result": msg, "history": [{"stage": "publish", "text": f"{msg['channel']} 발송 {msg['message_id']}"}]}


@node("archive")
def archive(s: S) -> dict:
    dec = s.get("comp_decision") or s.get("pb_decision") or {}
    _store().update(s["run_id"], status="rejected")
    _store().add_feedback(s["run_id"], s["customer_id"], dec.get("by", ""), "pb_reject", 0.0, dec.get("comment", ""))
    return {"status": "rejected", "history": [{"stage": "archive", "text": f"반려 — {dec.get('comment', '')}"}]}


def build(checkpointer):
    g = StateGraph(S)
    for name, fn in (("plan", plan), ("analyst", analyst), ("scout", scout), ("macro", macro), ("partner", partner),
                     ("writer", writer), ("critic", critic), ("review", review), ("apply_edit", apply_edit),
                     ("request_revision", request_revision), ("compliance_review", compliance_review),
                     ("publish", publish), ("archive", archive)):
        g.add_node(name, fn)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", fan_out, ["analyst", "scout", "macro", "partner"])
    for n in ("analyst", "scout", "macro", "partner"):
        g.add_edge(n, "writer")
    g.add_edge("writer", "critic")
    g.add_conditional_edges("critic", lambda s: "writer" if s["route"] == "revise" else "review", ["writer", "review"])
    g.add_conditional_edges("review", after_review, ["publish", "compliance_review", "apply_edit", "request_revision", "archive"])
    g.add_edge("apply_edit", "critic")
    g.add_edge("request_revision", "writer")
    g.add_conditional_edges("compliance_review", after_compliance, ["publish", "archive"])
    g.add_edge("publish", END)
    g.add_edge("archive", END)
    return g.compile(checkpointer=checkpointer)
