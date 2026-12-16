"""임직원 편집국 콘솔 — PB 교정쇄 데스크 · 준법 2차 승인 · 운영 콘솔 · Knowledge Lake. (Day106 HITL 화면, Day107, Day111 관측)

틀: 상단 고정 바(시세 전광판 · 계정) + 왼쪽 남색 터미널 사이드바(역할별 메뉴) + 작업 화면.
"""
from __future__ import annotations

import json

import httpx
import streamlit as st

from sp_client import API, DEMO, DEMO_PASSWORD, api, detail_of, get, ss, step_up
from sp_frame import footer, topbar
from sp_kit import (REF_RE, STATUS_TONE, avatar, callout, card_head, checklist, chg, edition, empty_state, esc, gate_value, graph_svg, hbars, icon, kdate,
                    kpi, kpis, nav_icons, page_head, pill, press_line, ref_table, show, stagebar, tbl, timeline, waterfall, won)

NAV = {"pb": [("승인 큐", "fa-inbox"), ("내 고객", "fa-users"), ("실행 추적", "fa-route")],
       "compliance": [("준법 큐", "fa-scale-balanced"), ("전체 실행", "fa-list"), ("실행 추적", "fa-route"), ("감사 로그", "fa-user-shield")],
       "ops": [("대시보드", "fa-gauge-high"), ("실행 추적", "fa-route"), ("Gateway · 보안", "fa-shield-halved"), ("A2A 제휴사", "fa-handshake"),
               ("비용", "fa-coins"), ("품질 · Release Gate", "fa-flag-checkered"), ("Knowledge Lake", "fa-database")],
       "analyst": [("Knowledge Lake", "fa-database"), ("품질 · Release Gate", "fa-flag-checkered"), ("대시보드", "fa-gauge-high")]}
CONSOLE = {"pb": "PB 데스크 · 교정쇄 검토", "compliance": "준법 콘솔 · 법무 검토", "ops": "운영 콘솔 · 편집국 관제", "analyst": "Lake 콘솔 · 리서치센터"}
NODE_KO = {"plan": "계획 세우는 중", "analyst": "사내 리서치 검색", "scout": "시세·뉴스 수집", "macro": "시장 지표 확인", "partner": "제휴사 A2A 위임",
           "writer": "초안 작성", "critic": "근거·준법 교열", "review": "PB 승인 대기"}


def staff_view() -> None:
    u = ss.user
    me = get("/me", {}) or {}
    topbar(CONSOLE.get(u["role"], "CONSOLE"), me)
    with st.container(key="shell"):
        side, main = st.columns([0.2, 0.8], gap="medium")
        with side, st.container(key="side"):
            show(f"<div class='flex items-center gap-3 rounded-2xl bg-white/5 p-3 ring-1 ring-inset ring-white/10'>{avatar(u['name'], 40)}"
                 f"<div class='min-w-0 leading-tight'><div class='text-[.95rem] font-extrabold text-white'>{esc(u['name'])}</div>"
                 f"<div class='truncate text-[.72rem] text-white/55'>{esc(me.get('title', ''))}</div></div></div>"
                 "<div class='px-1 pt-3 text-[.64rem] font-bold uppercase tracking-[.2em] text-white/40'>Desk</div>")
            items = NAV[u["role"]]
            if ss.get("goto"):  # 위젯이 그려진 뒤에는 키 값을 바꿀 수 없으므로 다음 실행에서, 라디오를 만들기 전에 옮긴다
                ss[f"nav_{u['role']}"] = ss.pop("goto")
            with st.container(key="nav"):
                page = st.radio("메뉴", [n for n, _ in items], key=f"nav_{u['role']}", label_visibility="collapsed")
            nav_icons("nav", [i for _, i in items])
            show("<div class='mt-2 rounded-2xl bg-white/5 p-3 ring-1 ring-inset ring-white/10'><div class='text-[.64rem] font-bold uppercase tracking-[.2em] text-white/40'>scope</div>"
                 f"<div class='mt-1.5 flex flex-wrap gap-1'>{''.join(pill(s, 'glass') for s in me.get('scope', []) if s != 'openid')}</div></div>")
        if ss.get("_page") != page:  # 메뉴를 바꾸면 다음 실행에서 맨 위로
            ss._page, ss.scroll_top = page, True
            st.rerun()
        with main, st.container(key="main"):
            if ss.flash:
                show(callout("ok", ss.flash))
                ss.flash = None
            {"승인 큐": page_queue, "준법 큐": page_queue, "전체 실행": page_queue, "내 고객": page_customers, "실행 추적": page_trace,
             "감사 로그": page_audit, "대시보드": page_dashboard, "Gateway · 보안": page_gateway, "A2A 제휴사": page_a2a, "비용": page_costs,
             "품질 · Release Gate": page_quality, "Knowledge Lake": page_lake}[page](page)
    footer(me)


# ======================================================================= 승인 큐 (PB · 준법) — 교정쇄 데스크
FILTERS = {"승인 대기": "pending_pb", "준법 대기": "pending_compliance", "발송 완료": "published", "반려": "rejected", "전체": ""}


