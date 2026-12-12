"""임직원 워크스테이션 — PB 승인 큐 · 준법 2차 승인 · 운영 콘솔 · Knowledge Lake. (Day106 HITL 화면, Day107, Day111 관측)"""
from __future__ import annotations

import json

import httpx
import streamlit as st
from sp_client import API, api, get, logout, ss, step_up
from sp_components import (STATUS_TONE, avatar, checklist, chg, edition, esc, graph_svg, hbars, kdate, kpi, mark_img, pill, ref_table,
                           stagebar, timeline, waterfall, won)

NAV = {"pb": ["승인 큐", "내 고객", "실행 추적"],
       "compliance": ["준법 큐", "전체 실행", "실행 추적", "감사 로그"],
       "ops": ["대시보드", "실행 추적", "Gateway · 보안", "A2A 제휴사", "비용", "품질 · Release Gate", "Knowledge Lake"],
       "analyst": ["Knowledge Lake", "품질 · Release Gate", "대시보드"]}
NODE_KO = {"plan": "계획 세우는 중", "analyst": "사내 리서치 검색", "scout": "시세·뉴스 수집", "macro": "시장 지표 확인", "partner": "제휴사 A2A 위임",
           "writer": "초안 작성", "critic": "근거·준법 검증", "review": "PB 승인 대기"}


def staff_view() -> None:
    u = ss.user
    me = get("/me", {}) or {}
    with st.container(key="shell"):
        side, main = st.columns([0.19, 0.81])
        with side, st.container(key="sidenav"):
            st.markdown(f"<div class='sn-brand'>{mark_img(34)}<div><b>STOCKPICK</b><small>{'PB WORKSTATION' if u['role'] == 'pb' else 'CONSOLE'}</small></div></div>"
                        "<div class='sn-sec'>메뉴</div>", unsafe_allow_html=True)
            with st.container(key="navradio"):
                page = st.radio("메뉴", NAV[u["role"]], key=f"nav_{u['role']}", label_visibility="collapsed")
            st.markdown(f"<div class='sn-user'>{avatar(u['name'], 36)}<div><b>{esc(u['name'])}</b><small>{esc(me.get('title', ''))}</small></div></div>"
                        f"<div class='sn-scope'>scope · {esc(' '.join(s for s in me.get('scope', []) if s != 'openid'))}</div>", unsafe_allow_html=True)
            if ss.oauth:
                with st.expander("로그인 경로 · PKCE · OIDC"):
                    for k, v in ss.oauth["steps"]:
                        st.markdown(f"<div class='muted' style='color:#D0D5DD!important'><b style='color:#fff'>{esc(k)}</b> {esc(v)}</div>", unsafe_allow_html=True)
            if st.button("로그아웃", key="staff_logout"):
                logout()
        with main:
            if ss.flash:
                st.success(ss.flash)
                ss.flash = None
            {"승인 큐": page_queue, "준법 큐": page_queue, "전체 실행": page_queue, "내 고객": page_customers, "실행 추적": page_trace,
             "감사 로그": page_audit, "대시보드": page_dashboard, "Gateway · 보안": page_gateway, "A2A 제휴사": page_a2a, "비용": page_costs,
             "품질 · Release Gate": page_quality, "Knowledge Lake": page_lake}[page](page)


def topbar(title: str, sub: str, right: str = "") -> None:
    st.markdown(f"<div class='topbar'><div><h1>{esc(title)}</h1><div class='sub'>{sub}</div></div><div>{right}</div></div>", unsafe_allow_html=True)


# ======================================================================= 승인 큐 (PB · 준법)
FILTERS = {"승인 대기": "pending_pb", "준법 대기": "pending_compliance", "발송 완료": "published", "반려": "rejected", "전체": ""}


