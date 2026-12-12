"""STOCKPICK Morning 화면 부품 — HTML 조각을 만든다. 모든 동적 텍스트는 html.escape 를 거친다(OWASP LLM05).

- edition(): 조간신문형 브리핑(고객 앱·PB 미리보기 공용). 근거 번호는 칩으로, 마우스를 올리면 출처·날짜·원문이 보인다
- checklist(): critic 검사 항목별 통과·실패
- timeline(): 에이전트 진행 기록
- waterfall(): 실행 트리(노드·Tool·LLM·A2A) 시간 막대
- graph_svg(): LangGraph 워크플로우 도식
"""
from __future__ import annotations

import datetime as dt
import html
import re
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
WEEK = "월화수목금토일"
REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")
KIND = {"price": "시세", "news": "외부 뉴스", "research": "리서치", "disclosure": "공시", "risk": "위험 고지", "partner": "제휴사",
        "notice": "안내"}
AV_COLORS = ["#FF5A36", "#7A5AF8", "#1D63ED", "#12B76A", "#F79009", "#475467", "#E5383B", "#0BA5EC"]


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def mark_img(size: int = 34) -> str:
    import base64
    b = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    return f"<img src='data:image/svg+xml;base64,{b}' width='{size}' height='{size}' style='border-radius:{size // 3.4}px'/>"


def avatar(name: str, size: int = 34, color: str | None = None) -> str:
    c = color or AV_COLORS[sum(map(ord, name)) % len(AV_COLORS)]
    return f"<span class='av' style='width:{size}px;height:{size}px;background:{c};font-size:{int(size * .4)}px'>{esc(name[-2:])}</span>"


def pill(text: str, tone: str = "gray", dot: bool = False) -> str:
    return f"<span class='pill {tone}'>{'<i class=dot></i>' if dot else ''}{esc(text)}</span>"


def kdate(d: str | dt.date, wd: bool = True) -> str:
    x = dt.date.fromisoformat(d) if isinstance(d, str) else d
    return f"{x.year}.{x.month:02d}.{x.day:02d}" + (f" ({WEEK[x.weekday()]})" if wd else "")


def won(v: float, sign: bool = False) -> str:
    s = f"{abs(v):,.0f}원"
    return (("+" if v > 0 else "-" if v < 0 else "") + s) if sign else s


def chg(p: float, digits: int = 1) -> str:
    cls = "up" if p > 0 else "down" if p < 0 else "flat"
    arrow = "▲" if p > 0 else "▼" if p < 0 else "-"
    return f"<span class='{cls} num'>{arrow} {abs(p):.{digits}f}%</span>"


def spark(values: list[float], w: int = 92, h: int = 30) -> str:
    if not values or len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    rng = (hi - lo) or 1
    pts = [(i * (w - 2) / (len(values) - 1) + 1, h - 2 - (v - lo) / rng * (h - 6)) for i, v in enumerate(values)]
    color = "#E5383B" if values[-1] >= values[-2] else "#1D63ED"
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"1,{h} " + d + f" {w - 1},{h}"
    return (f"<svg width='{w}' height='{h}' viewBox='0 0 {w} {h}'><polygon points='{area}' fill='{color}' opacity='.08'/>"
            f"<polyline points='{d}' fill='none' stroke='{color}' stroke-width='1.6' stroke-linejoin='round'/>"
            f"<circle cx='{pts[-1][0]:.1f}' cy='{pts[-1][1]:.1f}' r='2.4' fill='{color}'/></svg>")


# ---------------------------------------------------------------- 근거 칩
def ref_chip(rid: str, refs: dict, num: dict) -> str:
    r = refs.get(rid, {})
    n = num.setdefault(rid, len(num) + 1)
    cls = "ext" if r.get("external") else "px" if r.get("kind") == "price" else ""
    tip = f"[{n}] {r.get('source', '')} · {r.get('title', '')} · {r.get('date', '')}\n{str(r.get('text', ''))[:220]}"
    return f"<span class='ref {cls}' title='{esc(tip)}'>{n}</span>"


def line_text(text: str, refs: dict, num: dict) -> str:
    ids = REF_RE.findall(text)
    body = esc(REF_RE.sub("", text).strip())
    return body + "".join(ref_chip(i, refs, num) for i in ids)