def page_queue(page: str) -> None:
    role = ss.user["role"]
    runs = (get("/runs", {}) or {}).get("runs", [])
    counts = {k: sum(1 for r in runs if not v or r["status"] == v) for k, v in FILTERS.items()}
    title = {"승인 큐": "교정쇄 데스크", "준법 큐": "준법 2차 승인", "전체 실행": "전체 실행"}[page]
    sub = ("AI가 쓴 담당 고객 조간의 교정쇄를 검토하고 승인하세요. 승인한 순간에만 발송 권한(60초 승인 토큰)이 생겨요." if role == "pb"
           else "교열에서 해소되지 않은 문제가 있는 지면은 준법감시인이 2차 승인해요. 승인 뒤 내용이 바뀌면 발송되지 않아요.")
    show(page_head(title, sub, "PROOF DESK" if role == "pb" else "COMPLIANCE", "fa-inbox" if role == "pb" else "fa-scale-balanced",
                   pill(f"승인 대기 {counts['승인 대기']}", "warn", dot=True) + pill(f"준법 대기 {counts['준법 대기']}", "violet", dot=True)))
    default = "준법 대기" if page == "준법 큐" else "승인 대기" if page == "승인 큐" else "전체"
    ql, qc, qr = st.columns([0.27, 0.43, 0.30], gap="small")
    with ql, st.container(key="qlist"):
        with st.container(key="qfilter"):
            f = st.radio("필터", list(FILTERS), index=list(FILTERS).index(default), key=f"qf_{page}", horizontal=True, label_visibility="collapsed",
                         format_func=lambda k: f"{k} {counts[k]}")
        rows = [r for r in runs if not FILTERS[f] or r["status"] == FILTERS[f]]
        if not rows:
            show(empty_state("fa-mug-hot", "비어 있어요", "지금 처리할 지면이 없어요."))
        if rows and (ss.sel not in {r["run_id"] for r in rows}):
            ss.sel = rows[0]["run_id"]
        for r in rows[:30]:
            sel = r["run_id"] == ss.sel
            with st.container(key=f"{'qsel' if sel else 'q'}_{r['run_id'].replace('-', '_')}"):
                badges = pill(r["status_label"], STATUS_TONE.get(r["status"], "gray"), dot=True)
                if r["revisions"]:
                    badges += pill(f"재작성 {r['revisions']}", "down", "fa-rotate")
                if r["needs_compliance"]:
                    badges += pill("준법 2차", "violet", "fa-scale-balanced")
                if r["issues"]:
                    badges += pill(f"검사 {r['issues']}건", "warn", "fa-triangle-exclamation")
                show(f"<div class='flex items-center justify-between gap-2'><div class='flex items-center gap-2'>{avatar(r['customer'], 28)}"
                     f"<b class='text-[.9rem] text-ink'>{esc(r['customer'])}</b></div><span class='font-mono text-[.7rem] text-muted'>{esc(r['run_id'][-4:])} · {esc(r['mode'])}</span></div>"
                     f"<div class='my-1.5 line-clamp-2 font-serif text-[.86rem] font-bold leading-snug text-ink-2'>{esc(r.get('headline') or '작성 중…')}</div>"
                     f"<div class='flex flex-wrap gap-1'>{badges}</div>")
                if not sel and st.button("열기", key=f"open_{r['run_id']}"):
                    ss.sel = r["run_id"]
                    st.rerun()
    if not ss.sel:
        return
    v = get(f"/runs/{ss.sel}")
    if not v:
        with qc:
            show(callout("stop", "교정쇄를 불러오지 못했어요", "잠시 뒤 다시 열어 보세요. 계속되면 운영 콘솔에서 API·DB 상태를 확인하세요."))
        return
    d, refs = v.get("draft"), v.get("refs", {})
    with qc, st.container(key="qpreview"):
        show(f"<div class='mb-2 flex flex-wrap items-center gap-1.5 text-[.76rem] text-sub'>{icon('fa-mobile-screen', 'text-gold-dark')}고객 화면 미리보기 · "
             f"<b class='text-ink'>{esc(v['customer'])}</b> · {esc(v['profile'].get('risk_profile', ''))} · {esc(v['profile'].get('channel', ''))}</div>")
        show(edition(d, refs, {"status": v["status_label"]}))
        with st.expander(f"근거 원장 {len(refs)}건 — 등급·신뢰도·자료 나이", icon=":material/fact_check:"):
            show(ref_table(refs))
    with qr, st.container(key="qreview"):
        with st.container(key="panel_review"):
            show(card_head("교열 패널", "fa-spell-check", pill(v["status_label"], STATUS_TONE.get(v["status"], "gray"), dot=True), "gold")
                 + stagebar(v["status"], bool(v["needs_compliance"])) + checklist(v.get("issues", [])))
            actions(v)
        with st.container(key="panel_agents"):
            p = v.get("partner") or {}
            ps = {"completed": pill("제휴사 응답", "ok", "fa-handshake"), "failed": pill("제휴사 장애 → 사내 자료만", "up", "fa-plug-circle-xmark"),
                  "rejected": pill("제휴사 카드 검증 실패", "up", "fa-ban"), "circuit_open": pill("서킷 열림", "warn", "fa-bolt")}.get(p.get("status"), pill("-", "gray"))
            cost, secs = v.get("cost_usd", 0), v.get("ms", 0) / 1000
            show(card_head("에이전트 기록", "fa-robot", tone="violet")
                 + f"<div class='flex flex-wrap gap-1'>{ps}{pill('외부 데이터 포함', 'violet') if v.get('tainted') else ''}{pill(f'비용 ${cost:.4f}', 'gray')}"
                 f"{pill(f'{secs:.1f}초', 'gray')}</div>"
                 "<div class='mt-3 text-[.7rem] font-bold uppercase tracking-widest text-muted'>계획</div>"
                 + "".join(f"<div class='text-[.78rem] text-ink-2'>· {esc(s)}</div>" for s in v.get("plan", []))
                 + "<div class='mt-3 text-[.7rem] font-bold uppercase tracking-widest text-muted'>진행</div>" + timeline(v.get("history", [])))