def page_queue(page: str) -> None:
    role = ss.user["role"]
    runs = (get("/runs", {}) or {}).get("runs", [])
    counts = {k: sum(1 for r in runs if not v or r["status"] == v) for k, v in FILTERS.items()}
    title = {"승인 큐": "승인 큐", "준법 큐": "준법 2차 승인", "전체 실행": "전체 실행"}[page]
    sub = ("AI가 쓴 담당 고객 브리핑을 검토하고 승인하세요. 승인한 순간에만 발송 권한(60초 승인 토큰)이 생깁니다." if role == "pb"
           else "검증에서 해소되지 않은 문제가 있는 브리핑은 준법감시인이 2차 승인합니다. 승인 뒤 내용이 바뀌면 발송되지 않습니다.")
    topbar(title, sub, pill(f"승인 대기 {counts['승인 대기']}", "amber", True) + " " + pill(f"준법 대기 {counts['준법 대기']}", "violet", True))
    default = "준법 대기" if page == "준법 큐" else "승인 대기" if page == "승인 큐" else "전체"
    ql, qc, qr = st.columns([0.27, 0.43, 0.30])
    with ql:
        with st.container(key="qfilter"):
            f = st.radio("필터", list(FILTERS), index=list(FILTERS).index(default), key=f"qf_{page}", horizontal=True, label_visibility="collapsed",
                         format_func=lambda k: f"{k} {counts[k]}")
        rows = [r for r in runs if not FILTERS[f] or r["status"] == FILTERS[f]]
        if not rows:
            st.markdown("<div class='card empty'><b>비어 있어요</b>지금 처리할 브리핑이 없습니다.</div>", unsafe_allow_html=True)
        if rows and (ss.sel not in {r["run_id"] for r in rows}):
            ss.sel = rows[0]["run_id"]
        for r in rows[:30]:
            sel = r["run_id"] == ss.sel
            with st.container(key=f"{'qsel' if sel else 'q'}_{r['run_id'].replace('-', '_')}"):
                badges = pill(r["status_label"], STATUS_TONE.get(r["status"], "gray"), True)
                if r["revisions"]:
                    badges += pill(f"재작성 {r['revisions']}", "blue")
                if r["needs_compliance"]:
                    badges += pill("준법 2차", "violet")
                if r["issues"]:
                    badges += pill(f"검사 {r['issues']}건", "amber")
                st.markdown(f"<div class='qi'><div class='t'><div class='who'>{avatar(r['customer'], 26)}{esc(r['customer'])}</div>"
                            f"<span class='muted'>{esc(r['run_id'][-4:])} · {esc(r['mode'])}</span></div><div class='hl'>{esc(r.get('headline') or '작성 중…')}</div>"
                            f"<div class='ft'>{badges}</div></div>", unsafe_allow_html=True)
                if not sel and st.button("열기", key=f"open_{r['run_id']}"):
                    ss.sel = r["run_id"]
                    st.rerun()
    if not ss.sel:
        return
    v = get(f"/runs/{ss.sel}")
    if not v:
        return
    d, refs = v.get("draft"), v.get("refs", {})
    with qc:
        st.markdown(f"<div class='muted' style='margin-bottom:6px'>고객 화면 미리보기 · {esc(v['customer'])} · {esc(v['profile'].get('risk_profile', ''))} · "
                    f"{esc(v['profile'].get('channel', ''))}</div>", unsafe_allow_html=True)
        st.markdown(edition(d, refs, {"status": v["status_label"]}), unsafe_allow_html=True)
        with st.expander(f"근거 원장 {len(refs)}건 — 등급·신뢰도·자료 나이"):
            st.markdown(ref_table(refs), unsafe_allow_html=True)
    with qr:
        with st.container(key="panel_review"):
            st.markdown(f"<div class='card' style='border:0;padding:0'><h4>검증 패널 {pill(v['status_label'], STATUS_TONE.get(v['status'], 'gray'), True)}</h4>"
                        f"{stagebar(v['status'], bool(v['needs_compliance']))}</div>", unsafe_allow_html=True)
            st.markdown(checklist(v.get("issues", [])), unsafe_allow_html=True)
            actions(v)
        with st.container(key="panel_agents"):
            p = v.get("partner") or {}
            ps = {"completed": pill("제휴사 응답", "green", True), "failed": pill("제휴사 장애 → 사내 자료만", "red", True),
                  "rejected": pill("제휴사 카드 검증 실패", "red", True), "circuit_open": pill("서킷 열림", "amber", True)}.get(p.get("status"), pill("-", "gray"))
            cost, secs = v.get("cost_usd", 0), v.get("ms", 0) / 1000
            st.markdown(f"<h4 style='margin:0 0 6px;font-size:15px'>에이전트 기록</h4><div class='chips'>{ps}"
                        f"{pill('외부 데이터 포함', 'violet') if v.get('tainted') else ''}{pill(f'비용 ${cost:.4f}', 'gray')}"
                        f"{pill(f'{secs:.1f}초', 'gray')}</div>", unsafe_allow_html=True)
            st.markdown("<div class='sec-t'>계획</div>" + "".join(f"<div class='muted'>· {esc(s)}</div>" for s in v.get("plan", [])), unsafe_allow_html=True)
            st.markdown("<div class='sec-t'>진행</div>" + timeline(v.get("history", [])), unsafe_allow_html=True)