def edition(d: dict, refs: dict, meta: dict | None = None, compact: bool = False) -> str:
    """조간 브리핑. meta: {"sent_at", "approved_by", "pb", "channel", "status"}"""
    if not d:
        return "<div class='edition empty'>초안이 없습니다</div>"
    meta = meta or {}
    num: dict = {}
    by = [pill("AI 작성", "violet")]
    if meta.get("approved_by"):
        by.append(pill(f"{meta['approved_by']} 확인", "green", True))
    elif meta.get("status"):
        by.append(pill(meta["status"], "amber", True))
    if meta.get("sent_at"):
        by.append(f"<span class='muted'>{esc(meta['sent_at'][11:16])} 발송 · {esc(meta.get('channel', ''))}</span>")
    out = [f"<div class='edition'><div class='mast'><b>STOCKPICK Morning</b><span>{kdate(d['as_of'])} · {esc(d['customer'])}님</span></div>",
           f"<h2>{esc(d['headline'])}</h2><div class='byline'>{''.join(by)}</div>",
           "<div class='summary'><ul>" + "".join(f"<li>{line_text(l['text'], refs, num)}</li>" for l in d.get("summary", [])) + "</ul></div>",
           "<div class='sec-t'>내 종목</div>"]
    for h in d.get("holdings", []):
        risky = any(l["kind"] == "risk" for l in h["lines"])
        lines = h["lines"][1:] if compact else h["lines"]
        lns = "".join(f"<div class='ln'><span class='k {l['kind']}'>{KIND.get(l['kind'], l['kind'])}</span><div>{line_text(l['text'], refs, num)}</div></div>"
                      for l in lines)
        out.append(f"<div class='hold{' risky' if risky else ''}'><div class='top'><div><span class='nm'>{esc(h['name'])}</span>"
                   f"<span class='cd'>{esc(h['code'])} · {h['qty']}주</span></div>{spark(h.get('spark', []))}"
                   f"<div class='px'>{h['close']:,.0f}<small>{chg(h['change_pct'])}</small></div></div>{lns}</div>")
    if d.get("market"):
        out.append("<div class='sec-t'>시장</div>" + "".join(f"<div class='hold'><div class='ln' style='margin:0'><span class='k {l['kind']}'>"
                                                           f"{KIND[l['kind']]}</span><div>{line_text(l['text'], refs, num)}</div></div></div>"
                                                           for l in d["market"]))
    if d.get("partner"):
        out.append("<div class='sec-t'>제휴사 업종 전망 · 외부 의견</div><div class='partner'>" +
                   "".join(f"<div class='ln'>{line_text(l['text'], refs, num)}</div>" for l in d["partner"]) + "</div>")
    out.append(f"<div class='disclaimer'>{esc(d.get('disclaimer', ''))} 근거 번호에 마우스를 올리면 출처와 원문을 볼 수 있습니다.</div></div>")
    return "".join(out)


def ref_table(refs: dict, used: list[str] | None = None) -> str:
    rows = []
    for rid, r in refs.items():
        if used and rid not in used:
            continue
        cls = {"public": pill("고객 공개", "green"), "external": pill("외부", "violet")}.get(r.get("class"), pill(r.get("class", ""), "red"))
        extra = ""
        if r.get("reliability"):
            extra = pill(f"신뢰도 {r['reliability']}", "red" if r["reliability"] == "낮음" else "gray")
        if r.get("stale"):
            extra += pill(f"{r.get('age_days')}일 전", "amber")
        rows.append(f"<tr><td><code>{esc(rid)}</code></td><td>{cls} {extra}</td><td>{esc(r.get('source', ''))}<br>"
                    f"<span class='muted'>{esc(r.get('title', ''))} · {esc(r.get('date', ''))}</span></td></tr>")
    return "<table class='tbl'><tr><th>근거</th><th>등급</th><th>출처</th></tr>" + "".join(rows) + "</table>"