def actions(v: dict) -> None:
    role, p = ss.user["role"], v.get("pending")
    if not p:
        if v["status"] == "published":
            show(callout("ok", "발행 완료", esc((v.get("result") or {}).get("message_id", ""))))
        elif v["status"] == "rejected":
            show(callout("stop", "반려된 지면입니다"))
        return
    mine = (p["stage"] == "pb" and role == "pb") or (p["stage"] == "compliance" and role == "compliance")
    if not mine:
        show(callout("info", "PB 승인 대기 중이에요" if p["stage"] == "pb" else "준법감시인 2차 승인 대기 중이에요"))
        return
    if p["stage"] == "pb" and v["needs_compliance"]:
        show(callout("warn", "준법 2차가 필요해요", "승인하면 준법감시인 큐로 넘어가요."))
    comment = st.text_area("메모(고객에게 보이지 않음)", key=f"cm_{v['run_id']}", height=68, placeholder="승인·반려 사유를 남기면 감사 로그에 기록돼요")
    label = "승인하고 발행" if (p["stage"] == "compliance" or not v["needs_compliance"]) else "승인 → 준법 검토 요청"
    if st.button(label, key=f"ap_{v['run_id']}", type="primary", width="stretch", icon=":material/verified:"):
        decide(v["run_id"], {"action": "approve", "comment": comment})
    if p["stage"] == "pb":
        a, b = st.columns(2)
        if a.button("재작성 요청", key=f"rv_{v['run_id']}", width="stretch", icon=":material/refresh:"):
            decide(v["run_id"], {"action": "revise", "comment": comment})
        if b.button("반려", key=f"rj_{v['run_id']}", width="stretch", icon=":material/block:"):
            decide(v["run_id"], {"action": "reject", "comment": comment or "PB 반려"})
        with st.expander("직접 수정 — 수정 후 자동 재교열", icon=":material/edit:"):
            d = v["draft"]
            opts = {"headline": f"헤드라인 · {d['headline']}"}
            for k, ln in iter_lines(d):
                opts[k] = f"{k} · {REF_RE.sub('', ln['text'])[:40]}"
            key = st.selectbox("고칠 문장", list(opts), format_func=lambda k: opts[k], key=f"ek_{v['run_id']}")
            cur = d["headline"] if key == "headline" else dict(iter_lines(d))[key]["text"]
            new = st.text_area("새 문장(근거 번호 [ID] 를 지우면 교열에서 걸려요)", value=cur, key=f"ev_{v['run_id']}_{key}", height=90)
            if st.button("수정 반영", key=f"ed_{v['run_id']}"):
                edits = {"headline": new} if key == "headline" else {"lines": {key: new}}
                decide(v["run_id"], {"action": "edit", "edits": edits, "comment": comment})
    elif st.button("반려", key=f"crj_{v['run_id']}", width="stretch", icon=":material/block:"):
        decide(v["run_id"], {"action": "reject", "comment": comment or "준법 반려"})


def iter_lines(d: dict):
    for sec in ("summary", "market", "partner"):
        for i, ln in enumerate(d.get(sec, [])):
            yield f"{sec}:{i}", ln
    for hi, h in enumerate(d.get("holdings", [])):
        for li, ln in enumerate(h["lines"]):
            yield f"h{hi}:{li}", ln


def decide(run_id: str, body: dict) -> None:
    with st.spinner("처리 중…"):
        r = api("POST", f"/runs/{run_id}/decision", json=body)
    if r.status_code != 200:
        show(callout("stop", f"{r.status_code} · 처리하지 못했어요", esc(detail_of(r))))
        return
    v = r.json()
    ss.flash = {"published": f"발행했어요 — {(v.get('result') or {}).get('message_id', '')} (승인 토큰의 내용 해시가 일치)",
                "pending_compliance": "준법감시인 2차 승인 큐로 넘겼어요", "rejected": "반려했어요",
                "pending_pb": "다시 작성·교열했어요 — 교열 패널을 확인하세요"}.get(v["status"], v["status_label"])
    st.rerun()


# ======================================================================= 내 고객 (브리핑 생성 · SSE 진행)
def page_customers(page: str) -> None:
    custs = (get("/customers", {}) or {}).get("customers", [])
    show(page_head("내 고객", "담당 고객의 포트폴리오와 오늘 조간 상태. '지금 생성'은 아침 배치와 같은 에이전트 워크플로우를 바로 실행해요(SSE 로 진행 표시).",
                   "MY BOOK", "fa-users"))
    if st.button("담당 고객 전체 배치 실행", type="primary", icon=":material/play_arrow:"):
        with st.spinner("에이전트가 담당 고객 조간을 병렬로 작성하는 중…"):
            r = api("POST", "/batch", json={})
        ss.flash = f"배치 완료 — {len(r.json().get('results', []))}건 작성" if r.status_code == 200 else f"배치 실패 {r.status_code} · {detail_of(r)}"
        st.rerun()
    cols = st.columns(2)
    for i, c in enumerate(custs):
        with cols[i % 2], st.container(key=f"panel_c_{c['customer_id']}"):
            last = c.get("last_run") or {}
            show(f"<div class='flex items-start justify-between gap-3'><div class='flex items-center gap-3'>{avatar(c['name'], 42)}<div class='min-w-0'>"
                 f"<div class='flex flex-wrap items-center gap-1.5'><b class='text-[1rem] text-ink'>{esc(c['name'])}</b>{pill(c['risk_profile'], 'outline')}</div>"
                 f"<div class='truncate text-[.74rem] text-sub'>{esc(c['channel'])} · {esc(', '.join(c['holdings']))}</div></div></div>"
                 f"<div class='text-right'><b class='font-mono text-[1rem] text-ink'>{won(c['total'])}</b><div class='text-[.78rem]'>{chg(c['day_change_pct'], 2)}</div></div></div>"
                 f"<div class='mt-2 flex flex-wrap items-center gap-1.5'>{pill('오늘 조간 ' + last.get('status_label', '없음'), STATUS_TONE.get(last.get('status'), 'gray'), dot=True)}"
                 f"<span class='line-clamp-1 font-serif text-[.8rem] font-bold text-ink-2'>{esc(last.get('headline') or '')}</span></div>"
                 + "".join(f"<div class='mt-2 grid grid-cols-[1fr_auto_auto] items-center gap-3 text-[.78rem]'><div class='min-w-0'><b class='text-ink'>{esc(h['name'])}</b> "
                           f"<span class='text-muted'>변동성 {esc(h['volatility'])} · 손익 {h['pnl_pct']:+.1f}%</span>"
                           f"<div class='mt-1 h-1.5 overflow-hidden rounded-full bg-paper'><div class='h-full rounded-full bg-gold' style='width:{h['weight']}%'></div></div></div>"
                           f"<span class='text-muted'>비중 {h['weight']}%</span><span class='text-right'>{chg(h['change_pct'])}</span></div>" for h in c.get("detail", [])))
            if st.button("지금 조간 생성", key=f"gen_{c['customer_id']}", icon=":material/bolt:"):
                generate(c["customer_id"])