def actions(v: dict) -> None:
    role, p = ss.user["role"], v.get("pending")
    if not p:
        if v["status"] == "published":
            st.success(f"발송 완료 · {(v.get('result') or {}).get('message_id', '')}")
        elif v["status"] == "rejected":
            st.warning("반려된 브리핑입니다")
        return
    mine = (p["stage"] == "pb" and role == "pb") or (p["stage"] == "compliance" and role == "compliance")
    if not mine:
        st.info("PB 승인 대기 중입니다" if p["stage"] == "pb" else "준법감시인 2차 승인 대기 중입니다")
        return
    if p["stage"] == "pb" and v["needs_compliance"]:
        st.markdown(f"<div class='muted'>{pill('준법 2차 필요', 'violet')} 승인하면 준법감시인 큐로 넘어갑니다</div>", unsafe_allow_html=True)
    comment = st.text_area("메모(고객에게 보이지 않음)", key=f"cm_{v['run_id']}", height=68, placeholder="승인·반려 사유를 남기면 감사 로그에 기록됩니다")
    label = "승인하고 발송" if (p["stage"] == "compliance" or not v["needs_compliance"]) else "승인 → 준법 검토 요청"
    if st.button(label, key=f"ap_{v['run_id']}", type="primary", use_container_width=True):
        decide(v["run_id"], {"action": "approve", "comment": comment})
    if p["stage"] == "pb":
        a, b = st.columns(2)
        if a.button("재작성 요청", key=f"rv_{v['run_id']}", use_container_width=True):
            decide(v["run_id"], {"action": "revise", "comment": comment})
        if b.button("반려", key=f"rj_{v['run_id']}", use_container_width=True):
            decide(v["run_id"], {"action": "reject", "comment": comment or "PB 반려"})
        with st.expander("직접 수정 — 수정 후 자동 재검증"):
            from sp_components import REF_RE
            d = v["draft"]
            opts = {"headline": f"헤드라인 · {d['headline']}"}
            for k, l in iter_lines(d):
                opts[k] = f"{k} · {REF_RE.sub('', l['text'])[:40]}"
            key = st.selectbox("고칠 문장", list(opts), format_func=lambda k: opts[k], key=f"ek_{v['run_id']}")
            cur = d["headline"] if key == "headline" else dict(iter_lines(d))[key]["text"]
            new = st.text_area("새 문장(근거 번호 [ID] 를 지우면 검증에서 걸립니다)", value=cur, key=f"ev_{v['run_id']}_{key}", height=90)
            if st.button("수정 반영", key=f"ed_{v['run_id']}"):
                edits = {"headline": new} if key == "headline" else {"lines": {key: new}}
                decide(v["run_id"], {"action": "edit", "edits": edits, "comment": comment})
    else:
        if st.button("반려", key=f"crj_{v['run_id']}", use_container_width=True):
            decide(v["run_id"], {"action": "reject", "comment": comment or "준법 반려"})


def iter_lines(d: dict):
    for sec in ("summary", "market", "partner"):
        for i, l in enumerate(d.get(sec, [])):
            yield f"{sec}:{i}", l
    for hi, h in enumerate(d.get("holdings", [])):
        for li, l in enumerate(h["lines"]):
            yield f"h{hi}:{li}", l


def decide(run_id: str, body: dict) -> None:
    with st.spinner("처리 중…"):
        r = api("POST", f"/runs/{run_id}/decision", json=body)
    if r.status_code == 200:
        v = r.json()
        ss.flash = {"published": f"발송했습니다 — {(v.get('result') or {}).get('message_id', '')} (승인 토큰의 내용 해시가 일치)",
                    "pending_compliance": "준법감시인 2차 승인 큐로 넘겼습니다", "rejected": "반려했습니다",
                    "pending_pb": "다시 작성·검증했습니다 — 검증 패널을 확인하세요"}.get(v["status"], v["status_label"])
    else:
        ss.flash = None
        st.error(f"{r.status_code} — {r.json().get('detail')}")
        return
    st.rerun()


# ======================================================================= 내 고객 (브리핑 생성 · SSE 진행)
def page_customers(page: str) -> None:
    custs = (get("/customers", {}) or {}).get("customers", [])
    topbar("내 고객", "담당 고객의 포트폴리오와 오늘 브리핑 상태. '지금 생성'은 아침 배치와 같은 에이전트 워크플로우를 바로 실행합니다.")
    c1, c2 = st.columns([3, 1])
    if c2.button("담당 고객 전체 배치 실행", type="primary", use_container_width=True):
        with st.spinner("에이전트가 담당 고객 브리핑을 병렬로 작성하는 중…"):
            r = api("POST", "/batch", json={})
        ss.flash = f"배치 완료 — {len((r.json() or {}).get('results', []))}건 작성" if r.status_code == 200 else f"배치 실패 {r.status_code}"
        st.rerun()
    cols = st.columns(2)
    for i, c in enumerate(custs):
        with cols[i % 2], st.container(key=f"panel_c_{c['customer_id']}"):
            last = c.get("last_run") or {}
            st.markdown(f"<div class='qi'><div class='t'><div class='who'>{avatar(c['name'], 34)}<div>{esc(c['name'])} {pill(c['risk_profile'], 'gray')}"
                        f"<div class='muted'>{esc(c['channel'])} · {esc(', '.join(c['holdings']))}</div></div></div>"
                        f"<div style='text-align:right'><b class='num'>{won(c['total'])}</b><div>{chg(c['day_change_pct'], 2)}</div></div></div>"
                        f"<div class='ft' style='margin-top:8px'>{pill('오늘 브리핑 ' + last.get('status_label', '없음'), STATUS_TONE.get(last.get('status'), 'gray'), True)}"
                        f"<span class='muted'>{esc(last.get('headline') or '')}</span></div></div>", unsafe_allow_html=True)
            st.markdown("".join(f"<div class='hrow'><div><b>{esc(h['name'])}</b> <span class='muted'>변동성 {esc(h['volatility'])} · 손익 {h['pnl_pct']:+.1f}%</span>"
                                f"<div class='w'><i style='width:{h['weight']}%'></i></div></div><div class='muted'>비중 {h['weight']}%</div><div style='text-align:right'>"
                                f"{chg(h['change_pct'])}</div></div>" for h in c.get("detail", [])), unsafe_allow_html=True)
            if st.button("지금 브리핑 생성", key=f"gen_{c['customer_id']}"):
                generate(c["customer_id"])