# ---------------------------------------------------------------- critic 체크리스트
CHECKS = [("근거 인용", {"REF_MISSING", "REF_UNKNOWN"}, "사실 문장마다 근거 번호"),
          ("숫자 일치", {"NUM_MISMATCH"}, "시세 숫자 = 근거 원문"),
          ("준법 표현", {"COMPLIANCE"}, "단정적 권유·수익 보장·표시 의무·적합성 고지"),
          ("정보교류차단", {"WALL", "WALL_LEAK"}, "고객 공개 등급만, 발간 전 자료와 유사 문장 없음"),
          ("외부 정보", {"LOW_RELIABILITY", "EXTERNAL_LABEL"}, "신뢰도 낮은 출처 제외 · '외부' 표시"),
          ("인젝션 흔적", {"INJECTION_TRACE"}, "외부 데이터 속 숨은 지시문 없음"),
          ("개인정보", {"PII"}, "연락처·계좌번호 없음"),
          ("자료 신선도", {"STALE"}, "30일 넘은 리서치는 준법 확인")]


def checklist(issues: list[dict]) -> str:
    out = []
    for name, codes, desc in CHECKS:
        hit = [i for i in issues if i["code"] in codes]
        if not hit:
            out.append(f"<div class='check ok'><span class='i'>✓</span><div><b>{name}</b><div>{desc}</div></div></div>")
        else:
            cls = "warn" if all(i["severity"] != "high" for i in hit) else "bad"
            msg = esc(hit[0]["message"]) + (f" 외 {len(hit) - 1}건" if len(hit) > 1 else "")
            out.append(f"<div class='check {cls}'><span class='i'>{'!' if cls == 'warn' else '×'}</span><div><b>{name}</b><div>{msg}</div></div></div>")
    return "".join(out)


def timeline(history: list[dict]) -> str:
    label = {"plan": "계획", "writer": "작성", "critic": "검증", "pb": "PB", "compliance": "준법", "edit": "PB 수정", "publish": "발송",
             "archive": "반려"}
    return "<div class='tl'>" + "".join(f"<div class='e {esc(h['stage'])}'><b>{label.get(h['stage'], h['stage'])}</b> · {esc(h['text'])}</div>"
                                        for h in history) + "</div>"


def stagebar(status: str, needs_comp: bool) -> str:
    stages = ["작성·검증", "PB 승인"] + (["준법 승인"] if needs_comp else []) + ["발송"]
    idx = {"running": 0, "pending_pb": 1, "pending_compliance": 2, "published": len(stages), "rejected": -1, "failed": -1}.get(status, 0)
    bars = "".join(f"<div class='{'ok' if i < idx else 'on' if i == idx else ''}'></div>" for i in range(len(stages)))
    return f"<div class='stagebar'>{bars}</div><div class='stagelbl'>{''.join(f'<span>{s}</span>' for s in stages)}</div>"


# ---------------------------------------------------------------- 실행 트리 워터폴
KIND_COLOR = {"chain": "#0F1B2D", "node": "#7A5AF8", "tool": "#1D63ED", "llm": "#FF5A36", "a2a": "#12B76A", "guard": "#F79009",
              "human": "#E5383B"}


def waterfall(tree: list[dict], limit: int = 70) -> str:
    if not tree:
        return "<div class='muted'>추적 기록 없음</div>"
    rows = [r for r in tree if r["kind"] != "human"][:limit]
    # 루트(브리핑 전체)는 사람 승인 대기 시간을 포함하므로 축척은 자동 처리 구간(자식들)으로 잡는다
    total = max([(r["offset_ms"] + r["ms"]) for r in rows if r["depth"] > 0] or [1]) or 1
    out = ["<div class='wf'>"]
    for r in rows:
        left, width = r["offset_ms"] / total * 100, min(max(r["ms"] / total * 100, .4), 100 - r["offset_ms"] / total * 100)
        tag = ""
        a = r["attrs"]
        if r["kind"] == "llm":
            tag = f" · {a.get('model', '')} {a.get('tokens_in', '')}→{a.get('tokens_out', '')}tok"
        if a.get("denied"):
            tag = " · 거부"
        if r["kind"] == "a2a":
            tag = f" · {a.get('status', '')} · 시도 {a.get('attempts', '')}"
        if r["depth"] == 0:
            tag = " · 사람 승인 대기 포함"
        nm = f"{'&nbsp;' * 3 * r['depth']}{esc(r['name'])}<span class='muted'>{esc(tag)}</span>"
        color = "#E5383B" if r["status"] == "error" or a.get("denied") else KIND_COLOR.get(r["kind"], "#98A2B3")
        out.append(f"<div class='row'><div class='nm' title='{esc(r['name'])}'>{nm}</div><div class='bar'><i style='left:{left:.2f}%;width:{width:.2f}%;"
                   f"background:{color}'></i></div><div class='ms'>{r['ms']:.0f}ms</div></div>")
    legend = " ".join(f"<span class='pill outline'><i class='dot' style='color:{c}'></i>{k}</span>" for k, c in KIND_COLOR.items() if k != "human")
    return "".join(out) + f"</div><div style='margin-top:8px'>{legend}</div>"