def generate(cid: str) -> None:
    status = st.status("에이전트 워크플로우 시작", expanded=True)
    done = None
    try:
        with httpx.stream("POST", f"{API}/runs/stream", json={"customer_id": cid}, headers={"Authorization": f"Bearer {ss.token}"}, timeout=120) as r:
            if r.status_code != 200:
                r.read()
                status.update(label=f"시작하지 못했어요 — {r.status_code} {detail_of(r)}", state="error")
                return
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                e = json.loads(line[6:])
                if e["event"] == "node":
                    status.write(f"✓ {NODE_KO.get(e['node'], e['node'])}")
                    status.update(label=NODE_KO.get(e["node"], e["node"]))
                elif e["event"] == "done":
                    done = e
                else:
                    status.update(label=f"실패: {e.get('error')}", state="error")
    except httpx.HTTPError as e:
        status.update(label=f"API 에 연결하지 못했어요 — {e}", state="error")
        return
    if done:
        status.update(label=f"완료 — {done['run_id']} · PB 승인 대기", state="complete")
        ss.sel = done["run_id"]
        ss.goto = "승인 큐"
        ss.flash = f"{done['run_id']} 교정쇄가 데스크에 올라왔어요"
        st.rerun()


# ======================================================================= 실행 추적
def page_trace(page: str) -> None:
    runs = (get("/runs", {}) or {}).get("runs", [])
    show(page_head("실행 추적", "조간 1부 = 트레이스 1개. 노드·Tool·LLM·A2A 호출의 순서와 시간을 워터폴로 봐요(LangSmith 스타일 · OTel 스팬으로도 내보냄).",
                   "TRACE", "fa-route"))
    g = get("/ops/graph", {}) or {}
    if not runs:
        show(empty_state("fa-route", "실행 기록이 없어요", "'내 고객'이나 대시보드에서 조간을 생성하면 여기에 쌓여요."))
        return
    ids = [r["run_id"] for r in runs]
    pick = st.selectbox("실행", ids, index=ids.index(ss.sel) if ss.sel in ids else 0, label_visibility="collapsed",
                        format_func=lambda i: next(f"{r['run_id']} · {r['customer']} · {r['status_label']}" for r in runs if r["run_id"] == i))
    t = (get(f"/runs/{pick}/trace", {}) or {}).get("tree", [])
    active = {r["name"].split(":", 1)[1] for r in t if r["kind"] == "node"}
    show(graph_svg(g.get("edges", []), active))
    tools = [r for r in t if r["kind"] == "tool"]
    llm = [r for r in t if r["kind"] == "llm"]
    show(kpis([kpi("스팬", str(len(t)), ico="fa-layer-group"), kpi("노드 실행", str(sum(r["kind"] == "node" for r in t)), ico="fa-diagram-project", tone="violet"),
               kpi("Tool 호출", str(len(tools)), f"거부 {sum(1 for r in tools if r['attrs'].get('denied'))}", "fa-wrench", "down"),
               kpi("LLM 호출", str(len(llm)), f"토큰 {sum(r['attrs'].get('tokens_in', 0) + r['attrs'].get('tokens_out', 0) for r in llm):,}", "fa-robot", "dawn"),
               kpi("A2A", str(sum(r["kind"] == "a2a" for r in t)), ico="fa-handshake", tone="ok"),
               kpi("보안 이벤트", str(sum(r["kind"] == "guard" and r["name"].startswith("security") for r in t)), ico="fa-shield-halved", tone="warn")]))
    with st.container(key="panel_wf"):
        show(card_head("워터폴", "fa-chart-gantt", pill("사람 승인 대기 시간은 루트에만", "outline")) + waterfall(t))


# ======================================================================= 감사 로그 (step-up)
def stepup_form(scope: str, key: str) -> None:
    """권한 상승은 비밀번호를 다시 입력받는다(Day016) — 로그인해 둔 화면을 다른 사람이 쓰더라도 민감 권한은 받지 못하게."""
    with st.form(f"stepup_{key}"):
        pw = st.text_input(f"비밀번호 다시 입력 — {scope} 권한 상승(10분 유효)", type="password",
                           placeholder=f"시연 모드 비밀번호 {DEMO_PASSWORD}" if DEMO else "")
        if st.form_submit_button(f"권한 상승 ({scope})", type="primary", icon=":material/verified_user:") and step_up(pw):
            ss.need_stepup = False
            st.rerun()


def page_audit(page: str) -> None:
    show(page_head("감사 로그", "승인·반려 기록과 Gateway Tool 호출 감사. 로그인 때는 받지 않는 audit:read 권한이 필요해요(step-up).", "AUDIT", "fa-user-shield"))
    r = api("GET", "/audit")
    if r.status_code == 403:
        show(callout("stop", "권한이 더 필요해요 · 403 insufficient_scope",
                     f"<div class='break-all font-mono text-[.7rem] text-sub'>WWW-Authenticate: {esc(r.headers.get('www-authenticate', ''))}</div>"))
        stepup_form("audit:read", "audit")
        return
    if r.status_code != 200:
        show(callout("stop", f"조회 실패 · {r.status_code}", esc(detail_of(r))))
        return
    a = r.json()
    with st.container(key="card_decisions"):
        show(card_head("승인·반려 기록", "fa-gavel", tone="gold") + tbl(["시각", "실행", "단계", "동작", "누가", "메모"], [
            [esc(x.get("ts", "")), f"<code>{esc(x['run_id'])}</code>", esc(x.get("stage", "")), esc(x.get("action", "")), esc(x.get("by", "")), esc(x.get("comment", ""))]
            for x in a["decisions"][:60]]))
    auth_table(a.get("auth", [])[:60])
    audit_table(a["gateway"][:60])


