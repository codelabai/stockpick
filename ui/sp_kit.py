"""STOCKPICK Morning 화면 부품 — 디자인 자산 · 시세 전광판 · 조간 지면 · 검증 체크리스트 · 실행 워터폴 · 워크플로우 도식. 동적 텍스트는 esc() 를 거친다(OWASP LLM05).

디자인 콘셉트 'AI 편집국 × 모닝 에디션' — stockpick-rag '리서치 데스크'(남색 터미널 · 금색 · 아이보리 지면 · 상승 빨강/하락 파랑)를 잇는다.
  - 매일 아침 브리핑은 고객 한 명만을 위한 '조간'이다: 취재(에이전트 병렬) → 작성(writer) → 교열(critic) → 데스크 승인(PB) → 법무 검토(준법) → 발행
  - 고객은 휴대폰 속 조간을, PB 는 교정쇄 3분할 데스크를, 운영은 남색 터미널 콘솔을 본다. 상단에는 늘 시세 전광판이 흐른다
- load_assets(): 웹폰트(눈누 Pretendard, 구글 Noto Serif KR·Playfair Display·JetBrains Mono)·Font Awesome → theme.css → tailwind.css
- show(): HTML 조각을 그린다(st.markdown). 인라인 SVG(스파크라인·도식)를 지우지 않도록 st.html 은 스타일 주입에만 쓴다.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import re
from pathlib import Path

import streamlit as st

UI = Path(__file__).resolve().parent
ASSETS = UI / "assets"
WEB_FONTS = ("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css",
             "https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700;900&family=Playfair+Display:ital,wght@0,800;1,800"
             "&family=JetBrains+Mono:wght@500;700&display=swap",
             "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.7.2/css/all.min.css")
WEEK = "월화수목금토일"
REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")
KIND = {"price": "시세", "news": "외부 뉴스", "research": "리서치", "disclosure": "공시", "risk": "위험 고지", "partner": "제휴사", "notice": "안내"}

# ---------------------------------------------------------------- 사진 (Unsplash 무료 라이선스 — 장면을 직접 보고 골랐다)
IMG = {"dawn": "1477959858617-67f85cf4f1df",      # 아침 햇살 받는 도심 빌딩 숲 — 랜딩 히어로
       "paper": "1444653614773-995cb1ef9efa",     # 'Business' 경제 신문을 펼쳐 든 손 — 고객 조간
       "stack": "1504711434969-e33886168f5c",     # 겹겹이 쌓인 신문 — 편집국
       "screen": "1590283603385-17ffb3a7f29f",    # 호가·캔들 트레이딩 화면 — 임직원 콘솔
       "candle": "1611974789855-9c2a0a7236a3"}    # 캔들·이동평균선 — 터미널 배경


def unsplash(key: str, w: int = 1600, h: int | None = None, q: int = 75) -> str:
    return f"https://images.unsplash.com/photo-{IMG[key]}?auto=format&fit=crop&w={w}{f'&h={h}' if h else ''}&q={q}"


# 맨 위로 버튼(푸터의 data-totop) — Streamlit 은 window 가 아니라 stMain 이 스크롤하므로 가장 가까운 스크롤 컨테이너를 올린다.
# DOMPurify 가 onclick 속성을 지우므로 문서에 위임 리스너를 한 번만 심는다(세션마다 window 플래그로 중복 방지). 담긴 요소는 theme.css 가 숨긴다.
TOTOP_JS = """<script id="totop-js">(() => {
  if (window.__totop) return; window.__totop = true;
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest && ev.target.closest("[data-totop]");
    if (!btn) return;
    ev.preventDefault();
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    for (let n = btn.parentElement; n && n !== document.documentElement; n = n.parentElement) {
      const oy = getComputedStyle(n).overflowY;
      if ((oy === "auto" || oy === "scroll" || oy === "overlay") && n.scrollHeight > n.clientHeight + 1) { n.scrollTo({top: 0, behavior}); return; }
    }
    window.scrollTo({top: 0, behavior});
  });
})();</script>"""


def load_assets() -> None:
    """웹폰트·아이콘(@import) → 디자인 시스템(theme.css) → Tailwind 유틸리티. 스타일만 있는 st.html 은 공간을 차지하지 않는다."""
    st.html("<style>" + "".join(f'@import url("{u}");' for u in WEB_FONTS) + "</style>")
    st.html(UI / "theme.css")
    st.html(UI / "tailwind.css")
    st.html(TOTOP_JS, unsafe_allow_javascript=True)


def totop() -> str:
    """푸터의 맨 위로 버튼 — 꾸밈은 theme.css 의 .sp-top, 동작은 TOTOP_JS."""
    return ('<button type="button" class="sp-top" data-totop aria-label="맨 위로 이동" title="맨 위로"><span class="sp-top-kick">Front Page</span><b>1면으로</b><span class="sp-top-ar" aria-hidden="true"><i class="fa-solid fa-arrow-up"></i></span></button>')


def show(markup: str, container=None) -> None:
    """HTML 조각을 그린다. 줄바꿈은 &#10; 로 바꿔 한 줄 HTML 블록으로 만든다(마크다운이 문단·코드 블록으로 해석하지 않게)."""
    (container or st).markdown("<div class='sp-html'>" + markup.replace("\n", "&#10;") + "</div>", unsafe_allow_html=True)


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def icon(name: str, cls: str = "") -> str:
    style = "fa-regular" if name.startswith("r:") else "fa-brands" if name.startswith("b:") else "fa-solid"
    return f"<i class='{style} {name.split(':')[-1]} {cls}' aria-hidden='true'></i>"