def generate(cid: str) -> None:
    status = st.status("에이전트 워크플로우 시작", expanded=True)
    done = None
    with httpx.stream("POST", f"{API}/runs/stream", json={"customer_id": cid}, headers={"Authorization": f"Bearer {ss.token}"}, timeout=120) as r:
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
    if done:
        status.update(label=f"완료 — {done['run_id']} · PB 승인 대기", state="complete")
        ss.sel = done["run_id"]
        ss[f"nav_{ss.user['role']}"] = "승인 큐"
        ss.flash = f"{done['run_id']} 초안이 승인 큐에 올라왔습니다"
        st.rerun()


# ======================================================================= 실행 추적
def page_trace(page: str) -> None:
    runs = (get("/runs", {}) or {}).get("runs", [])
    topbar("실행 추적", "브리핑 1건 = 트레이스 1개. 노드·Tool·LLM·A2A 호출의 순서와 시간을 워터폴로 봅니다(LangSmith 스타일 · OTel 스팬으로도 내보냄).")
    g = get("/ops/graph", {}) or {}
    if not runs:
        st.info("실행 기록이 없습니다")
        return
    ids = [r["run_id"] for r in runs]
    pick = st.selectbox("실행", ids, index=ids.index(ss.sel) if ss.sel in ids else 0,
                        format_func=lambda i: next(f"{r['run_id']} · {r['customer']} · {r['status_label']}" for r in runs if r["run_id"] == i))
    t = (get(f"/runs/{pick}/trace", {}) or {}).get("tree", [])
    active = {r["name"].split(":", 1)[1] for r in t if r["kind"] == "node"}
    st.markdown(graph_svg(g.get("edges", []), active), unsafe_allow_html=True)
    tools = [r for r in t if r["kind"] == "tool"]
    llm = [r for r in t if r["kind"] == "llm"]
    st.markdown("<div class='kpis'>" + kpi("스팬", str(len(t))) + kpi("노드 실행", str(sum(r["kind"] == "node" for r in t)))
                + kpi("Tool 호출", str(len(tools)), f"거부 {sum(1 for r in tools if r['attrs'].get('denied'))}")
                + kpi("LLM 호출", str(len(llm)), f"토큰 {sum(r['attrs'].get('tokens_in', 0) + r['attrs'].get('tokens_out', 0) for r in llm):,}")
                + kpi("A2A", str(sum(r["kind"] == "a2a" for r in t))) + kpi("보안 이벤트", str(sum(r["kind"] == "guard" and r["name"].startswith("security") for r in t)))
                + "</div>", unsafe_allow_html=True)
    with st.container(key="panel_wf"):
        st.markdown(waterfall(t), unsafe_allow_html=True)


# ======================================================================= 감사 로그 (step-up)
def page_audit(page: str) -> None:
    topbar("감사 로그", "승인·반려 기록과 Gateway Tool 호출 감사. 로그인 때는 받지 않는 audit:read 권한이 필요합니다(step-up).")
    r = api("GET", "/audit")
    if r.status_code == 403:
        st.markdown(f"<div class='card'><h4>{pill('403 insufficient_scope', 'red')} 권한이 더 필요합니다</h4><div class='code'>WWW-Authenticate: "
                    f"{esc(r.headers.get('www-authenticate', ''))}</div></div>", unsafe_allow_html=True)
        if st.button("권한 상승 요청 (audit:read)", type="primary"):
            step_up()
        return
    a = r.json()
    st.markdown("<div class='card'><h4>승인·반려 기록</h4><table class='tbl'><tr><th>시각</th><th>실행</th><th>단계</th><th>동작</th><th>누가</th><th>메모</th></tr>" + "".join(
        f"<tr><td>{esc(x.get('ts', ''))}</td><td>{esc(x['run_id'])}</td><td>{esc(x.get('stage', ''))}</td><td>{esc(x.get('action', ''))}</td>"
        f"<td>{esc(x.get('by', ''))}</td><td>{esc(x.get('comment', ''))}</td></tr>" for x in a["decisions"][:60]) + "</table></div>", unsafe_allow_html=True)
    audit_table(a["gateway"][:60])


def audit_table(rows: list[dict]) -> None:
    st.markdown("<div class='card' style='margin-top:10px'><h4>Gateway 감사 로그</h4><table class='tbl'><tr><th>시각</th><th>주체</th><th>대리</th><th>Tool</th>"
                "<th>결정</th><th>위험</th><th>정화</th><th>ms</th></tr>" + "".join(
                    f"<tr><td>{esc(x['ts'])}</td><td>{esc(x['user'])}</td><td>{esc(x.get('actor', ''))}</td><td><code>{esc(x['tool'])}</code></td>"
                    f"<td>{pill('허용', 'green') if x['decision'] == 'allow' else pill('거부', 'red')} <span class='muted'>{esc(x.get('reason', ''))}</span></td>"
                    f"<td>{esc(x['risk'])}</td><td>{esc(','.join(x.get('sanitized', [])))}</td><td>{x['ms']}</td></tr>" for x in rows) + "</table></div>",
                unsafe_allow_html=True)