AUTH_EVENT = {"login": ("로그인", "ok"), "step_up": ("권한 상승", "violet"), "login_failed": ("실패", "warn"),
              "login_locked": ("잠금 중 시도", "up"), "login_wrong_entry": ("다른 입구", "up")}


def auth_table(rows: list[dict]) -> None:
    """인가 서버가 남긴 로그인·권한 상승 기록(비밀번호·토큰은 남기지 않는다)."""
    with st.container(key="card_authaudit"):
        show(card_head("로그인 · 권한 상승 기록", "fa-key", pill("인가 서버", "outline")) + tbl(["시각", "아이디", "이벤트", "로그인 창", "내용"], [
            [esc(x["ts"]), esc(x["user"]), pill(*AUTH_EVENT.get(x["event"], (x["event"], "gray"))), f"<code>{esc(x.get('client', ''))}</code>",
             esc(x.get("scope", "")) + (pill("이번 실패로 잠김", "up") if x.get("locked") else "")] for x in rows]))


def audit_table(rows: list[dict]) -> None:
    with st.container(key="card_gwaudit"):
        show(card_head("Gateway 감사 로그", "fa-tower-observation") + tbl(["시각", "주체", "대리", "Tool", "결정", "위험", "정화", "ms"], [
            [esc(x["ts"]), esc(x["user"]), esc(x.get("actor", "")), f"<code>{esc(x['tool'])}</code>",
             (pill("허용", "ok") if x["decision"] == "allow" else pill("거부", "up")) + f" <span class='text-muted'>{esc(x.get('reason', ''))}</span>",
             esc(x["risk"]), esc(",".join(x.get("sanitized", []))), f"<span class='font-mono'>{x['ms']}</span>"] for x in rows]))


# ======================================================================= 운영 콘솔
def page_dashboard(page: str) -> None:
    o = get("/ops/overview")
    if not o:
        show(callout("warn", "운영 지표를 볼 권한이 없어요"))
        return
    rep = (get("/ops/quality", {}) or {}).get("report", {})
    gate = rep.get("release", {})
    show(page_head("편집국 관제", f"{kdate(o['today'])} · 아침 배치 {esc(o['scheduler'])} · 마지막 배치 {esc(o['last_batch'] or '없음')}", "OPERATIONS", "fa-gauge-high",
                   pill(f"Release Gate {'통과' if gate.get('release') else '확인 필요'}", "ok" if gate.get("release") else "up", "fa-flag-checkered")))
    bs = o["by_status"]
    show(kpis([kpi("오늘 조간", str(o["runs"]), f"발행 {bs.get('발송 완료', 0)} · 반려 {bs.get('반려', 0)}", "fa-newspaper", hl=True),
               kpi("승인 대기", str(bs.get("PB 승인 대기", 0) + bs.get("준법 승인 대기", 0)), f"준법 {bs.get('준법 승인 대기', 0)}", "fa-inbox", "warn"),
               kpi("생성 p95", f"{o['p95_ms'] / 1000:.1f}초", f"p50 {o['p50_ms'] / 1000:.1f}초", "fa-stopwatch", "down"),
               kpi("건당 비용", f"${o['cost']['per_briefing_usd']:.4f}", f"예산 ${o['cost']['budget_per_briefing']}", "fa-coins", "gold"),
               kpi("Gateway 호출", f"{o['gateway']['calls']:,}", f"거부 {o['gateway']['denied']} · 보안 {o['gateway']['security_events']}", "fa-tower-observation", "violet"),
               kpi("A2A 서킷", {"closed": "정상", "open": "차단", "half_open": "시험"}[o["a2a"]["breaker"]], f"호출 {o['a2a']['calls']} · 실패 {o['a2a']['failures']}",
                   "fa-handshake", "ok")]))
    show(press_line(dark=False))
    if st.button("아침 배치 지금 실행 (전 고객)", type="primary", icon=":material/play_arrow:"):
        with st.spinner("전 고객 조간을 병렬로 작성하는 중…"):
            r = api("POST", "/batch", json={})
        n = len(r.json().get("results", [])) if r.status_code == 200 else -1
        ss.flash = (f"배치 완료 — 새로 작성 {n}건" if n > 0 else "오늘 조간이 이미 모두 작성되어 있어요(07:00 스케줄러 실행분)") if n >= 0 else f"배치 실패 {r.status_code}"
        st.rerun()
    with st.expander("데모 상태 초기화", icon=":material/delete_forever:"):
        show("<div class='text-muted text-[.8rem] mb-2'>시연용 초기화 — 오늘 작성된 조간을 <b>보관</b> 처리하고, 고객 앱에 나간 브리핑은 <b>발송 취소</b>로 내립니다. "
             "원장 기록은 지우지 않습니다. 주입된 장애를 해제한 뒤 아침 배치를 다시 돌려 시연을 처음 상태로 되돌립니다.</div>")
        ack = st.checkbox("작성된 조간을 보관하고 발송된 브리핑을 내리는 것을 확인했어요", key=f"reset_ack_{ss.get('reset_n', 0)}")
        if st.button("지금 초기화", key="demo_reset", icon=":material/delete_forever:", disabled=not ack):
            r = api("POST", "/ops/demo/reset")
            if r.status_code == 403:
                ss.need_stepup = True
                st.rerun()
            elif r.status_code == 200:
                a = r.json().get("archived", {})
                n = len(r.json().get("batch", []))
                ss.flash = (f"조간 {a.get('archived', 0)}건 보관 · 발송 취소 {a.get('retracted', 0)}건 — 아침 배치 {n}건을 다시 작성했어요")
                ss["reset_n"] = ss.get("reset_n", 0) + 1  # 새 키의 체크박스 — 확인 표시를 다시 요구
                st.rerun()
            else:
                ss.flash = f"초기화 실패 {r.status_code}"
                st.rerun()
        if ss.need_stepup:
            show(callout("stop", "403 insufficient_scope", "시연 초기화는 로그인 때 받지 않은 ops:admin 권한이 필요해요."))
            stepup_form("ops:admin", "demoreset")
    a, b = st.columns([0.6, 0.4], gap="medium")
    with a, st.container(key="panel_recent"):
        show(card_head("최근 실행", "fa-clock-rotate-left") + tbl(["실행", "고객", "상태", "재작성", "검사", "소요"], [
            [f"<code>{esc(r['run_id'])}</code>", esc(r["customer_id"]), pill(r["status_label"], STATUS_TONE.get(r["status"], "gray"), dot=True), str(r["revisions"]),
             str(r["issues"]), f"<span class='font-mono'>{r['ms'] / 1000:.1f}초</span>"] for r in o["recent"]]))
    with b, st.container(key="panel_side"):
        fb = o["feedback"]
        pos = "-" if fb["positive"] is None else f"{fb['positive'] * 100:.0f}%"
        rows = [("OTel 스팬", f"<b>{o['otel']['spans']}</b> (GenAI {o['otel']['genai_spans']})"),
                ("문의 챗 캐시 적중", f"<b>{o['cache']['hit_rate'] * 100:.0f}%</b> ({o['cache']['hits']}/{o['cache']['hits'] + o['cache']['misses']})"),
                ("고객 피드백", f"<b>{fb['count']}</b>건 · 긍정 {pos}"), ("PB 반려", f"<b>{fb['pb_rejects']}</b>건"),
                ("오늘 비용", f"<b>${o['cost']['total_usd']:.4f}</b> / 예산 ${o['cost']['budget_daily']}")]
        show(card_head("운영 신호", "fa-satellite-dish", tone="ok") + "".join(
            f"<div class='flex items-center justify-between gap-3 border-0 border-b border-solid border-paper py-2 text-[.82rem]'><span class='text-sub'>{k}</span>"
            f"<span class='text-ink'>{v}</span></div>" for k, v in rows))