def mark_img(size: int = 34) -> str:
    b = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    return f"<img src='data:image/svg+xml;base64,{b}' width='{size}' height='{size}' alt='STOCKPICK' style='display:block;border-radius:{size // 3.4}px'/>"


def brand(size: int = 36, dark: bool = False, sub: str = "") -> str:
    tc = "text-white" if dark else "text-ink"
    return (f"<div class='flex items-center gap-2.5'>{mark_img(size)}<div class='leading-none'>"
            f"<div class='font-mast text-[1.3rem] font-extrabold italic {tc}'>STOCKPICK <span class='text-gold'>Morning</span></div>"
            + (f"<div class='mt-1 text-[.64rem] font-bold tracking-[.14em] {'text-white/55' if dark else 'text-sub'}'>{esc(sub)}</div>" if sub else "")
            + "</div></div>")


AV_TONES = ["bg-dawn-soft text-dawn-dark", "bg-violet-soft text-violet", "bg-down-soft text-down", "bg-ok-soft text-ok-dark",
            "bg-gold-soft text-gold-dark", "bg-up-soft text-up"]


def avatar(name: str, size: int = 34) -> str:
    tone = AV_TONES[sum(map(ord, name)) % len(AV_TONES)]
    return (f"<span class='inline-flex flex-none items-center justify-center rounded-full font-extrabold ring-2 ring-white {tone}' "
            f"style='width:{size}px;height:{size}px;font-size:{int(size * .38)}px'>{esc(name[-2:])}</span>")


TONE = {"gray": "bg-paper text-ink-2 ring-1 ring-inset ring-line", "navy": "bg-navy text-white", "gold": "bg-gold-soft text-gold-dark",
        "dawn": "bg-dawn-soft text-dawn-dark", "up": "bg-up-soft text-up", "down": "bg-down-soft text-down", "ok": "bg-ok-soft text-ok-dark",
        "violet": "bg-violet-soft text-violet", "warn": "bg-warn-soft text-warn", "outline": "bg-white text-sub ring-1 ring-inset ring-line",
        "glass": "bg-white/10 text-white ring-1 ring-inset ring-white/25"}
ICO_TONE = {"navy": "bg-navy text-gold", "gold": "bg-gold-soft text-gold-dark", "dawn": "bg-dawn-soft text-dawn-dark", "up": "bg-up-soft text-up",
            "down": "bg-down-soft text-down", "ok": "bg-ok-soft text-ok-dark", "violet": "bg-violet-soft text-violet", "warn": "bg-warn-soft text-warn",
            "gray": "bg-paper text-ink-2"}