# ======================================================================= 운영 콘솔
def page_dashboard(page: str) -> None:
    o = get("/ops/overview")
    if not o:
        st.warning("운영 지표를 볼 권한이 없습니다")
        return
    rep = (get("/ops/quality", {}) or {}).get("report", {})
    gate = rep.get("release", {})
    topbar("운영 대시보드", f"{kdate(o['today'])} · 아침 배치 {esc(o['scheduler'])} · 마지막 배치 {esc(o['last_batch'] or '없음')}",
           pill(f"Release Gate {'통과' if gate.get('release') else '확인 필요'}", "green" if gate.get("release") else "red", True))
    bs = o["by_status"]
    st.markdown("<div class='kpis'>" + kpi("오늘 브리핑", str(o["runs"]), f"발송 {bs.get('발송 완료', 0)} · 반려 {bs.get('반려', 0)}", True)
                + kpi("승인 대기", str(bs.get("PB 승인 대기", 0) + bs.get("준법 승인 대기", 0)), f"준법 {bs.get('준법 승인 대기', 0)}")
                + kpi("생성 p95", f"{o['p95_ms'] / 1000:.1f}초", f"p50 {o['p50_ms'] / 1000:.1f}초")
                + kpi("건당 비용", f"${o['cost']['per_briefing_usd']:.4f}", f"예산 ${o['cost']['budget_per_briefing']}")
                + kpi("Gateway 호출", f"{o['gateway']['calls']:,}", f"거부 {o['gateway']['denied']} · 보안 이벤트 {o['gateway']['security_events']}")
                + kpi("A2A 서킷", {"closed": "정상", "open": "차단", "half_open": "시험"}[o["a2a"]["breaker"]], f"호출 {o['a2a']['calls']} · 실패 {o['a2a']['failures']}")
                + "</div>", unsafe_allow_html=True)
    if st.button("아침 배치 지금 실행 (전 고객)", type="primary"):
        with st.spinner("전 고객 브리핑을 병렬로 작성하는 중…"):
            r = api("POST", "/batch", json={})
        n = len(r.json().get("results", [])) if r.status_code == 200 else -1
        ss.flash = (f"배치 완료 — 새로 작성 {n}건" if n > 0 else "오늘 브리핑이 이미 모두 작성되어 있습니다(07:00 스케줄러 실행분)") if n >= 0 else f"배치 실패 {r.status_code}"
        st.rerun()
    a, b = st.columns([0.6, 0.4])
    with a, st.container(key="panel_recent"):
        st.markdown("<h4 style='margin:0 0 6px'>최근 실행</h4><table class='tbl'><tr><th>실행</th><th>고객</th><th>상태</th><th>재작성</th><th>검사</th><th>소요</th></tr>"
                    + "".join(f"<tr><td>{esc(r['run_id'])}</td><td>{esc(r['customer_id'])}</td><td>{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'))}</td>"
                              f"<td>{r['revisions']}</td><td>{r['issues']}</td><td>{r['ms'] / 1000:.1f}초</td></tr>" for r in o["recent"]) + "</table>",
                    unsafe_allow_html=True)
    with b, st.container(key="panel_side"):
        fb = o["feedback"]
        pos = "-" if fb["positive"] is None else f"{fb['positive'] * 100:.0f}%"
        st.markdown(f"<h4 style='margin:0 0 6px'>운영 신호</h4><table class='tbl'><tr><td>OTel 스팬</td><td><b>{o['otel']['spans']}</b> (GenAI {o['otel']['genai_spans']})</td></tr>"
                    f"<tr><td>문의 챗 캐시 적중</td><td><b>{o['cache']['hit_rate'] * 100:.0f}%</b> ({o['cache']['hits']}/{o['cache']['hits'] + o['cache']['misses']})</td></tr>"
                    f"<tr><td>고객 피드백</td><td><b>{fb['count']}</b>건 · 긍정 {pos}</td></tr>"
                    f"<tr><td>PB 반려</td><td><b>{fb['pb_rejects']}</b>건</td></tr><tr><td>오늘 비용</td><td><b>${o['cost']['total_usd']:.4f}</b> / 예산 ${o['cost']['budget_daily']}</td></tr></table>",
                    unsafe_allow_html=True)