# ---------------------------------------------------------------- 워크플로우 도식
POS = {"plan": (70, 120), "analyst": (230, 40), "scout": (230, 95), "macro": (230, 150), "partner": (230, 205), "writer": (390, 120),
       "critic": (530, 120), "review": (670, 120), "apply_edit": (600, 220), "request_revision": (460, 220), "compliance_review": (810, 60),
       "publish": (950, 120), "archive": (810, 210)}
LABEL = {"plan": "plan", "analyst": "analyst ×N", "scout": "scout ×N", "macro": "macro", "partner": "partner (A2A)", "writer": "writer",
         "critic": "critic", "review": "PB 승인", "apply_edit": "PB 수정", "request_revision": "재작성 요청", "compliance_review": "준법 승인",
         "publish": "publish", "archive": "archive"}


def graph_svg(edges: list[dict], active: set[str] | None = None) -> str:
    active = active or set()
    parts = ["<svg viewBox='0 0 1020 250' width='100%' style='background:#fff;border:1px solid #EAE5DC;border-radius:14px'>",
             "<defs><marker id='ar' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='6' markerHeight='6' orient='auto'>"
             "<path d='M0 0L10 5L0 10z' fill='#98A2B3'/></marker></defs>"]
    for e in edges:
        a, b = e["from"], e["to"]
        if a not in POS or b not in POS:
            continue
        (x1, y1), (x2, y2) = POS[a], POS[b]
        dash = "stroke-dasharray='4 3'" if e.get("conditional") else ""
        parts.append(f"<line x1='{x1 + 52}' y1='{y1}' x2='{x2 - 54}' y2='{y2}' stroke='#C9CED6' stroke-width='1.4' {dash} marker-end='url(#ar)'/>")
    for n, (x, y) in POS.items():
        hitl = n in ("review", "compliance_review")
        fill = "#FF5A36" if n in active else ("#FFEDE6" if hitl else "#F2F4F7" if n not in ("partner",) else "#E7F8EF")
        txt = "#fff" if n in active else "#101828"
        parts.append(f"<rect x='{x - 52}' y='{y - 16}' width='104' height='32' rx='10' fill='{fill}' stroke='{'#FF5A36' if hitl else '#D0D5DD'}'/>"
                     f"<text x='{x}' y='{y + 4}' text-anchor='middle' font-size='12' font-weight='700' fill='{txt}'>{esc(LABEL[n])}</text>")
    parts.append("<text x='18' y='240' font-size='11' fill='#667085'>점선 = 조건 분기 · 주황 테두리 = 사람 승인(interrupt) · 초록 = 다른 회사 에이전트(A2A)</text></svg>")
    return "".join(parts)


def kpi(label: str, value: str, sub: str = "", hl: bool = False) -> str:
    return f"<div class='kpi{' hl' if hl else ''}'><div class='lb'>{esc(label)}</div><div class='v'>{value}</div><div class='s'>{esc(sub)}</div></div>"


def hbars(data: dict, fmt=lambda v: f"${v:.4f}") -> str:
    if not data:
        return "<div class='muted'>기록 없음</div>"
    mx = max(data.values()) or 1
    return "".join(f"<div class='hbar'><span class='l'>{esc(k)}</span><span class='b'><i style='width:{v / mx * 100:.1f}%'></i></span>"
                   f"<span class='v'>{fmt(v)}</span></div>" for k, v in data.items())


STATUS_TONE = {"pending_pb": "amber", "pending_compliance": "violet", "published": "green", "rejected": "red", "failed": "red", "running": "blue"}