# 실행 상태 → 배지 톤 (API 의 status 값)
STATUS_TONE = {"pending_pb": "warn", "pending_compliance": "violet", "published": "ok", "rejected": "up", "failed": "up", "running": "down"}


def pill(text: str, tone: str = "gray", ico: str = "", dot: bool = False) -> str:
    lead = "<i class='sp-dot'></i>" if dot else icon(ico, "text-[.7em]") if ico else ""
    return f"<span class='sp-pill {TONE.get(tone, TONE['gray'])}'>{lead}{esc(text)}</span>"


def kdate(d: str | dt.date, wd: bool = True) -> str:
    x = dt.date.fromisoformat(d[:10]) if isinstance(d, str) else d
    return f"{x.year}.{x.month:02d}.{x.day:02d}" + (f" ({WEEK[x.weekday()]})" if wd else "")


def won(v: float, sign: bool = False) -> str:
    s = f"{abs(v):,.0f}원"
    return (("+" if v > 0 else "-" if v < 0 else "") + s) if sign else s


def chg(p: float, digits: int = 1) -> str:
    """국내 시세 관례: 상승 빨강 ▲ · 하락 파랑 ▼."""
    cls = "text-up" if p > 0 else "text-down" if p < 0 else "text-muted"
    arrow = "▲" if p > 0 else "▼" if p < 0 else "-"
    return f"<span class='font-mono font-bold {cls}'>{arrow} {abs(p):.{digits}f}%</span>"


def spark(values: list[float], w: int = 92, h: int = 30) -> str:
    if not values or len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    rng = (hi - lo) or 1
    pts = [(i * (w - 2) / (len(values) - 1) + 1, h - 2 - (v - lo) / rng * (h - 6)) for i, v in enumerate(values)]
    color = "#e5384b" if values[-1] >= values[-2] else "#2f6fec"
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"1,{h} " + d + f" {w - 1},{h}"
    return (f"<svg width='{w}' height='{h}' viewBox='0 0 {w} {h}' class='flex-none'><polygon points='{area}' fill='{color}' opacity='.09'/>"
            f"<polyline points='{d}' fill='none' stroke='{color}' stroke-width='1.6' stroke-linejoin='round'/>"
            f"<circle cx='{pts[-1][0]:.1f}' cy='{pts[-1][1]:.1f}' r='2.4' fill='{color}'/></svg>")


# ---------------------------------------------------------------- 시세 전광판 (API /public/overview 의 tape — 지수·종목 전일 종가)
def ticker_html(tape: list[dict], label: str = "MARKET · 전일 종가") -> str:
    if not tape:
        return ""
    def price(v: float) -> str:
        return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"
    items = "".join(f"<span class='tk'><b>{esc(t['name'])}</b>{price(t['close'])}"
                    f"<em class='{'up' if t['change_pct'] > 0 else 'dn' if t['change_pct'] < 0 else ''}'>"
                    f"{'▲' if t['change_pct'] > 0 else '▼' if t['change_pct'] < 0 else '-'} {abs(t['change_pct']):.2f}%</em></span>" for t in tape)
    return (f"<div class='sp-ticker'><span class='lbl'>{icon('tower-broadcast')} {esc(label)}</span>"
            f"<div class='vp'><div class='track'>{items}{items}</div></div></div>")


# ---------------------------------------------------------------- 조간 제작 라인 (브리핑 1건의 여정)
PRESS = [("fa-clock", "07:00 배치", "스케줄러 · 서비스 토큰 → 에이전트 위임(OBO)"),
         ("fa-magnifying-glass-chart", "취재", "analyst · scout · macro · partner(A2A) 병렬"),
         ("fa-pen-nib", "작성", "writer — 문장마다 근거 번호"),
         ("fa-spell-check", "교열", "critic 8종 검사 · 최대 2회 재작성"),
         ("fa-user-check", "데스크 승인", "담당 PB · 60초 발송 토큰"),
         ("fa-scale-balanced", "법무 검토", "필요할 때 준법감시인 2차"),
         ("fa-paper-plane", "발행", "고객 앱 · 알림톡")]