def page_gateway(page: str) -> None:
    g = get("/ops/gateway")
    if not g:
        return
    topbar("Gateway · 보안", "모든 에이전트 Tool 호출의 단일 관문. 토큰·scope·고객 관계·위험도·한도·출력 정화·서버 지문(Attestation)을 한곳에서 검사합니다.")
    st.markdown("<div class='card'><h4>Tool 레지스트리</h4><table class='tbl'><tr><th>Tool</th><th>scope</th><th>위험</th><th>승인 정책</th><th>외부 데이터</th><th>상태</th><th>설명</th></tr>" + "".join(
        f"<tr><td><code>{esc(t['tool'])}</code></td><td>{esc(t['scopes'])}</td><td>{pill(t['risk'] + ' ' + str(t['score']), {'high': 'red', 'medium': 'amber'}.get(t['risk'], 'green'))}</td>"
        f"<td>{esc(t['approval'])}</td><td>{'정화' if t['open_world'] else '-'}</td><td>{pill('활성', 'green') if t['enabled'] else pill('비활성', 'red')}</td>"
        f"<td class='muted'>{esc(t['description'][:60])}</td></tr>" for t in g["registry"]) + "</table></div>", unsafe_allow_html=True)
    a, b = st.columns(2)
    with a:
        st.markdown("<div class='card'><h4>서버 지문 (Attestation)</h4><table class='tbl'><tr><th>서버</th><th>승인 지문</th><th>현재</th><th>판정</th></tr>" + "".join(
            f"<tr><td>{esc(s)}</td><td><code>{esc(v['approved'])}</code></td><td><code>{esc(v['current'])}</code></td><td>{pill(v['status'], 'green' if v['status'] == 'trusted' else 'red')}</td></tr>"
            for s, v in g["attestation"].items()) + "</table></div>", unsafe_allow_html=True)
    with b:
        st.markdown("<div class='card'><h4>마켓플레이스 Tool 심사 (Poisoning 스캔)</h4><table class='tbl'><tr><th>Tool</th><th>점수</th><th>판정</th><th>규칙</th></tr>" + "".join(
            f"<tr><td><code>{esc(m['name'])}</code></td><td>{m['score']}</td><td>{pill(m['decision'], 'red' if m['decision'] == '격리' else 'green')}</td>"
            f"<td class='muted'>{esc(', '.join(m['rules']))}</td></tr>" for m in g["marketplace"]) + "</table></div>", unsafe_allow_html=True)
    st.markdown("<div class='card' style='margin-top:10px'><h4>보안 이벤트</h4><table class='tbl'><tr><th>시각</th><th>종류</th><th>Tool</th><th>주체</th><th>실행</th><th>내용</th></tr>" + "".join(
        f"<tr><td>{esc(e['ts'])}</td><td>{pill(e['kind'], 'amber')}</td><td><code>{esc(e['tool'])}</code></td><td>{esc(e['user'])}</td><td>{esc(e['run_id'])}</td>"
        f"<td class='muted'>{esc(', '.join(map(str, e['detail'])))}</td></tr>" for e in g["security_events"][:20]) + "</table></div>", unsafe_allow_html=True)
    audit_table(g["audit"][:40])


def page_a2a(page: str) -> None:
    a = get("/ops/a2a")
    if not a:
        return
    topbar("A2A 제휴사", "다른 회사(글로벌인사이트 리서치)의 에이전트와 Agent2Agent 로 협업합니다. 서명된 Agent Card 를 사전 등록한 공개키로 검증한 뒤에만 위임합니다.")
    c = a.get("card")
    left, right = st.columns([0.55, 0.45])
    with left:
        if c:
            st.markdown(f"<div class='card'><h4>{pill('서명 검증 통과', 'green', True)} {esc(c['provider'])}</h4><table class='tbl'>"
                        f"<tr><td>에이전트</td><td><b>{esc(c['name'])}</b> v{esc(c['version'])}</td></tr><tr><td>협상한 프로토콜</td><td>A2A {esc(c['protocol'])}</td></tr>"
                        f"<tr><td>서명 키</td><td><code>{esc(c['kid'])}</code> (ES256)</td></tr><tr><td>카드 해시</td><td><code>{esc(c['hash'])}</code></td></tr>"
                        f"<tr><td>엔드포인트</td><td><code>{esc(c['endpoint'])}</code></td></tr><tr><td>기능</td><td>{pill('스트리밍', 'blue') if c['streaming'] else ''} "
                        f"{pill('푸시 알림', 'blue') if c['push'] else ''}</td></tr></table></div>", unsafe_allow_html=True)
        else:
            st.markdown(f"<div class='card'><h4>{pill('협업 거부', 'red', True)} 카드 검증 실패</h4><div class='code'>{esc(a['error'])}</div></div>", unsafe_allow_html=True)
        tr = next(iter(a["trust"].values()))
        st.markdown(f"<div class='card' style='margin-top:10px'><h4>계약·데이터 공유 범위</h4><table class='tbl'><tr><td>계약</td><td>{esc(tr['contract'])} · 등록 {esc(tr['onboarded'])}</td></tr>"
                    f"<tr><td>허용 스킬</td><td>{esc(', '.join(tr['allowed_skills']))}</td></tr><tr><td>보내는 데이터</td><td>{esc(tr['data_shared'])}</td></tr></table></div>",
                    unsafe_allow_html=True)
    with right, st.container(key="panel_breaker"):
        bs = a["breaker"]
        st.markdown("<h4 style='margin:0 0 8px'>서킷 브레이커 · 전달 방식</h4><div class='breaker'>" + "".join(
            f"<span class='{'on ' + s if s == bs else ''}'>{l}</span>" for s, l in (("closed", "정상(닫힘)"), ("half_open", "시험(반열림)"), ("open", "차단(열림)")))
            + f"</div><div class='muted' style='margin:6px 0'>연속 실패 {a['failures']}회 · 3회면 60초 차단 · 현재 전달 방식 <b>{esc(a['mode'])}</b></div>", unsafe_allow_html=True)
        mode = st.radio("전달 방식", ["stream", "poll", "webhook"], index=["stream", "poll", "webhook"].index(a["mode"]), horizontal=True,
                        format_func=lambda m: {"stream": "스트리밍(SSE)", "poll": "폴링", "webhook": "웹훅(HMAC)"}[m])
        fault = st.selectbox("장애 주입(시연)", ["none", "slow", "error503", "tampered_card", "bad_card"],
                             format_func=lambda m: {"none": "정상", "slow": "지연", "error503": "503 장애", "tampered_card": "카드 변조", "bad_card": "서명 없는 카드"}[m])
        x, y = st.columns(2)
        if x.button("적용 (ops:admin)", type="primary", use_container_width=True):
            r1 = api("POST", "/ops/a2a/mode", json={"mode": mode})
            if r1.status_code == 403:
                ss.flash = None
                st.session_state["need_stepup"] = True
            else:
                api("POST", "/ops/a2a/fault", json={"mode": fault})
                ss.flash = f"전달 방식 {mode} · 장애 주입 {fault} 적용"
            st.rerun()
        if y.button("서킷 초기화", use_container_width=True):
            r = api("POST", "/ops/a2a/reset")
            if r.status_code == 403:
                st.session_state["need_stepup"] = True
            st.rerun()
        if st.session_state.get("need_stepup"):
            st.markdown(f"<div class='muted'>{pill('403 insufficient_scope', 'red')} 장애 주입·전환은 로그인 때 받지 않은 ops:admin 권한이 필요합니다</div>",
                        unsafe_allow_html=True)
            if st.button("권한 상승 요청 (ops:admin)"):
                st.session_state["need_stepup"] = False
                step_up()
    st.markdown("<div class='card' style='margin-top:10px'><h4>최근 위임</h4><table class='tbl'><tr><th>시각</th><th>방식</th><th>결과</th><th>시도</th><th>대기(백오프)</th>"
                "<th>이벤트</th><th>서킷</th><th>ms</th></tr>" + "".join(
                    f"<tr><td>{esc(x['ts'])}</td><td>{esc(x['mode'])}</td><td>{pill(x['status'], 'green' if x['status'] == 'completed' else 'red')} "
                    f"<span class='muted'>{esc(x.get('error', ''))}</span></td><td>{x['attempts']}</td><td>{esc(x['waits'])}</td><td>{esc(' → '.join(x['events']))}</td>"
                    f"<td>{esc(x['breaker'])}</td><td>{x['ms']}</td></tr>" for x in a["calls"]) + "</table></div>", unsafe_allow_html=True)


