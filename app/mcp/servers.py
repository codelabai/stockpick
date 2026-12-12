"""MCP 서버 5종. (Day064 MCP 서버, Day065 Primitive·어노테이션·Resource·Prompt, Day067 사내 지식 MCP, Day099~100)

| 서버       | 도구                                  | 신뢰 경계                  | 위험 |
|------------|---------------------------------------|----------------------------|------|
| knowledge  | search_research · get_chunk           | 사내(Knowledge Lake)       | 낮음 |
| market     | get_quotes · get_news · get_index     | 외부(시세·뉴스) — 신뢰 불가 | 낮음 |
| portfolio  | get_portfolio                         | 개인 금융정보              | 중간 |
| compliance | check_text · get_rules                | 사내(준법)                 | 낮음 |
| notify     | send_briefing                         | 고객에게 나감(되돌릴 수 없음) | 높음 |

서버는 '무엇을 할 수 있나'만 안다. '누가 할 수 있나'는 Gateway 가 토큰으로 판단해 인자를 채운다.
예: knowledge 의 max_class 는 모델이 정하지 않는다 — Gateway 가 토큰 scope(kb:public)에서 넣는다.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import csv
import datetime as dt
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import mcp.types as types
from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from ..config import settings
from ..domain import CLASS_LABEL, customers, data, josa, needs_risk_notice, stock_name, stocks

knowledge = MCPServer("knowledge")
market = MCPServer("market")
portfolio = MCPServer("portfolio")
compliance = MCPServer("compliance")
notify = MCPServer("notify")
SERVERS = {"knowledge": knowledge, "market": market, "portfolio": portfolio, "compliance": compliance, "notify": notify}
RO = types.ToolAnnotations(readOnlyHint=True, openWorldHint=False)


def _lake():
    from ..lake.runtime import lake
    return lake()


# ---------------------------------------------------------------- knowledge (사내 지식 — Knowledge Lake)
@knowledge.tool(annotations=types.ToolAnnotations(title="리서치 검색", readOnlyHint=True))
def search_research(query: str, tickers: list[str] | None = None, max_class: str = "public", k: int = 4) -> list[dict]:
    """한빛증권 Knowledge Lake 에서 리서치·공시·주간 전략을 검색한다. 분류 필터를 먼저 적용한다."""
    return _lake().search(query, max_class, tickers or None, k, categories=("리서치", "공시"))


@knowledge.tool(annotations=types.ToolAnnotations(title="청크 원문", readOnlyHint=True))
def get_chunk(chunk_id: str, max_class: str = "public") -> dict:
    """인용 번호(청크 ID)의 원문을 돌려준다. 분류 밖이면 없는 것과 같다."""
    c = _lake().get(chunk_id)
    from ..domain import CLASS_RANK
    if c is None or CLASS_RANK[c.cls] > CLASS_RANK[max_class]:
        return {"error": "not_found"}
    return c.to_dict(settings.today)


@knowledge.resource("lake://documents/{max_class}")
def documents(max_class: str) -> str:
    """Resource 템플릿: 분류 등급별 문서 목록."""
    return json.dumps(_lake().documents(max_class), ensure_ascii=False)


@knowledge.prompt()
def briefing_style(customer_name: str) -> str:
    """고객 브리핑 문체 프롬프트(사내 표준)."""
    return (f"{customer_name} 고객에게 보내는 아침 브리핑입니다. 정보 제공 문체로 쓰고 매수·매도를 권하지 마세요. "
            "모든 사실 문장 끝에 [근거ID]를 붙이고, 외부 뉴스는 '외부 정보'로 구분하세요.")


# ---------------------------------------------------------------- market (외부 시장 데이터)
@lru_cache(maxsize=4)
def _prices(data_dir: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    with (Path(data_dir) / "raw" / "market" / "prices.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["code"], []).append({k: (r[k] if k in ("date", "code", "name") else float(r[k])) for k in r})
    return out


@lru_cache(maxsize=4)
def _news(data_dir: str) -> list[dict]:
    p = Path(data_dir) / "raw" / "market" / "news.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def quote(code: str) -> dict:
    rows = _prices(str(settings.data_dir))[code]
    last, prev = rows[-1], rows[-2]
    vol20 = sum(r["volume"] for r in rows[-21:-1]) / 20
    closes = [r["close"] for r in rows[-20:]]
    return {"code": code, "name": last["name"], "date": last["date"], "close": last["close"], "prev_close": prev["close"],
            "change_pct": round((last["close"] / prev["close"] - 1) * 100, 2), "volume_ratio": round(last["volume"] / vol20, 2),
            "high20": max(closes), "low20": min(closes), "spark": closes, "source": "한빛증권 시세(전일 종가)",
            "ref": f"PX-{last['date'].replace('-', '')}-{code}"}


@market.tool(annotations=types.ToolAnnotations(title="시세 조회", readOnlyHint=True, openWorldHint=True))
def get_quotes(codes: list[str]) -> list[dict]:
    """종목들의 직전 거래일 종가·등락률·거래량 배율·20일 고저·종가 흐름."""
    return [quote(c) for c in codes if c in _prices(str(settings.data_dir))]


@market.tool(annotations=types.ToolAnnotations(title="지수 조회", readOnlyHint=True, openWorldHint=True))
def get_index() -> dict:
    """코스피 직전 거래일 종가와 등락률."""
    return quote("KOSPI")


@market.tool(annotations=types.ToolAnnotations(title="뉴스 조회", readOnlyHint=True, openWorldHint=True))
def get_news(codes: list[str], include_market: bool = True) -> list[dict]:
    """종목 관련 외부 뉴스(직전 거래일 장 마감 뒤 ~ 오늘 아침). 외부 데이터이므로 그대로 믿지 않는다."""
    out = []
    for n in _news(str(settings.data_dir)):
        if set(n["tickers"]) & set(codes) or (include_market and not n["tickers"]):
            out.append(n)
    return out


# ---------------------------------------------------------------- portfolio (개인 금융정보 — 최소 수집)
@portfolio.tool(annotations=types.ToolAnnotations(title="포트폴리오 조회", readOnlyHint=True))
def get_portfolio(customer_id: str) -> dict:
    """고객 보유 종목과 투자성향. 연락처·이메일은 돌려주지 않는다(브리핑 작성에 필요 없는 정보는 넘기지 않는다)."""
    c = customers().get(customer_id)
    if not c:
        return {"error": "not_found"}
    rows = data()["holdings"].get(customer_id, [])
    return {"customer_id": customer_id, "name": c["name"], "risk_profile": c["risk"], "pb": c["pb"], "channel": c["channel"],
            "holdings": [{"code": h["code"], "name": stock_name(h["code"]), "qty": h["qty"], "avg_price": h["avg_price"],
                          "sector": stocks()[h["code"]]["sector"], "volatility": stocks()[h["code"]]["volatility"],
                          "risk_notice": needs_risk_notice(c["risk"], h["code"])} for h in rows]}


# ---------------------------------------------------------------- compliance (준법 검사)
FORBIDDEN = [("단정적 권유", ["지금이 매수 적기", "매수 적기", "꼭 사", "사세요", "파세요", "매수하세요", "매도하세요", "담으세요", "놓치지 마"]),
             ("수익 보장", ["수익 보장", "수익이 보장", "원금 보장", "반드시 오", "무조건 오", "확실한 수익", "손실 없"]),
             ("목표 수익률 약속", ["% 수익을 드", "수익률을 약속"])]
DISCLAIMER = "AI가 작성하고 담당 PB가 검토한 정보 제공 자료이며 투자 권유가 아닙니다"


def check(text: str, risk_profile: str = "", codes: list[str] | None = None) -> list[dict]:
    findings = []
    for kind, words in FORBIDDEN:
        for w in words:
            if w in text:
                findings.append({"rule": "투자권유 준칙 제5조", "kind": kind, "match": w, "severity": "high"})
    if DISCLAIMER not in text:
        findings.append({"rule": "브리핑 기준 제6조", "kind": "표시 의무", "match": "AI 작성·투자 권유 아님 표시 없음", "severity": "high"})
    for code in codes or []:
        name = stock_name(code)
        if risk_profile and needs_risk_notice(risk_profile, code) and f"{name}{josa(name)} 고객님의 투자성향" not in text:
            findings.append({"rule": "투자권유 준칙 제3조", "kind": "적합성", "match": f"{stock_name(code)} 위험 고지 없음", "severity": "high"})
    return findings


@compliance.tool(annotations=types.ToolAnnotations(title="준법 표현 검사", readOnlyHint=True))
def check_text(text: str, risk_profile: str = "", codes: list[str] | None = None) -> list[dict]:
    """브리핑 문안을 투자권유 준칙·브리핑 작성 기준으로 검사한다."""
    return check(text, risk_profile, codes)


@compliance.tool(annotations=types.ToolAnnotations(title="준법 규정 조회", readOnlyHint=True))
def get_rules(topic: str) -> list[dict]:
    """준법 규정(사내)에서 주제에 맞는 조항을 찾는다."""
    return [h for h in _lake().search(topic, "internal", None, 3, categories=("준법",))]


# ---------------------------------------------------------------- notify (고위험 — 고객 발송)
def outbox_path() -> Path:
    return settings.state_dir / "outbox.jsonl"


@notify.tool(annotations=types.ToolAnnotations(title="브리핑 발송", readOnlyHint=False, destructiveHint=True, idempotentHint=True,
                                               openWorldHint=True))
def send_briefing(customer_id: str, run_id: str, title: str, content_hash: str, channel: str = "앱 푸시") -> dict:
    """승인된 브리핑을 고객에게 발송한다(되돌릴 수 없음). 같은 run_id 는 한 번만 보낸다(멱등)."""
    p = outbox_path()
    sent = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    dup = next((s for s in sent if s["run_id"] == run_id), None)
    if dup:
        return dup | {"duplicate": True}
    rec = {"message_id": "MSG-" + hashlib.sha256(f"{run_id}{content_hash}".encode()).hexdigest()[:10], "customer_id": customer_id,
           "run_id": run_id, "title": title, "content_hash": content_hash, "channel": channel,
           "sent_at": dt.datetime.now().isoformat(timespec="seconds")}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


@notify.tool(annotations=types.ToolAnnotations(title="발송 취소", destructiveHint=True))
def retract_briefing(message_id: str, reason: str) -> dict:
    """발송 보상(saga): 고객 앱에서 브리핑을 내리고 정정 안내를 남긴다."""
    p = settings.state_dir / "retracted.jsonl"
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"message_id": message_id, "reason": reason}, ensure_ascii=False) + "\n")
    return {"message_id": message_id, "retracted": True}


# ---------------------------------------------------------------- 호출 도우미 (MCP 클라이언트)
def run_sync(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(1) as ex:   # 이벤트 루프 안에서 불리면 별도 스레드에서 돌린다
        return ex.submit(asyncio.run, coro).result()


def _unwrap(r) -> object:
    if r.is_error:
        raise RuntimeError(r.content[0].text if r.content else "tool error")
    sc = r.structured_content
    if sc is not None:
        return sc["result"] if set(sc) == {"result"} else sc
    txt = r.content[0].text if r.content else ""
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        return txt


def call(server: str, tool: str, args: dict) -> object:
    async def go():
        async with Client(SERVERS[server]) as c:
            return _unwrap(await c.call_tool(tool, args))
    return run_sync(go())


def list_tools(server: str) -> list[types.Tool]:
    async def go():
        async with Client(SERVERS[server]) as c:
            return (await c.list_tools()).tools
    return run_sync(go())


def describe() -> list[dict]:
    """MCP 디스커버리(Day065): 서버별 Tool·어노테이션. Gateway 등록·운영 콘솔이 쓴다."""
    out = []
    for s in SERVERS:
        for t in list_tools(s):
            a = t.annotations
            out.append({"server": s, "name": t.name, "description": t.description or "",
                        "read_only": bool(a and a.read_only_hint), "destructive": bool(a and a.destructive_hint),
                        "open_world": bool(a and a.open_world_hint), "params": sorted((t.input_schema or {}).get("properties", {}))})
    return out


CLASS_OF_SCOPE = {"kb:public": "public", "kb:internal": "internal"}
__all__ = ["call", "describe", "SERVERS", "check", "DISCLAIMER", "CLASS_LABEL", "quote"]