def press_line(dark: bool = True, active: int | None = None) -> str:
    cells = []
    for i, (ico, t, d) in enumerate(PRESS):
        state = "" if active is None else "done" if i < active else "now" if i == active else ""
        cells.append(f"<div class='pl-st {state}'><span class='pl-no'>{i + 1:02d}</span><span class='pl-ic'>{icon(ico)}</span>"
                     f"<b>{esc(t)}</b><small>{esc(d)}</small></div>")
    return f"<div class='press {'dark' if dark else ''}'>{''.join(cells)}</div>"


# ---------------------------------------------------------------- 조간 지면 (고객 앱 · PB 미리보기 공용)
def ref_chip(rid: str, refs: dict, num: dict) -> str:
    r = refs.get(rid, {})
    n = num.setdefault(rid, len(num) + 1)
    cls = "ext" if r.get("external") else "px" if r.get("kind") == "price" else ""
    tip = f"[{n}] {r.get('source', '')} · {r.get('title', '')} · {r.get('date', '')}\n{str(r.get('text', ''))[:220]}"
    return f"<span class='ref {cls}' title='{esc(tip)}'>{n}</span>"


def line_text(text: str, refs: dict, num: dict) -> str:
    ids = REF_RE.findall(text)
    return esc(REF_RE.sub("", text).strip()) + "".join(ref_chip(i, refs, num) for i in ids)


def edition(d: dict, refs: dict, meta: dict | None = None, compact: bool = False) -> str:
    """조간 지면. meta: {"sent_at", "approved_by", "channel", "status"}"""
    if not d:
        return "<div class='edition'><div class='text-center text-sub'>초안이 없습니다</div></div>"
    meta = meta or {}
    num: dict = {}
    by = [pill("AI 작성", "violet", "fa-robot")]
    if meta.get("approved_by"):
        by.append(pill(f"{meta['approved_by']} 확인", "ok", "fa-user-check"))
    elif meta.get("status"):
        by.append(pill(meta["status"], "warn", dot=True))
    if meta.get("sent_at"):
        by.append(f"<span class='text-[.72rem] text-sub'>{esc(meta['sent_at'][11:16])} 발행{' · ' + esc(meta['channel']) if meta.get('channel') else ''}</span>")
    out = [f"<div class='edition'><div class='mast'><span class='nm'>STOCKPICK <i>Morning</i></span>"
           f"<span class='dt'>{kdate(d['as_of'])} · {esc(d['customer'])}님 전용판</span></div>",
           f"<h2>{esc(d['headline'])}</h2><div class='byline'>{''.join(by)}</div>",
           "<div class='summary'><span class='lb'>오늘의 요약</span><ul>" + "".join(f"<li>{line_text(x['text'], refs, num)}</li>" for x in d.get("summary", []))
           + "</ul></div>", "<div class='sec'>내 종목</div>"]
    for h in d.get("holdings", []):
        risky = any(x["kind"] == "risk" for x in h["lines"])
        lines = h["lines"][1:] if compact else h["lines"]
        lns = "".join(f"<div class='ln'><span class='k {x['kind']}'>{KIND.get(x['kind'], x['kind'])}</span><div>{line_text(x['text'], refs, num)}</div></div>"
                      for x in lines)
        out.append(f"<div class='hold{' risky' if risky else ''}'><div class='top'><div><span class='nm'>{esc(h['name'])}</span>"
                   f"<span class='cd'>{esc(h['code'])} · {h['qty']}주</span></div>{spark(h.get('spark', []))}"
                   f"<div class='px'>{h['close']:,.0f}<small>{chg(h['change_pct'])}</small></div></div>{lns}</div>")
    if d.get("market"):
        out.append("<div class='sec'>시장</div><div class='hold'>" + "".join(
            f"<div class='ln'><span class='k {x['kind']}'>{KIND.get(x['kind'], x['kind'])}</span><div>{line_text(x['text'], refs, num)}</div></div>"
            for x in d["market"]) + "</div>")
    if d.get("partner"):
        out.append("<div class='sec'>제휴사 업종 전망 · 외부 의견</div><div class='partner'>"
                   + "".join(f"<div class='ln'>{line_text(x['text'], refs, num)}</div>" for x in d["partner"]) + "</div>")
    out.append(f"<div class='disclaimer'>{esc(d.get('disclaimer', ''))} 근거 번호에 마우스를 올리면 출처와 원문을 볼 수 있습니다.</div></div>")
    return "".join(out)