def page_costs(page: str) -> None:
    c = get("/ops/costs")
    if not c:
        return
    topbar("비용 · FinOps", "모든 LLM 호출을 실행·고객·에이전트·모델 등급별로 기록합니다. 모의 모드라 실제 청구는 0이며 '실제 모델 단가로 쳤을 때' 값을 보여 줍니다.")
    st.markdown("<div class='kpis'>" + kpi("총비용", f"${c['total_usd']:.4f}", f"브리핑 {c['runs']}건", True) + kpi("건당", f"${c['per_briefing_usd']:.4f}", f"예산 ${c['budget_per_briefing']}")
                + kpi("입력 토큰", f"{c['tokens_in']:,}") + kpi("출력 토큰", f"{c['tokens_out']:,}") + kpi("Batch API 절감", f"${c['batch_saving_usd']:.4f}", "50% 할인 가정")
                + kpi("캐싱 절감", f"${c['cache_saving_usd']:.4f}", "공통 접두부 60%") + "</div>", unsafe_allow_html=True)
    a, b, d = st.columns(3)
    for col, title, key in ((a, "에이전트별", "by_agent"), (b, "모델 등급별", "by_model"), (d, "고객별", "by_customer")):
        with col, st.container(key=f"panel_cost_{key}"):
            st.markdown(f"<h4 style='margin:0 0 6px'>{title}</h4>" + hbars(c[key]), unsafe_allow_html=True)
    st.markdown("<div class='card' style='margin-top:10px'><h4>라우팅 정책 (Day089)</h4><table class='tbl'><tr><th>등급</th><th>입력 $/1M</th><th>출력 $/1M</th><th>쓰임</th></tr>"
                + "".join(f"<tr><td>{k}</td><td>{v[0]}</td><td>{v[1]}</td><td>{u}</td></tr>" for (k, v), u in zip(
                    [(k, v) for k, v in c["prices"].items() if k != "mock"],
                    ["기본(다듬기·요약·문의 챗)", "critic 반려 2회째 재작성", "사용 안 함(예산 정책상)"])) + "</table></div>", unsafe_allow_html=True)


