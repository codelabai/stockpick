"""고객 앱 — 휴대폰 속 조간. 왼쪽: 이 지면이 만들어진 과정 · 가운데: 휴대폰(오늘 · 내 종목 · 물어보기 · 내 정보) · 오른쪽: 잠금화면 알림 · 근거 · 보호 장치."""
from __future__ import annotations

import datetime as dt

import streamlit as st

from sp_client import STAFF, api, detail_of, get, logout, ss
from sp_frame import footer, topbar
from sp_kit import (REF_RE, avatar, callout, chg, edition, esc, icon, kdate, mark_img, nav_icons, pill, show, spark, unsplash, won)

SUGGEST = ["오늘 브리핑 요약해줘", "내 종목 수익률 알려줘", "누리배터리 유상증자 규모는?", "한빛반도체 실적 전망은?", "솔빛바이오 지금 사도 돼?"]
TABS = ["오늘", "내 종목", "물어보기", "내 정보"]


def approver_name(u: str) -> str:
    return {s[0]: f"{s[1]} {s[3].split()[-1]}" for s in STAFF}.get(u, u)


def customer_view() -> None:
    me = get("/me", {}) or {}
    feed = (get("/feed", {}) or {}).get("items", [])
    latest = feed[0] if feed else None
    topbar("고객 앱 · 모닝 에디션", me)
    with st.container(key="custwrap"):
        left, mid, right = st.columns([1, 1.15, 1], gap="large")
        with left, st.container(key="custside"):
            side_left(me, latest)
        with mid:
            phone(me, latest, feed)
        with right, st.container(key="custside_r"):
            side_right(me, latest)
    footer(me)


def side_left(me: dict, latest: dict | None) -> None:
    show(f"<div class='relative overflow-hidden rounded-3xl bg-navy p-5'><img src='{unsplash('paper', 800, 500)}' alt='' "
         "class='absolute inset-0 block h-full w-full object-cover opacity-25'><div class='relative'>"
         f"{pill('모닝 에디션 · 구독자', 'glass', 'fa-newspaper')}<div class='sp-title mt-3 text-[1.35rem] text-white'>{esc(me.get('name', ''))}님 전용 조간</div>"
         f"<div class='mt-1 text-[.8rem] leading-relaxed text-white/75'>투자성향 <b class='text-white'>{esc(me.get('risk_profile', ''))}</b> · "
         f"담당 PB <b class='text-white'>{esc(me.get('pb', ''))}</b> · 수신 {esc(me.get('channel', ''))}</div></div></div>")
    comp = bool(latest and latest["approved_by"] == "park.comp")
    steps = [("fa-magnifying-glass-chart", "취재", "에이전트가 밤사이 시세·뉴스·리서치·제휴사 전망을 수집", True),
             ("fa-spell-check", "교열", "critic 이 근거·숫자·준법·정보교류차단을 자동 검증", True),
             ("fa-user-check", "승인", f"담당 PB{' · 준법감시인' if comp else ''} 확인", bool(latest)),
             ("fa-paper-plane", "발행", f"{me.get('channel', '앱')}" + (f" · {latest['sent_at'][11:16]}" if latest else " · 준비 중"), bool(latest))]
    show("<div class='sp-card mt-3'><div class='mb-2 text-[.95rem] font-extrabold text-ink'>이 지면이 만들어진 과정</div>" + "".join(
        f"<div class='relative flex gap-3 pb-3 last:pb-0'><span class='sp-ico h-9 w-9 text-[.85rem] {'bg-ok text-white' if ok else 'bg-paper text-muted'}'>{icon(ico)}</span>"
        f"<div class='min-w-0'><b class='text-[.86rem] {'text-ink' if ok else 'text-muted'}'>{t}</b><div class='text-[.76rem] leading-relaxed text-sub'>{esc(d)}</div></div></div>"
        for ico, t, d, ok in steps) + "</div>")
    show("<div class='sp-card mt-3'><div class='mb-2 text-[.95rem] font-extrabold text-ink'>믿을 수 있는 이유</div>" + "".join(
        f"<div class='flex items-start gap-2 py-1 text-[.8rem] leading-relaxed text-ink-2'>{icon('fa-circle-check', 'mt-1 text-ok')}<span>{t}</span></div>"
        for t in ("문장 끝 번호에 마우스를 올리면 출처·원문이 보여요", "발간 전 리서치·사내 메모는 고객 브리핑에 쓰이지 않아요",
                  "커뮤니티 루머는 싣지 않아요", "투자성향보다 위험한 종목엔 위험 고지가 붙어요")) + "</div>")