def ref_table(refs: dict) -> str:
    rows = []
    for rid, r in refs.items():
        cls = {"public": pill("고객 공개", "ok"), "external": pill("외부", "violet")}.get(r.get("class"), pill(r.get("class", ""), "up"))
        extra = ""
        if r.get("reliability"):
            extra = pill(f"신뢰도 {r['reliability']}", "up" if r["reliability"] == "낮음" else "gray")
        if r.get("stale"):
            extra += pill(f"{r.get('age_days')}일 전", "warn")
        rows.append([f"<code>{esc(rid)}</code>", f"<div class='flex flex-wrap gap-1'>{cls}{extra}</div>",
                     f"{esc(r.get('source', ''))}<div class='text-[.72rem] text-muted'>{esc(r.get('title', ''))} · {esc(r.get('date', ''))}</div>"])
    return tbl(["근거", "등급", "출처"], rows)


# ---------------------------------------------------------------- critic 체크리스트 · 진행 기록 · 단계 막대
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
            out.append(f"<div class='check ok'><span class='i'>{icon('fa-check')}</span><div><b>{name}</b><div>{desc}</div></div></div>")
            continue
        cls = "warn" if all(i["severity"] != "high" for i in hit) else "bad"
        msg = esc(hit[0]["message"]) + (f" 외 {len(hit) - 1}건" if len(hit) > 1 else "")
        out.append(f"<div class='check {cls}'><span class='i'>{icon('fa-exclamation' if cls == 'warn' else 'fa-xmark')}</span><div><b>{name}</b><div>{msg}</div></div></div>")
    return "".join(out)


STAGE_KO = {"plan": "계획", "writer": "작성", "critic": "교열", "pb": "PB", "compliance": "준법", "edit": "PB 수정", "publish": "발행", "archive": "반려"}


def timeline(history: list[dict]) -> str:
    return "<div class='tl'>" + "".join(f"<div class='e {esc(h['stage'])}'><b>{STAGE_KO.get(h['stage'], h['stage'])}</b> · {esc(h['text'])}</div>"
                                        for h in history) + "</div>"


def stagebar(status: str, needs_comp: bool) -> str:
    stages = ["작성·교열", "PB 승인"] + (["준법 승인"] if needs_comp else []) + ["발행"]
    idx = {"running": 0, "pending_pb": 1, "pending_compliance": 2, "published": len(stages), "rejected": -1, "failed": -1}.get(status, 0)
    bars = "".join(f"<div class='{'ok' if i < idx else 'on' if i == idx else ''}'></div>" for i in range(len(stages)))
    return f"<div class='stagebar'>{bars}</div><div class='stagelbl'>{''.join(f'<span>{s}</span>' for s in stages)}</div>"


# ---------------------------------------------------------------- 실행 트리 워터폴
KIND_COLOR = {"chain": "#0b1730", "node": "#7c4dcc", "tool": "#2f6fec", "llm": "#ff7a45", "a2a": "#12a67a", "guard": "#e08a00", "human": "#e5384b"}