def page_gateway(page: str) -> None:
    g = get("/ops/gateway")
    if not g:
        return
    show(page_head("Gateway · 보안", "모든 에이전트 Tool 호출의 단일 관문. 토큰·scope·고객 관계·위험도·한도·출력 정화·서버 지문(Attestation)을 한곳에서 검사해요.",
                   "MCP GATEWAY", "fa-shield-halved"))
    with st.container(key="card_registry"):
        show(card_head("Tool 레지스트리", "fa-toolbox") + tbl(["Tool", "scope", "위험", "승인 정책", "외부 데이터", "상태", "설명"], [
            [f"<code>{esc(t['tool'])}</code>", esc(t["scopes"]), pill(f"{t['risk']} {t['score']}", {"high": "up", "medium": "warn"}.get(t["risk"], "ok")),
             esc(t["approval"]), "정화" if t["open_world"] else "-", pill("활성", "ok") if t["enabled"] else pill("비활성", "up"),
             f"<span class='text-muted'>{esc(t['description'][:60])}</span>"] for t in g["registry"]]))
    a, b = st.columns(2, gap="medium")
    with a, st.container(key="card_attest"):
        show(card_head("서버 지문 (Attestation)", "fa-fingerprint", tone="ok") + tbl(["서버", "승인 지문", "현재", "판정"], [
            [esc(s), f"<code>{esc(v['approved'])}</code>", f"<code>{esc(v['current'])}</code>", pill(v["status"], "ok" if v["status"] == "trusted" else "up")]
            for s, v in g["attestation"].items()]))
    with b, st.container(key="card_market"):
        show(card_head("마켓플레이스 Tool 심사 (Poisoning 스캔)", "fa-virus", tone="up") + tbl(["Tool", "점수", "판정", "규칙"], [
            [f"<code>{esc(m['name'])}</code>", str(m["score"]), pill(m["decision"], "up" if m["decision"] == "격리" else "ok"),
             f"<span class='text-muted'>{esc(', '.join(m['rules']))}</span>"] for m in g["marketplace"]]))
    with st.container(key="card_secev"):
        show(card_head("보안 이벤트", "fa-triangle-exclamation", tone="warn") + tbl(["시각", "종류", "Tool", "주체", "실행", "내용"], [
            [esc(e["ts"]), pill(e["kind"], "warn"), f"<code>{esc(e['tool'])}</code>", esc(e["user"]), esc(e["run_id"]),
             f"<span class='text-muted'>{esc(', '.join(map(str, e['detail'])))}</span>"] for e in g["security_events"][:20]]))
    audit_table(g["audit"][:40])