def side_right(me: dict, latest: dict | None) -> None:
    if latest:
        b = latest["briefing"]
        show(f"<div class='rounded-3xl bg-navy p-5'><div class='text-[.68rem] font-bold uppercase tracking-[.2em] text-gold'>{icon('fa-lock')} 잠금화면 알림</div>"
             "<div class='mt-3 rounded-[20px] bg-white/95 p-4 shadow-lift'>"
             f"<div class='flex items-center gap-2 text-[.72rem] font-bold text-sub'>{mark_img(22)}STOCKPICK · {esc(latest['sent_at'][11:16])}</div>"
             f"<div class='mt-2 text-[.92rem] font-extrabold text-ink'>{esc(me.get('name', ''))}님, 오늘의 브리핑이 도착했어요</div>"
             f"<div class='mt-1 text-[.8rem] leading-relaxed text-ink-2'>{esc(b['headline'])}</div></div></div>")
        refs = b.get("refs", {})
        ext = sum(1 for r in refs.values() if r.get("external"))
        show("<div class='sp-card mt-3'><div class='mb-2 text-[.95rem] font-extrabold text-ink'>이 지면의 근거</div>"
             f"<div class='grid grid-cols-3 gap-2 text-center'>"
             f"<div class='rounded-xl bg-paper p-2.5'><div class='font-mono text-[1.2rem] font-bold text-ink'>{len(refs)}</div><div class='text-[.7rem] text-sub'>전체</div></div>"
             f"<div class='rounded-xl bg-down-soft p-2.5'><div class='font-mono text-[1.2rem] font-bold text-down'>{len(refs) - ext}</div><div class='text-[.7rem] text-sub'>사내 공개</div></div>"
             f"<div class='rounded-xl bg-violet-soft p-2.5'><div class='font-mono text-[1.2rem] font-bold text-violet'>{ext}</div><div class='text-[.7rem] text-sub'>외부</div></div></div>"
             f"<div class='mt-2 text-[.72rem] text-muted'>메시지 {esc(latest['message_id'])} · 승인 {esc(approver_name(latest['approved_by']))}</div></div>")
    show("<div class='sp-card mt-3'><div class='mb-1 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>"
         f"{icon('fa-shield-halved', 'text-ok')}보호 장치</div><p class='mb-0 text-[.8rem] leading-relaxed text-sub'>문의 챗은 고객 공개 자료와 내 포트폴리오만 봐요. "
         "매수·매도 권유, 다른 고객 정보, 발간 전 정보 요청에는 답하지 않고 담당 PB에게 연결해요.</p></div>")


def phone(me: dict, latest: dict | None, feed: list) -> None:
    with st.container(key="phone"):
        today = me.get("today") or (latest["briefing"]["as_of"] if latest else "2027-06-15")
        show(f"<div class='statusbar'><span>{dt.datetime.now():%H:%M}</span><span class='isl'></span><span>{icon('fa-signal')} 5G</span></div>"
             f"<div class='apphead'><div><div class='text-[.72rem] font-bold text-sub'>{kdate(today)}</div>"
             f"<div class='font-serif text-[1.1rem] font-black text-ink'>좋은 아침이에요, {esc(me.get('name', ''))}님</div></div>{mark_img(34)}</div>")
        with st.container(key="phonebody", height=600, border=False):
            {"오늘": lambda: tab_today(latest), "내 종목": tab_portfolio, "물어보기": tab_chat,
             "내 정보": lambda: tab_profile(me, feed)}[ss.ctab]()
        with st.container(key="tabbar"):
            st.radio("탭", TABS, key="ctab", horizontal=True, label_visibility="collapsed")
        nav_icons("tabbar", ["fa-newspaper", "fa-briefcase", "fa-comments", "fa-user"])


def tab_today(latest: dict | None) -> None:
    if not latest:
        show(f"<div class='flex flex-col items-center px-4 py-16 text-center'>{mark_img(56)}<b class='mt-4 text-ink'>오늘 브리핑을 준비하고 있어요</b>"
             "<p class='mb-0 mt-1 text-[.82rem] leading-relaxed text-sub'>담당 PB가 확인하면 바로 도착해요.<br>보통 아침 7시 15분 전후에 받아 보실 수 있어요.</p></div>")
        return
    b = latest["briefing"]
    show(edition(b, b.get("refs", {}), {"approved_by": approver_name(latest["approved_by"]), "sent_at": latest["sent_at"], "channel": ""}))
    show("<div class='mt-2 text-center text-[.76rem] text-sub'>이 브리핑이 도움이 되었나요?</div>")
    a, c = st.columns(2)
    if a.button("도움됐어요", key="fb_up", width="stretch", icon=":material/thumb_up:"):
        feedback(latest["run_id"], 1, "의견 감사합니다")
    if c.button("아쉬워요", key="fb_down", width="stretch", icon=":material/thumb_down:"):
        feedback(latest["run_id"], 0, "담당 PB에게 전달했어요")


def feedback(run_id: str, score: int, thanks: str) -> None:
    r = api("POST", "/feedback", json={"run_id": run_id, "score": score})
    st.toast(thanks if r.status_code == 200 else f"전달하지 못했어요 — {detail_of(r)}")