def waterfall(tree: list[dict], limit: int = 70) -> str:
    if not tree:
        return "<div class='text-sub'>추적 기록 없음</div>"
    rows = [r for r in tree if r["kind"] != "human"][:limit]
    # 루트(브리핑 전체)는 사람 승인 대기 시간을 포함하므로 축척은 자동 처리 구간(자식들)으로 잡는다
    total = max([(r["offset_ms"] + r["ms"]) for r in rows if r["depth"] > 0] or [1]) or 1
    out = ["<div class='wf'>"]
    for r in rows:
        left = r["offset_ms"] / total * 100
        width = min(max(r["ms"] / total * 100, .4), max(100 - left, .4))
        a = r["attrs"]
        tag = ""
        if r["kind"] == "llm":
            tag = f" · {a.get('model', '')} {a.get('tokens_in', '')}→{a.get('tokens_out', '')}tok"
        if a.get("denied"):
            tag = " · 거부"
        if r["kind"] == "a2a":
            tag = f" · {a.get('status', '')} · 시도 {a.get('attempts', '')}"
        if r["depth"] == 0:
            tag = " · 사람 승인 대기 포함"
        nm = f"{'&nbsp;' * 3 * r['depth']}{esc(r['name'])}<span class='text-muted'>{esc(tag)}</span>"
        color = "#e5384b" if r["status"] == "error" or a.get("denied") else KIND_COLOR.get(r["kind"], "#98a2b3")
        out.append(f"<div class='row'><div class='nm' title='{esc(r['name'])}'>{nm}</div><div class='bar'><i style='left:{left:.2f}%;width:{width:.2f}%;"
                   f"background:{color}'></i></div><div class='ms'>{r['ms']:.0f}ms</div></div>")
    legend = "".join(f"<span class='sp-pill bg-white text-sub ring-1 ring-inset ring-line'><i class='sp-dot' style='color:{c}'></i>{k}</span>"
                     for k, c in KIND_COLOR.items() if k != "human")
    return "".join(out) + f"</div><div class='mt-2 flex flex-wrap gap-1.5'>{legend}</div>"


# ---------------------------------------------------------------- LangGraph 워크플로우 도식
POS = {"plan": (70, 120), "analyst": (230, 40), "scout": (230, 95), "macro": (230, 150), "partner": (230, 205), "writer": (390, 120),
       "critic": (530, 120), "review": (670, 120), "apply_edit": (600, 220), "request_revision": (460, 220), "compliance_review": (810, 60),
       "publish": (950, 120), "archive": (810, 210)}
LABEL = {"plan": "plan", "analyst": "analyst ×N", "scout": "scout ×N", "macro": "macro", "partner": "partner (A2A)", "writer": "writer",
         "critic": "critic", "review": "PB 승인", "apply_edit": "PB 수정", "request_revision": "재작성 요청", "compliance_review": "준법 승인",
         "publish": "publish", "archive": "archive"}