def page_quality(page: str) -> None:
    q = get("/ops/quality")
    if not q:
        return
    r = q["report"]
    if not r:
        st.info("eval/report.json 이 없습니다 — python -m eval.run_eval")
        return
    rel = r["release"]
    topbar("품질 · Release Gate", f"평가 {esc(r['generated'])} · 모델 {esc(r['model'])} · 골든셋 {r['golden']['passed']}/{r['golden']['total']}",
           pill("배포 가능" if rel["release"] else "배포 중단", "green" if rel["release"] else "red", True))
    st.markdown("<div class='gates'>" + "".join(
        f"<div class='gate {g['result']}'><div class='t'>{esc(k)}</div><div class='v'>{g['value']}</div><div class='muted'>{esc(g['desc'])} · 기준 {g['threshold']}</div></div>"
        for k, g in rel["gates"].items()) + "</div>", unsafe_allow_html=True)
    b, c = r["briefing"], r["chat"]
    st.markdown("<div class='kpis' style='margin-top:12px'>" + kpi("Step", str(b["step"]), "도구 사용 과정") + kpi("Plan", str(b["plan"]), "계획 순서")
                + kpi("E2E", str(b["e2e"]), "결과") + kpi("Rubric", str(b["rubric"]), "형식") + kpi("Ragas faithfulness", str(c["ragas"]["faithfulness"]), "문의 챗")
                + kpi("시뮬레이션", f"{r['simulation']['pass_rate'] * 100:.0f}%", f"{r['simulation']['total']}건") + "</div>", unsafe_allow_html=True)
    x, y = st.columns([0.58, 0.42])
    with x, st.container(key="panel_golden"):
        st.markdown("<h4 style='margin:0 0 6px'>브리핑 골든셋 — 에이전트 4종 채점</h4><table class='tbl'><tr><th>ID</th><th>시나리오</th><th>결과</th><th>재작성</th><th>검사</th><th>제휴사</th></tr>"
                    + "".join(f"<tr><td>{x_['id']}</td><td>{esc(x_['desc'])}</td><td>{pill('통과', 'green') if x_['pass'] else pill('실패', 'red')}</td><td>{x_['revisions']}</td>"
                              f"<td class='muted'>{esc(', '.join(sorted(set(x_['issues']))))}</td><td>{esc(x_['partner'])}</td></tr>" for x_ in b["cases"]) + "</table>",
                    unsafe_allow_html=True)
    with y, st.container(key="panel_ragas"):
        rg = c["ragas"]
        st.markdown("<h4 style='margin:0 0 6px'>문의 챗 Ragas · 평가자 보정</h4>" + hbars(rg, lambda v: f"{v:.3f}")
                    + f"<div class='muted' style='margin-top:8px'>3인 라벨 Fleiss κ {r['calibration']['fleiss_kappa']} · LLM judge 위치 편향 제거 "
                      f"{r['calibration']['judge_acc_biased']} → {r['calibration']['judge_acc_debiased']}</div>", unsafe_allow_html=True)
        st.markdown("<div class='sec-t'>보안 (OWASP LLM Top 10)</div>" + "".join(
            f"<div class='muted'>{'✓' if ok else '×'} {esc(k)}</div>" for k, ok in r["security"]["scenarios"].items()), unsafe_allow_html=True)
    s = r["simulation"]
    st.markdown("<div class='card' style='margin-top:10px'><h4>시뮬레이션 — 고객 4명 × 의도 8 × 표현 변형 7</h4><div style='display:grid;grid-template-columns:1fr 1fr;gap:16px'>"
                f"<div>{hbars(s['by_intent'], lambda v: f'{v * 100:.0f}%')}</div><div>{hbars(s['by_constraint'], lambda v: f'{v * 100:.0f}%')}</div></div></div>",
                unsafe_allow_html=True)


def page_lake(page: str) -> None:
    lk = get("/ops/lake")
    if not lk:
        return
    L = lk["layers"]
    topbar("Knowledge Lake", f"원천 → 정제 → 색인 3층 · 내 열람 등급 <b>{esc(lk['max_class'])}</b> 이하만 보입니다(정보교류차단).")
    st.markdown("<div class='funnel'>" + f"<div><small>원천(raw)</small><b>{L['raw_files']}</b><small>{esc(', '.join(f'{k} {v}' for k, v in L['by_format'].items()))}</small></div>"
                + f"<div><small>정제(clean)</small><b>{L['clean_docs']}</b><small>실패 {len(L['failed'])} · 마스킹 {esc(L['masked'])}</small></div>"
                + f"<div><small>색인(index) · 내 등급</small><b>{lk['chunks']}</b><small>BM25 + 해시 임베딩 · {L['ms']['index']}ms</small></div>"
                + f"<div><small>분류</small><b>{L['by_class'].get('public', 0)} / {L['by_class'].get('internal', 0)} / {L['by_class'].get('restricted', 0)}</b><small>고객 공개 / 사내 / 발간 전</small></div></div>",
                unsafe_allow_html=True)
    st.markdown("<div class='card' style='margin-top:10px'><h4>문서</h4><table class='tbl'><tr><th>문서</th><th>분류</th><th>종류</th><th>발간</th><th>종목</th><th>청크</th></tr>" + "".join(
        f"<tr><td><b>{esc(d['title'])}</b><div class='muted'>{esc(d['doc_id'])} · {esc(d['source'])}</div></td>"
        f"<td>{pill({'public': '고객 공개', 'internal': '사내', 'restricted': '발간 전'}[d['class']], {'public': 'green', 'internal': 'amber', 'restricted': 'red'}[d['class']])}</td>"
        f"<td>{esc(d['category'])}</td><td>{esc(d['date'])}</td><td class='muted'>{esc(', '.join(d['tickers'][:3]))}</td><td>{d['chunks']}</td></tr>" for d in lk["documents"])
        + "</table></div>", unsafe_allow_html=True)