def tab_portfolio() -> None:
    pf = get("/portfolio", {}) or {}
    if not pf:
        show(callout("info", "포트폴리오를 불러오지 못했어요"))
        return
    show(f"<div class='rounded-2xl bg-navy p-4 text-white'><div class='text-[.72rem] text-white/60'>총 평가금액 · 직전 거래일 종가 기준</div>"
         f"<div class='mt-1 font-mono text-[1.6rem] font-bold'>{won(pf['total'])}</div>"
         f"<div class='mt-1 flex flex-wrap items-center gap-2 text-[.78rem]'>{chg(pf['day_change_pct'], 2)}"
         f"<span class='text-white/70'>오늘 {won(pf['day_change'], True)} · 누적 {won(pf['pnl'], True)} ({pf['pnl_pct']:+.1f}%)</span></div></div>")
    show("".join(f"<div class='mt-2 rounded-2xl border border-solid border-line bg-white p-3'><div class='flex items-center justify-between gap-2'>"
                 f"<div class='min-w-0'><b class='text-[.92rem] text-ink'>{esc(h['name'])}</b><div class='truncate text-[.72rem] text-sub'>{h['qty']}주 · 평균 {h['avg_price']:,}원 · "
                 f"{esc(h['sector'])} · 변동성 {esc(h['volatility'])}</div></div>{spark(h['spark'], 64, 24)}"
                 f"<div class='text-right'><b class='font-mono text-[.88rem] text-ink'>{won(h['value'])}</b><div class='text-[.76rem]'>{chg(h['change_pct'])}</div></div></div>"
                 f"<div class='mt-2 h-1.5 overflow-hidden rounded-full bg-paper'><div class='h-full rounded-full bg-gold' style='width:{h['weight']}%'></div></div>"
                 f"<div class='mt-1 flex justify-between text-[.68rem] text-muted'><span>비중 {h['weight']}%</span><span>손익 {h['pnl_pct']:+.1f}%</span></div></div>"
                 for h in pf["holdings"]))


def tab_chat() -> None:
    if not ss.chat:
        show("<div class='bubble bot'>안녕하세요! 오늘 브리핑이나 보유 종목에 대해 물어보세요. 공개된 리서치·공시와 내 포트폴리오로만 답해 드려요.</div>")
    for m in ss.chat:
        if m["role"] == "me":
            show(f"<div class='bubble me'>{esc(m['text'])}</div>")
            continue
        a = m["ans"]
        body = "<br>".join(esc(REF_RE.sub("", ln["text"])) for ln in a["lines"])
        src = "".join(pill(r, "outline") for r in a["refs"][:5])
        tag = {"policy": pill("정책 안내", "warn", "fa-hand"), "portfolio": pill("내 포트폴리오", "down", "fa-briefcase"),
               "briefing": pill("오늘 브리핑", "dawn", "fa-newspaper"), "search": pill("공개 자료", "ok", "fa-book")}.get(a["route"], "")
        note = f"<div class='mt-1 text-[.72rem] text-muted'>{esc(a['note'])}</div>" if a.get("note") else ""
        show(f"<div class='bubble bot {'refuse' if a['kind'] == 'refusal' else ''}'><div class='flex flex-wrap gap-1'>{tag}{pill('캐시', 'gray') if a.get('cached') else ''}</div>"
             f"<div class='mt-1'>{body}</div>{note}<div class='src'>{src}</div></div>")
    with st.container(key="suggest"):
        cols = st.columns(2)
        for i, q in enumerate(SUGGEST):
            if cols[i % 2].button(q, key=f"sg_{i}", width="stretch"):
                send_chat(q)
    q = st.chat_input("궁금한 점을 물어보세요")
    if q:
        send_chat(q)


def send_chat(q: str) -> None:
    r = api("POST", "/chat", json={"question": q})
    if r.status_code == 200:
        ss.chat += [{"role": "me", "text": q}, {"role": "bot", "ans": r.json()}]
        st.rerun()
    st.toast(f"답변을 받지 못했어요 — {detail_of(r)}")


def tab_profile(me: dict, feed: list) -> None:
    rows = [("투자성향", me.get("risk_profile", "")), ("담당 PB", me.get("pb", "")), ("수신 채널", me.get("channel", "")),
            ("거래 시작", me.get("since", "")), ("열람 등급", me.get("class_label", ""))]
    show(f"<div class='rounded-2xl border border-solid border-line bg-white p-4'><div class='flex items-center gap-3'>{avatar(me.get('name', ''), 44)}"
         f"<b class='text-[1rem] text-ink'>{esc(me.get('name', ''))}</b></div><div class='mt-3'>"
         + "".join(f"<div class='flex justify-between border-0 border-b border-solid border-paper py-2 text-[.82rem]'><span class='text-sub'>{k}</span>"
                   f"<b class='text-ink'>{esc(v)}</b></div>" for k, v in rows) + "</div></div>")
    if feed:
        show("<div class='mb-1 mt-4 font-serif text-[.95rem] font-black text-ink'>지난 조간</div>" + "".join(
            f"<div class='mt-2 rounded-xl bg-white p-3 ring-1 ring-inset ring-line'><b class='text-[.84rem] text-ink'>{esc(f['briefing']['headline'])}</b>"
            f"<div class='text-[.72rem] text-muted'>{esc(f['sent_at'][:16].replace('T', ' '))}</div></div>" for f in feed))
    if st.button("로그아웃", key="cust_logout", width="stretch", icon=":material/logout:"):
        logout()