def graph_svg(edges: list[dict], active: set[str] | None = None) -> str:
    active = active or set()
    parts = ["<svg viewBox='0 0 1020 250' width='100%' style='background:#fbf9f4;border:1px solid #e3e7ef;border-radius:16px'>",
             "<defs><marker id='ar' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='6' markerHeight='6' orient='auto'>"
             "<path d='M0 0L10 5L0 10z' fill='#8d97ad'/></marker></defs>"]
    for e in edges:
        a, b = e["from"], e["to"]
        if a not in POS or b not in POS:
            continue
        (x1, y1), (x2, y2) = POS[a], POS[b]
        dash = "stroke-dasharray='4 3'" if e.get("conditional") else ""
        parts.append(f"<line x1='{x1 + 52}' y1='{y1}' x2='{x2 - 54}' y2='{y2}' stroke='#c3cad8' stroke-width='1.4' {dash} marker-end='url(#ar)'/>")
    for n, (x, y) in POS.items():
        hitl = n in ("review", "compliance_review")
        fill = "#0b1730" if n in active else ("#fdf3dc" if hitl else "#e2f6ef" if n == "partner" else "#ffffff")
        txt = "#f2b33d" if n in active else "#121a2b"
        parts.append(f"<rect x='{x - 52}' y='{y - 16}' width='104' height='32' rx='10' fill='{fill}' stroke='{'#e8a317' if hitl else '#d3d9e4'}' stroke-width='1.4'/>"
                     f"<text x='{x}' y='{y + 4}' text-anchor='middle' font-family='Pretendard Variable,sans-serif' font-size='12' font-weight='700' fill='{txt}'>"
                     f"{esc(LABEL[n])}</text>")
    parts.append("</svg>")
    # 범례는 SVG 밖 HTML 로 — 안에 두면 아래 줄 노드(재작성 요청·PB 수정)와 겹치고, 좁은 화면에서 그래프와 함께 줄어 읽을 수 없다
    box = "display:inline-block;width:16px;height:10px;border-radius:3px;margin-right:2px;vertical-align:-1px;"
    legend = (("<i style='display:inline-block;width:18px;border-top:1.6px dashed #8d97ad;margin-right:2px;vertical-align:3px'></i>", "점선 = 조건 분기"),
              (f"<i style='{box}background:#fdf3dc;border:1.4px solid #e8a317'></i>", "금색 테두리 = 사람 승인(interrupt)"),
              (f"<i style='{box}background:#e2f6ef;border:1.4px solid #d3d9e4'></i>", "초록 = 다른 회사 에이전트(A2A)"),
              (f"<i style='{box}background:#0b1730'></i>", "남색 = 이 실행에서 지나간 노드"))
    chips = "".join(f"<span class='sp-pill bg-white text-sub ring-1 ring-inset ring-line'>{sw}{t}</span>" for sw, t in legend)
    return "".join(parts) + f"<div class='mt-2 flex flex-wrap gap-1.5'>{chips}</div>"


# ---------------------------------------------------------------- 공통 레이아웃 조각
def gate_value(name: str, v) -> str:
    """Release Gate 값 표기 — 비용은 달러, 지연은 초."""
    if name == "Cost" and isinstance(v, (int, float)):
        return f"${v:.4f}"
    if name == "Latency" and isinstance(v, (int, float)):
        return f"{v:.2f}초"
    return str(v)


def kpi(label: str, value: str, sub: str = "", ico: str = "", tone: str = "navy", hl: bool = False) -> str:
    lead = f"<span class='sp-ico h-11 w-11 {ICO_TONE.get(tone, ICO_TONE['navy'])}'>{icon(ico)}</span>" if ico else ""
    box = "bg-navy text-white border-navy" if hl else "bg-white border-line"
    return (f"<div class='flex items-center gap-3.5 rounded-2xl border border-solid p-4 shadow-soft {box}'>{lead}<div class='min-w-0'>"
            f"<div class='text-[.72rem] font-bold {'text-white/60' if hl else 'text-muted'}'>{esc(label)}</div>"
            f"<div class='font-mono text-[1.35rem] font-bold leading-tight {'text-gold-light' if hl else 'text-ink'}'>{value}</div>"
            + (f"<div class='truncate text-[.72rem] {'text-white/60' if hl else 'text-sub'}'>{esc(sub)}</div>" if sub else "") + "</div></div>")


def kpis(cards: list[str], cols: str = "grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6") -> str:
    return f"<div class='mb-4 grid gap-3 {cols}'>{''.join(cards)}</div>"


def hbars(data: dict, fmt=lambda v: f"${v:.4f}") -> str:
    if not data:
        return "<div class='text-sub'>기록 없음</div>"
    mx = max(data.values()) or 1
    return "".join(f"<div class='hbar'><span class='l'>{esc(k)}</span><span class='b'><i style='width:{v / mx * 100:.1f}%'></i></span>"
                   f"<span class='v'>{fmt(v)}</span></div>" for k, v in data.items())