def page_a2a(page: str) -> None:
    a = get("/ops/a2a")
    if not a:
        return
    show(page_head("A2A 제휴사", "다른 회사(글로벌인사이트 리서치)의 에이전트와 Agent2Agent 로 협업해요. 서명된 Agent Card 를 사전 등록한 공개키로 검증한 뒤에만 위임해요.",
                   "AGENT2AGENT", "fa-handshake"))
    c = a.get("card")
    left, right = st.columns([0.55, 0.45], gap="medium")
    with left:
        with st.container(key="card_a2acard"):
            if c:
                show(card_head(c["provider"], "fa-id-card", pill("서명 검증 통과", "ok", "fa-certificate"), "ok") + tbl(["항목", "값"], [
                    ["에이전트", f"<b>{esc(c['name'])}</b> v{esc(c['version'])}"], ["협상한 프로토콜", f"A2A {esc(c['protocol'])}"],
                    ["서명 키", f"<code>{esc(c['kid'])}</code> (ES256)"], ["카드 해시", f"<code>{esc(c['hash'])}</code>"],
                    ["엔드포인트", f"<code>{esc(c['endpoint'])}</code>"],
                    ["기능", (pill("스트리밍", "down") if c["streaming"] else "") + (pill("푸시 알림", "down") if c["push"] else "")]]))
            else:
                show(card_head("카드 검증 실패", "fa-ban", pill("협업 거부", "up"), "up") + f"<code>{esc(a['error'])}</code>")
        tr = next(iter(a["trust"].values()))
        with st.container(key="card_a2atrust"):
            show(card_head("계약 · 데이터 공유 범위", "fa-file-contract", tone="gold") + tbl(["항목", "값"], [
                ["계약", f"{esc(tr['contract'])} · 등록 {esc(tr['onboarded'])}"], ["허용 스킬", esc(", ".join(tr["allowed_skills"]))], ["보내는 데이터", esc(tr["data_shared"])]]))
    with right, st.container(key="panel_breaker"):
        bs = a["breaker"]
        show(card_head("서킷 브레이커 · 전달 방식", "fa-bolt", tone="warn") + "<div class='breaker'>" + "".join(
            f"<span class='{'on ' + s if s == bs else ''}'>{lbl}</span>" for s, lbl in (("closed", "정상(닫힘)"), ("half_open", "시험(반열림)"), ("open", "차단(열림)")))
            + f"</div><div class='my-2 text-[.78rem] text-sub'>연속 실패 {a['failures']}회 · 3회면 60초 차단 · 현재 전달 방식 <b class='text-ink'>{esc(a['mode'])}</b></div>")
        mode = st.radio("전달 방식", ["stream", "poll", "webhook"], index=["stream", "poll", "webhook"].index(a["mode"]), horizontal=True,
                        format_func=lambda m: {"stream": "스트리밍(SSE)", "poll": "폴링", "webhook": "웹훅(HMAC)"}[m])
        fault = st.selectbox("장애 주입(시연)", ["none", "slow", "error503", "tampered_card", "bad_card"],
                             format_func=lambda m: {"none": "정상", "slow": "지연", "error503": "503 장애", "tampered_card": "카드 변조", "bad_card": "서명 없는 카드"}[m])
        x, y = st.columns(2)
        if x.button("적용 (ops:admin)", type="primary", width="stretch"):
            r1 = api("POST", "/ops/a2a/mode", json={"mode": mode})
            if r1.status_code == 403:
                ss.need_stepup = True
            else:
                r2 = api("POST", "/ops/a2a/fault", json={"mode": fault})
                ss.flash = f"전달 방식 {mode} · 장애 주입 {fault} 적용" if r2.status_code == 200 else f"장애 주입 실패 {r2.status_code} · {detail_of(r2)}"
            st.rerun()
        if y.button("서킷 초기화", width="stretch"):
            r = api("POST", "/ops/a2a/reset")
            if r.status_code == 403:
                ss.need_stepup = True
            st.rerun()
        if ss.need_stepup:
            show(callout("stop", "403 insufficient_scope", "장애 주입·전환은 로그인 때 받지 않은 ops:admin 권한이 필요해요."))
            stepup_form("ops:admin", "a2a")
    with st.container(key="card_a2acalls"):
        show(card_head("최근 위임", "fa-clock-rotate-left") + tbl(["시각", "방식", "결과", "시도", "대기(백오프)", "이벤트", "서킷", "ms"], [
            [esc(x["ts"]), esc(x["mode"]), pill(x["status"], "ok" if x["status"] == "completed" else "up") + f" <span class='text-muted'>{esc(x.get('error', ''))}</span>",
             str(x["attempts"]), esc(x["waits"]), esc(" → ".join(x["events"])), esc(x["breaker"]), f"<span class='font-mono'>{x['ms']}</span>"] for x in a["calls"]]))


def page_costs(page: str) -> None:
    c = get("/ops/costs")
    if not c:
        return
    show(page_head("비용 · FinOps", "모든 LLM 호출을 실행·고객·에이전트·모델 등급별로 기록해요. 모의 모드라 실제 청구는 0이며 '실제 모델 단가로 쳤을 때' 값을 보여 줘요.",
                   "FINOPS", "fa-coins"))
    show(kpis([kpi("총비용", f"${c['total_usd']:.4f}", f"조간 {c['runs']}건", "fa-sack-dollar", hl=True),
               kpi("건당", f"${c['per_briefing_usd']:.4f}", f"예산 ${c['budget_per_briefing']}", "fa-receipt", "gold"),
               kpi("입력 토큰", f"{c['tokens_in']:,}", ico="fa-arrow-right-to-bracket", tone="down"),
               kpi("출력 토큰", f"{c['tokens_out']:,}", ico="fa-arrow-right-from-bracket", tone="violet"),
               kpi("Batch API 절감", f"${c['batch_saving_usd']:.4f}", "50% 할인 가정", "fa-layer-group", "ok"),
               kpi("캐싱 절감", f"${c['cache_saving_usd']:.4f}", "공통 접두부 60%", "fa-bolt", "dawn")]))
    cols = st.columns(3, gap="medium")
    for col, title, key in zip(cols, ("에이전트별", "모델 등급별", "고객별"), ("by_agent", "by_model", "by_customer")):
        with col, st.container(key=f"panel_cost_{key}"):
            show(card_head(title, "fa-chart-bar", tone="gold") + hbars(c[key]))
    with st.container(key="card_routing"):
        show(card_head("라우팅 정책 (Day089)", "fa-signs-post") + tbl(["등급", "입력 $/1M", "출력 $/1M", "쓰임"], [
            [esc(k), str(v[0]), str(v[1]), u] for (k, v), u in zip([(k, v) for k, v in c["prices"].items() if k != "mock"],
                                                                  ["기본(다듬기·요약·문의 챗)", "critic 반려 2회째 재작성", "사용 안 함(예산 정책상)"])]))


def page_quality(page: str) -> None:
    q = get("/ops/quality")
    if not q:
        return
    r = q["report"]
    if not r:
        show(callout("info", "eval/report.json 이 없어요", "<code>python -m eval.run_eval</code> 을 실행하세요."))
        return
    rel = r["release"]
    show(page_head("품질 · Release Gate", f"평가 {esc(r['generated'])} · 모델 {esc(r['model'])} · 골든셋 {r['golden']['passed']}/{r['golden']['total']}", "QUALITY", "fa-flag-checkered",
                   pill("배포 가능" if rel["release"] else "배포 중단", "ok" if rel["release"] else "up", "fa-rocket")))
    show("<div class='mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4'>" + "".join(
        f"<div class='rounded-2xl border border-solid border-line bg-white p-4 shadow-soft {'border-t-4 border-t-ok' if g['result'] == 'pass' else 'border-t-4 border-t-up'}'>"
        f"<div class='flex items-center justify-between text-[.74rem] font-bold text-sub'>{esc(k)}"
        f"{icon('fa-circle-check text-ok' if g['result'] == 'pass' else 'fa-circle-xmark text-up')}</div>"
        f"<div class='mt-1 font-mono text-[1.35rem] font-bold text-ink'>{esc(gate_value(k, g['value']))}</div>"
        f"<div class='text-[.72rem] text-muted'>{esc(g['desc'])} · 기준 {esc(g['threshold'])}</div></div>" for k, g in rel["gates"].items()) + "</div>")
    b, c = r["briefing"], r["chat"]
    show(kpis([kpi("Step", str(b["step"]), "도구 사용 과정", "fa-shoe-prints"), kpi("Plan", str(b["plan"]), "계획 순서", "fa-sitemap", "violet"),
               kpi("E2E", str(b["e2e"]), "결과", "fa-bullseye", "ok"), kpi("Rubric", str(b["rubric"]), "형식", "fa-list-check", "gold"),
               kpi("Ragas faithfulness", str(c["ragas"]["faithfulness"]), "문의 챗", "fa-quote-left", "down"),
               kpi("시뮬레이션", f"{r['simulation']['pass_rate'] * 100:.0f}%", f"{r['simulation']['total']}건", "fa-vials", "dawn")]))
    x, y = st.columns([0.58, 0.42], gap="medium")
    with x, st.container(key="panel_golden"):
        show(card_head("브리핑 골든셋 — 에이전트 4종 채점", "fa-clipboard-check") + tbl(["ID", "시나리오", "결과", "재작성", "검사", "제휴사"], [
            [esc(c_["id"]), esc(c_["desc"]), pill("통과", "ok") if c_["pass"] else pill("실패", "up"), str(c_["revisions"]),
             f"<span class='text-muted'>{esc(', '.join(sorted(set(c_['issues']))))}</span>", esc(c_["partner"])] for c_ in b["cases"]]))
    with y, st.container(key="panel_ragas"):
        rg = c["ragas"]
        show(card_head("문의 챗 Ragas · 평가자 보정", "fa-scale-balanced", tone="violet") + hbars(rg, lambda v: f"{v:.3f}")
             + f"<div class='mt-2 text-[.76rem] text-sub'>3인 라벨 Fleiss κ {r['calibration']['fleiss_kappa']} · LLM judge 위치 편향 제거 "
             f"{r['calibration']['judge_acc_biased']} → {r['calibration']['judge_acc_debiased']}</div>"
             "<div class='mt-3 text-[.7rem] font-bold uppercase tracking-widest text-muted'>보안 (OWASP LLM Top 10)</div>"
             + "".join(f"<div class='flex items-center gap-2 py-0.5 text-[.78rem] text-ink-2'>{icon('fa-circle-check text-ok' if ok else 'fa-circle-xmark text-up')}{esc(k)}</div>"
                       for k, ok in r["security"]["scenarios"].items()))
    s = r["simulation"]
    with st.container(key="card_sim"):
        show(card_head("시뮬레이션 — 고객 4명 × 의도 8 × 표현 변형 7", "fa-vials", tone="dawn")
             + f"<div class='grid gap-4 md:grid-cols-2'><div>{hbars(s['by_intent'], lambda v: f'{v * 100:.0f}%')}</div>"
             f"<div>{hbars(s['by_constraint'], lambda v: f'{v * 100:.0f}%')}</div></div>")


def page_lake(page: str) -> None:
    lk = get("/ops/lake")
    if not lk:
        return
    L = lk["layers"]
    show(page_head("Knowledge Lake", f"원천 → 정제 → 색인 3층 · 내 열람 등급 <b class='text-ink'>{esc(lk['max_class'])}</b> 이하만 보여요(정보교류차단).", "KNOWLEDGE LAKE",
                   "fa-database"))
    stages = [("fa-inbox", "원천(raw)", str(L["raw_files"]), ", ".join(f"{k} {v}" for k, v in L["by_format"].items())),
              ("fa-broom", "정제(clean)", str(L["clean_docs"]), f"실패 {len(L['failed'])} · 마스킹 {L['masked']}"),
              ("fa-magnifying-glass", "색인(index) · 내 등급", str(lk["chunks"]), f"BM25 + 해시 임베딩 · {L['ms']['index']}ms"),
              ("fa-tags", "분류", f"{L['by_class'].get('public', 0)} / {L['by_class'].get('internal', 0)} / {L['by_class'].get('restricted', 0)}", "고객 공개 / 사내 / 발간 전")]
    show("<div class='mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4'>" + "".join(
        f"<div class='relative rounded-2xl border border-solid border-line bg-white p-4 shadow-soft'><div class='flex items-center gap-2 text-[.74rem] font-bold text-sub'>"
        f"<span class='sp-ico h-8 w-8 bg-navy text-[.8rem] text-gold'>{icon(ico)}</span>{esc(t)}</div>"
        f"<div class='mt-2 font-mono text-[1.6rem] font-bold text-ink'>{esc(v)}</div><div class='text-[.72rem] text-muted'>{esc(s)}</div></div>"
        for ico, t, v, s in stages) + "</div>")
    cls_pill = {"public": ("고객 공개", "ok"), "internal": ("사내", "warn"), "restricted": ("발간 전", "up")}
    with st.container(key="card_docs"):
        show(card_head("문서", "fa-folder-open") + tbl(["문서", "분류", "종류", "발간", "종목", "청크"], [
            [f"<b class='text-ink'>{esc(d['title'])}</b><div class='text-[.72rem] text-muted'>{esc(d['doc_id'])} · {esc(d['source'])}</div>",
             pill(*cls_pill.get(d["class"], (d["class"], "gray"))), esc(d["category"]), esc(d["date"]),
             f"<span class='text-muted'>{esc(', '.join(d['tickers'][:3]))}</span>", str(d["chunks"])] for d in lk["documents"]]))