def page_head(title: str, sub: str = "", eyebrow: str = "", ico: str = "", right: str = "") -> str:
    eb = f"<div class='sp-eyebrow mb-2'>{icon(ico) if ico else ''}{esc(eyebrow)}</div>" if eyebrow else ""
    return (f"<div class='mb-5 flex flex-wrap items-end justify-between gap-4'><div class='min-w-0'>{eb}"
            f"<div class='sp-title text-[1.6rem] leading-tight md:text-[1.9rem]'>{esc(title)}</div>"
            + (f"<p class='mb-0 mt-2 max-w-3xl text-[.88rem] leading-relaxed text-sub'>{sub}</p>" if sub else "")
            + f"</div><div class='flex flex-wrap items-center gap-2'>{right}</div></div>")


def card_head(title: str, ico: str = "", right: str = "", tone: str = "navy") -> str:
    lead = f"<span class='sp-ico h-8 w-8 text-[.85rem] {ICO_TONE.get(tone, ICO_TONE['navy'])}'>{icon(ico)}</span>" if ico else ""
    return (f"<div class='mb-3 flex flex-wrap items-center justify-between gap-2'><div class='flex items-center gap-2.5'>{lead}"
            f"<div class='text-[.98rem] font-extrabold text-ink'>{esc(title)}</div></div><div class='flex flex-wrap items-center gap-2'>{right}</div></div>")


def empty_state(ico: str, title: str, body: str = "") -> str:
    return (f"<div class='flex flex-col items-center justify-center rounded-3xl border border-dashed border-line bg-white px-6 py-12 text-center'>"
            f"<span class='sp-ico mb-4 h-14 w-14 bg-gold-soft text-xl text-gold-dark'>{icon(ico)}</span>"
            f"<div class='text-base font-extrabold text-ink'>{esc(title)}</div><p class='mb-0 mt-1 max-w-md text-sm text-sub'>{body}</p></div>")


def callout(kind: str, title: str, body: str = "") -> str:
    tone, ico = {"ok": ("bg-ok-soft ring-ok/30", "fa-circle-check text-ok"), "stop": ("bg-up-soft ring-up/30", "fa-lock text-up"),
                 "warn": ("bg-warn-soft ring-warn/30", "fa-triangle-exclamation text-warn"),
                 "info": ("bg-down-soft ring-down/30", "fa-circle-info text-down")}[kind]
    return (f"<div class='my-2 flex items-start gap-3 rounded-2xl p-4 ring-1 ring-inset {tone}'>{icon(ico, 'mt-0.5 text-lg')}"
            f"<div class='min-w-0 text-ink-2'><div class='mb-0.5 font-extrabold text-ink'>{esc(title)}</div><div class='text-[.84rem] leading-relaxed'>{body}</div></div></div>")


def tbl(headers: list[str], rows: list[list[str]]) -> str:
    """HTML 표. 셀 값은 이미 이스케이프된 HTML 이어야 한다."""
    head = "".join(f"<th class='sp-th'>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td class='sp-td'>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (f"<div class='overflow-x-auto rounded-xl border border-solid border-line bg-white'>"
            f"<table class='w-full border-collapse'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")


# ---------------------------------------------------------------- 라디오 메뉴 아이콘
FA_CODE = {"fa-inbox": "f01c", "fa-users": "f0c0", "fa-route": "f4d7", "fa-scale-balanced": "f24e", "fa-list": "f03a", "fa-user-shield": "f505",
           "fa-gauge-high": "f625", "fa-shield-halved": "f3ed", "fa-handshake": "f2b5", "fa-coins": "f51e", "fa-flag-checkered": "f11e",
           "fa-database": "f1c0", "fa-newspaper": "f1ea", "fa-briefcase": "f0b1", "fa-comments": "f086", "fa-user": "f007"}


def nav_icons(key: str, icons: list[str]) -> None:
    """key 라디오의 n번째 항목 앞에 icons[n] 아이콘을 붙이는 CSS(라벨에는 HTML 을 넣을 수 없다)."""
    css = "".join(f".st-key-{key} [data-testid='stRadioOption']:has(input[value='{i}']) p::before{{content:'\\{FA_CODE[ic]}'}}"
                  for i, ic in enumerate(icons) if ic in FA_CODE)
    st.html(f"<style>{css}</style>")
