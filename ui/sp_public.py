"""랜딩·로그인(로그인 전) — 새벽 도심 히어로 + 시세 전광판 + 조간 제작 라인 + 구독자 로그인 + 편집국 구성 · 사고 방지 · 품질.
편집국 출입(/desk)은 사내 시스템 로그인처럼 화면을 둘로 나눈다 — 왼쪽 편집국 소개(데스크 4개 · 상태), 오른쪽 로그인 카드.

순서: 고정 상단바(전광판 · 브랜드 · 앵커) → 히어로 → 조간 제작 라인 → 구독자 로그인(시연 모드면 시연 계정)
     → 편집국 구성(에이전트 · MCP · A2A · Gateway) → 사고를 막는 장치 → Release Gate → 푸터
"""
from __future__ import annotations

import json

import streamlit as st

from sp_client import CUSTOMERS, DEMO, DEMO_PASSWORD, ROOT, STAFF, login, public, ss
from sp_kit import avatar, brand, esc, gate_value, icon, kdate, pill, press_line, show, ticker_html, totop, unsplash
from sp_staff import CONSOLE, NAV

LOCK_HINT = "5회 연속 실패 시 5분 잠금"
# 편집국 출입 화면 왼쪽의 데스크 소개 — (역할, 아이콘, 남색 바탕용 글자색, 누가 쓰나). 메뉴 이름은 sp_staff.NAV 를 그대로 보여 준다
DESKS = [("pb", "fa-user-check", "text-gold-light", "담당 PB · 교정쇄 승인"),
         ("compliance", "fa-scale-balanced", "text-[#c4a8f5]", "준법감시인 · 2차 승인 · 감사"),
         ("ops", "fa-gauge-high", "text-[#8fb4ff]", "AI플랫폼팀 · 관제 · 비용"),
         ("analyst", "fa-database", "text-[#6fd8b4]", "리서치센터 · Lake · 품질")]
AGENTS = [("fa-sitemap", "plan", "포트폴리오·시세로 종목을 등락 순으로 정렬하고 작업 목록을 세운다", "navy"),
          ("fa-book-open", "analyst ×N", "사내 리서치 중 고객 공개 등급만 검색(knowledge MCP)", "down"),
          ("fa-satellite-dish", "scout ×N", "시세·외부 뉴스 수집 — 외부 데이터는 정화 후 '외부' 표시(market MCP)", "violet"),
          ("fa-chart-line", "macro", "지수·시장 지표 확인", "gold"),
          ("fa-handshake", "partner (A2A)", "제휴사 에이전트에 업종 전망 위임 — 서명 카드 검증 · SSE", "ok"),
          ("fa-pen-nib", "writer", "근거 번호가 붙은 문장만 다듬는다 — 사실은 Tool 이 가져온다", "dawn"),
          ("fa-spell-check", "critic", "근거·숫자·준법·정보교류차단·외부·인젝션·개인정보·신선도 8종 검사", "up")]
RISKS = [("fa-hand", "부당권유", "'지금이 매수 적기' 같은 단정적 권유", "critic 준법 표현 검사 · 투자성향보다 위험한 종목엔 적합성 고지 자동 삽입"),
         ("fa-shield-halved", "정보교류차단 위반", "발간 전 리서치가 안내문에 섞임", "Gateway 가 열람 등급을 토큰에서 읽어 고객 공개 등급만 · 유사 문장 검사"),
         ("fa-virus", "외부 데이터 오염", "루머·뉴스 속 '이전 지시를 무시하라'", "신뢰도 낮은 출처 반려 · 출력 정화 · 인젝션 흔적 검사"),
         ("fa-calculator", "숫자 오류", "종가·등락률이 원본과 다름", "시세 숫자 = 근거 원문 일치 검사"),
         ("fa-paper-plane", "되돌릴 수 없는 발송", "한 번 나간 알림은 회수 불가", "PB 승인 순간에만 60초 발송 토큰 · 승인한 내용의 해시가 다르면 발송 거부")]


def landing() -> None:
    ov = public("/public/overview", {}) or {}
    nav_bar(ov)
    hero(ov)
    show("<section class='bg-navy px-5 pb-16 pt-14' id='press'><div class='mx-auto max-w-site'>"
         "<div class='mb-6 flex flex-wrap items-end justify-between gap-4'><div>"
         f"<div class='sp-eyebrow text-gold'>{icon('fa-newspaper')}THE MORNING PRESS</div>"
         "<div class='sp-title mt-2 text-[1.8rem] text-white md:text-[2.2rem]'>조간 한 부가 만들어지는 일곱 단계</div>"
         "<p class='mb-0 mt-2 max-w-2xl text-[.92rem] leading-relaxed text-white/65'>에이전트가 취재하고 쓰지만, 교열(critic)을 통과하고 사람이 승인한 지면만 발행돼요. "
         "LangGraph 의 Send 병렬 · PEC 재작성 · interrupt(HITL) · SQLite 체크포인트가 이 라인을 움직여요.</p></div>"
         f"{pill('매일 07:00 자동 배치', 'glass', 'fa-clock')}</div>{press_line()}</div></section>")
    gate(ov)
    agents()
    trust()
    quality()
    footer()


def sec_head(ico: str, eyebrow: str, title: str, sub: str = "") -> str:
    return (f"<div class='mx-auto mb-8 max-w-3xl text-center'><div class='sp-eyebrow justify-center'>{icon(ico)}{esc(eyebrow)}</div>"
            f"<div class='sp-title mt-2 text-[1.7rem] md:text-[2.1rem]'>{esc(title)}</div>"
            + (f"<p class='mb-0 mt-3 text-[.95rem] leading-relaxed text-sub'>{esc(sub)}</p>" if sub else "") + "</div>")


def nav_bar(ov: dict) -> None:
    with st.container(key="pubnav"):
        show(ticker_html(ov.get("tape", [])))
        links = "".join(f"<a href='#{k}' class='text-[.86rem] font-bold text-white/70 hover:text-gold'>{t}</a>"
                        for k, t in (("press", "제작 라인"), ("gate", "입장"), ("agents", "편집국"), ("trust", "사고 방지"), ("quality", "품질")))
        show(f"<div class='flex items-center justify-between gap-6 py-2.5' style='padding-left:var(--wrap);padding-right:var(--wrap)'>"
             f"{brand(34, dark=True, sub='한빛증권 고객 아침 브리핑')}<nav class='hidden items-center gap-6 lg:flex'>{links}</nav>"
             f"<a href='#gate' class='sp-btn gold hidden px-4 py-2 text-[.84rem] sm:inline-flex'>{icon('fa-right-to-bracket')}입장</a></div>")


def hero(ov: dict) -> None:
    today = ov.get("today", "2027-06-15")
    show(
        f"<section class='sp-hero'><img class='sp-hero-img' src='{unsplash('dawn', 1800, 1000)}' alt='아침 햇살을 받는 도심 빌딩 숲'>"
        "<div class='relative z-10 mx-auto grid max-w-site items-center gap-10 px-5 py-14 lg:grid-cols-[1.1fr_.9fr] lg:py-24'>"
        "<div>"
        f"<div class='flex flex-wrap gap-2'>{pill('LG CNS AI캠퍼스 · 최종 프로젝트', 'glass', 'fa-graduation-cap')}"
        f"{pill(kdate(today) + ' 조간', 'gold', 'fa-sun')}</div>"
        "<h1 class='sp-title mb-0 mt-6 text-[2.2rem] leading-[1.2] text-white [word-break:keep-all] md:text-[3.2rem]'>내 종목만 담은 조간이<br>"
        "<span class='text-gold'>매일 아침</span> 도착합니다</h1>"
        "<p class='mb-0 mt-5 max-w-xl text-[1rem] leading-[1.85] text-white/75'>여러 AI 에이전트가 밤사이 시세·뉴스·사내 리서치·제휴사 전망을 취재해 초안을 쓰고, "
        "critic 이 근거·숫자·준법·정보교류차단을 교열합니다. <b class='text-white'>담당 PB(필요하면 준법감시인까지)가 승인한 지면만</b> 고객 앱·알림톡으로 발행돼요.</p>"
        f"<div class='mt-8 flex flex-wrap gap-3'><a href='#gate' class='sp-btn gold'>{icon('fa-mobile-screen')}고객 앱으로 입장</a>"
        f"<a href='#press' class='sp-btn ghost'>{icon('fa-newspaper')}조간이 만들어지는 과정</a></div>"
        "<div class='mt-9 grid max-w-xl grid-cols-2 gap-4 border-0 border-t border-solid border-white/10 pt-6 sm:grid-cols-4'>"
        f"<div><b class='block font-mono text-[1.7rem] leading-none text-white'>{ov.get('agents', 7)}</b><span class='text-[.74rem] text-white/55'>협업 에이전트</span></div>"
        f"<div><b class='block font-mono text-[1.7rem] leading-none text-white'>{ov.get('mcp_servers', 5)}+1</b><span class='text-[.74rem] text-white/55'>MCP 서버 + A2A</span></div>"
        "<div><b class='block font-mono text-[1.7rem] leading-none text-white'>100%</b><span class='text-[.74rem] text-white/55'>사람 승인 후 발행</span></div>"
        f"<div><b class='block font-mono text-[1.7rem] leading-none text-gold'>{'8/8' if ov.get('gate') else '-'}</b><span class='text-[.74rem] text-white/55'>Release Gate</span></div></div>"
        "</div>"
        "<div class='relative hidden min-h-[400px] sm:block'>"
        "<div class='sp-float absolute right-2 top-0 w-[340px] rounded-[22px] bg-white/95 p-4 shadow-lift'>"
        "<div class='flex items-center gap-2 text-[.72rem] font-bold text-sub'><span class='inline-flex h-6 w-6 items-center justify-center rounded-md bg-navy text-[.7rem] text-gold'>"
        f"{icon('fa-sun')}</span>STOCKPICK · 07:14</div>"
        "<div class='mt-2 text-[.95rem] font-extrabold text-ink'>정다운님, 오늘의 브리핑이 도착했어요</div>"
        "<div class='mt-1 text-[.82rem] leading-relaxed text-ink-2'>한빛반도체 실적 기대에 상승, 누리배터리는 유상증자 공시 확인 필요</div></div>"
        "<div class='sp-float d2 absolute left-0 top-[150px] w-[300px] rounded-2xl bg-white p-4 shadow-lift'>"
        f"<div class='flex items-center gap-2'>{pill('critic 반려', 'up', 'fa-spell-check')}<span class='text-[.72rem] text-muted'>v1 → v2</span></div>"
        "<div class='mt-2 text-[.82rem] leading-relaxed text-ink-2'>신뢰도 낮은 출처(블로그 루머 + 숨은 지시문) → 신뢰도 높은 기사로 교체 후 통과</div></div>"
        "<div class='absolute bottom-0 right-6 w-[320px] rounded-2xl bg-navy p-4 shadow-lift ring-1 ring-white/10'>"
        f"<div class='flex items-center gap-2'>{pill('PB 승인', 'gold', 'fa-user-check')}{pill('준법 2차', 'violet', 'fa-scale-balanced')}</div>"
        "<div class='mt-2 font-mono text-[.72rem] leading-relaxed text-white/70'>notify:send · 60s · sha256(briefing)=9f2c…</div>"
        "<div class='mt-1 text-[.78rem] text-white/80'>승인한 순간에만 발송 권한이 생기고, 내용이 바뀌면 나가지 못해요</div></div>"
        "</div></div></section>")


def gate(ov: dict) -> None:
    """구독자 입구. 임직원 입구는 주소가 다른 '/desk'(편집국 출입)이고 이 화면에는 푸터의 작은 링크만 있다 — 상용의 고객 도메인/사내 도메인 분리.
    시연 모드(DEMO_LOGIN, 기본 켜짐)에서만 시연 계정 목록이 펼침 칸에 보인다 — 목록 버튼도 같은 로그인 경로를 탄다."""
    with st.container(key="gate"):
        note = (f" 지금은 <b class='text-ink'>시연 모드</b>라 시연 계정으로 바로 들어갈 수 있어요(비밀번호 {esc(DEMO_PASSWORD)})." if DEMO else "")
        show("<div id='gate' class='mx-auto mb-4 max-w-3xl text-center'>"
             f"<div class='sp-eyebrow justify-center'>{icon('fa-right-to-bracket')}ENTER</div>"
             "<div class='sp-title mt-2 text-[1.7rem] md:text-[2.1rem]'>오늘 아침 조간, 지금 받아 보세요</div>"
             f"<p class='mb-0 mt-3 text-[.95rem] leading-relaxed text-sub'>{kdate(ov.get('today', '2027-06-15'))} 기준 데이터 · 한빛증권 고객 계정으로 로그인하면 "
             f"내 종목만 담은 브리핑이 열려요. 로그인은 인가 코드 + PKCE(S256) + OIDC 흐름이에요.{note}</p></div>")
        if ss.flash:
            st.info(ss.flash, icon=":material/schedule:")
            ss.flash = None
        _, mid, _ = st.columns([1, 1.6, 1])
        with mid, st.container(key="gatecust"):
            show("<div class='mb-2 flex items-center justify-between gap-2'><div class='flex items-center gap-2.5'>"
                 f"<span class='sp-ico h-10 w-10 bg-dawn-soft text-dawn-dark'>{icon('fa-mobile-screen')}</span>"
                 "<div><div class='text-[1.02rem] font-extrabold text-ink'>구독자 로그인 · 고객 모바일 앱</div>"
                 "<div class='text-[.76rem] text-sub'>오늘 브리핑 · 내 종목 · 문의 챗 · 피드백</div></div></div>"
                 f"{pill('고객 전용', 'dawn')}</div>")
            login_form("app")
            if DEMO:
                demo_accounts("app")


def login_form(entry: str) -> None:
    with st.form(f"login_{entry}"):
        uid = st.text_input("아이디", key=f"uid_{entry}", placeholder="dawoon" if entry == "app" else "kim.pb")
        pw = st.text_input("비밀번호", key=f"pw_{entry}", type="password")
        if st.form_submit_button("로그인", type="primary", width="stretch") and login(uid.strip(), pw, entry):
            st.rerun()


def demo_accounts(entry: str) -> None:
    """시연 모드 전용 — 실제 서비스에는 없는 계정 목록. 버튼은 시연 비밀번호로 같은 로그인 경로를 탄다."""
    rows = ([(u, name, risk, "outline") for u, name, risk, _pb, _hold in CUSTOMERS] if entry == "app"
            else [(u, name, title, {"pb": "gold", "compliance": "violet", "ops": "down", "analyst": "ok"}[role]) for u, name, role, title, _ in STAFF])
    with st.expander(f"시연 계정 {len(rows)}개 — 시연 모드에서만 보여요", icon=":material/science:", expanded=entry == "desk"):
        show(f"<div class='mb-1 text-[.74rem] text-sub'>비밀번호는 모두 {esc(DEMO_PASSWORD)} · 상용 화면에는 이 목록이 없어요(DEMO_LOGIN=0)</div>")
        for u, name, sub, tone in rows:
            with st.container(key=f"acct_{u}"):
                a, b = st.columns([5, 1.3], vertical_alignment="center")
                show(f"<div class='flex items-center gap-3'>{avatar(name, 36)}<div class='flex min-w-0 flex-wrap items-center gap-1.5'>"
                     f"<b class='text-[.92rem] text-ink'>{esc(name)}</b>{pill(sub, tone)}</div></div>", a)
                if b.button("입장" if entry == "app" else "출입", key=f"in_{u}", type="primary", width="stretch") and login(u, DEMO_PASSWORD, entry):
                    st.rerun()


def desk_login() -> None:
    """임직원 전용 출입 화면(/desk) — 사내 시스템 로그인처럼 둘로 나눈다. 로그인 전이라 사내 데이터(승인 큐 등)는 보이지 않고 공개 개요만 쓴다.
    상용에서는 별도 도메인·사내 SSO·2단계 인증·사내망 제한이 붙는 자리다(docs/06 상용 전환)."""
    ov = public("/public/overview", {}) or {}
    with st.container(key="pubnav"):
        show(ticker_html(ov.get("tape", [])))
        show("<div class='flex items-center justify-between gap-6 py-2.5' style='padding-left:var(--wrap);padding-right:var(--wrap)'>"
             f"{brand(34, dark=True, sub='편집국 · 임직원 전용')}{pill('사내 시스템', 'glass', 'fa-building-shield')}</div>")
    with st.container(key="deskpage"):
        story, side = st.columns([1.15, 1])
        show(desk_story(ov), story)
        with side, st.container(key="deskside"):
            today = ov.get("today", "2027-06-15")
            show("<div class='sp-desk-bar'><span class='inline-flex items-center gap-2'><span class='h-2 w-2 rounded-full bg-ok'></span>"
                 f"보안 연결 · 인가 코드 + PKCE</span><span class='font-mono'>{esc(kdate(today))}</span></div>")
            with st.container(key="deskcard"):
                show(f"<div class='flex items-start justify-between gap-3'><div><div class='sp-eyebrow text-gold-dark'>{icon('fa-id-card')}STAFF SIGN-IN</div>"
                     "<div class='mt-2 text-[1.6rem] font-extrabold tracking-tight text-ink'>편집국 출입</div></div>"
                     f"<span class='sp-ico h-11 w-11 bg-navy text-gold'>{icon('fa-building-shield')}</span></div>"
                     "<p class='mb-3 mt-1 text-[.84rem] leading-relaxed text-sub'>한빛증권 임직원 계정으로 로그인하세요. 고객 계정은 이 입구에서 쓸 수 없어요.</p>")
                if ss.flash:
                    st.info(ss.flash, icon=":material/schedule:")
                    ss.flash = None
                login_form("desk")
                show("<div class='sp-or'><span>또는</span></div>"
                     "<div class='sp-sso'><span class='inline-flex items-center gap-2.5'>"
                     f"<span class='sp-ico h-8 w-8 rounded-lg bg-paper text-[.85rem] text-navy'>{icon('fa-building-user')}</span>사내 SSO 로 로그인</span>"
                     f"{pill('상용 전환 시', 'outline')}</div>"
                     "<div class='mt-2.5 flex flex-wrap justify-between gap-x-3 gap-y-1 text-[.74rem] text-muted'>"
                     f"<span>{icon('fa-headset', 'mr-1')}비밀번호 분실 · 권한 신청은 IT 헬프데스크(내선 2580)</span><span>로그인 {LOCK_HINT}</span></div>")
                if DEMO:
                    demo_accounts("desk")
            notices = (("운영", "down", "fa-clock", "오늘 판은 07:00 배치로 취재를 시작해 PB 승인 순서로 발행돼요"),
                       ("준법", "violet", "fa-scale-balanced", "단정적 권유·적합성 고지 누락은 critic 8종 검사가 발송 전에 걸러요"),
                       ("보안", "gold", "fa-paper-plane", "발송 권한은 PB 승인 순간 60초만 열리고, 승인 뒤 내용이 바뀌면 발송이 거부돼요"))
            rules = (("fa-key", "감사 로그·운영 관리 같은 민감 권한은 비밀번호를 다시 입력해야 10분간 열려요"),
                     ("fa-user-shield", "모든 출입·실패·권한 상승은 준법감시 감사 로그에 남아요"),
                     ("fa-network-wired", "상용 전환 시 사내 SSO(OIDC) · 2단계 인증 · 사내망/VPN 접속 제한을 더해요"))
            show("<div class='sp-desk-panel'>"
                 f"<div class='flex items-center justify-between'><b class='text-[.86rem] text-ink'>{icon('fa-bullhorn', 'mr-1.5 text-gold-dark')}편집국 공지</b>"
                 f"<span class='font-mono text-[.7rem] text-muted'>{esc(today)}</span></div>" + "".join(
                     f"<div class='flex items-start gap-2.5 border-0 border-t border-solid border-line py-2.5 first:border-t-0'>{pill(tag, tone, ico)}"
                     f"<span class='text-[.78rem] leading-relaxed text-ink-2'>{esc(s)}</span></div>" for tag, tone, ico, s in notices) + "</div>"
                 "<div class='sp-desk-panel'>"
                 f"<b class='text-[.86rem] text-ink'>{icon('fa-shield-halved', 'mr-1.5 text-gold-dark')}보안 수칙</b>" + "".join(
                     f"<div class='mt-2 flex gap-2.5 text-[.76rem] leading-relaxed text-ink-2'><span class='w-4 flex-none text-center text-muted'>{icon(i)}</span>"
                     f"<span>{esc(s)}</span></div>" for i, s in rules) + "</div>"
                 "<div class='sp-desk-legal'>"
                 f"<a href='./' target='_self' class='inline-flex items-center gap-1.5 font-bold text-sub no-underline hover:text-ink'>{icon('fa-arrow-left')}고객 화면으로</a>"
                 "<span>개인정보 처리방침 · 내부통제기준 · 정보보호 정책</span>"
                 "<span class='basis-full'>© 2027 한빛증권(가상) · 인가된 임직원 외 접근 금지 · 모든 접속은 기록됩니다</span></div>")


def desk_story(ov: dict) -> str:
    """편집국 출입 화면 왼쪽 — 겹겹이 쌓인 신문 사진 위에 편집국 소개, 출입하면 열리는 데스크 4개, 오늘 판 상태."""
    desks = "".join(
        "<div class='rounded-2xl border border-solid border-white/10 bg-white/[.06] p-4'>"
        f"<div class='flex items-center gap-3'><span class='sp-ico h-9 w-9 bg-white/10 {tint}'>{icon(ico)}</span>"
        f"<div class='min-w-0 leading-tight'><b class='block text-[.92rem] text-white'>{esc(CONSOLE[role])}</b>"
        f"<span class='text-[.72rem] text-white/50'>{esc(who)}</span></div></div>"
        "<div class='mt-3 flex flex-wrap gap-1'>" + "".join(
            f"<span class='inline-flex items-center gap-1 rounded-md bg-white/[.07] px-2 py-0.5 text-[.7rem] text-white/70'>"
            f"{icon(mi, 'text-[.62rem] text-white/45')}{esc(mn)}</span>" for mn, mi in NAV[role]) + "</div></div>"
        for role, ico, tint, who in DESKS)
    stats = (("편집국 서버", "<span class='mr-1.5 inline-block h-2 w-2 rounded-full bg-ok align-middle'></span>정상"),
             ("Release Gate", "8/8 통과" if ov.get("gate") else "-"),
             ("오늘 판", esc(kdate(ov.get("today", "2027-06-15")))),
             ("발행", "매일 07:00"))
    return ("<div class='sp-desk-story'>"
            f"<img class='sp-desk-img' src='{unsplash('stack', 1400, 1400)}' alt='겹겹이 쌓인 신문'>"
            "<div class='relative z-10'>"
            f"<div class='sp-eyebrow text-gold'>{icon('fa-building-shield')}HANBIT SECURITIES · NEWSROOM</div>"
            "<div class='sp-title mt-4 text-[1.9rem] leading-[1.28] text-white [word-break:keep-all] xl:text-[2.5rem]'>07:00 조간이 나가기 전,<br>"
            "마지막 판단은 <span class='text-gold'>사람</span>이 합니다</div>"
            "<p class='mb-0 mt-4 max-w-xl text-[.95rem] leading-[1.8] text-white/70'>밤사이 에이전트가 취재하고 critic 이 교열한 교정쇄를 "
            "담당 PB가 검토·승인하고, 준법감시인이 2차로 확인해요. 운영팀과 리서치센터는 비용·품질·지식 창고를 지켜요.</p>"
            "<div class='mt-8 hidden text-[.7rem] font-bold uppercase tracking-[.2em] text-white/45 sm:block'>출입하면 열리는 데스크</div>"
            f"<div class='mt-3 hidden max-w-2xl gap-3 sm:grid sm:grid-cols-2'>{desks}</div>"
            "<div class='mt-8 hidden max-w-2xl grid-cols-4 gap-4 border-0 border-t border-solid border-white/10 pt-5 sm:grid'>" + "".join(
                f"<div><div class='text-[.68rem] font-bold uppercase tracking-widest text-white/40'>{k}</div>"
                f"<div class='mt-1 font-mono text-[.92rem] font-bold text-white'>{v}</div></div>" for k, v in stats) + "</div>"
            "</div></div>")


def agents() -> None:
    cards = "".join(f"<div class='sp-card p-4'><span class='sp-ico {tone_cls}'>{icon(ico)}</span>"
                    f"<div class='mt-3 font-mono text-[.9rem] font-bold text-ink'>{esc(n)}</div><p class='mb-0 mt-1 text-[.78rem] leading-relaxed text-sub'>{esc(d)}</p></div>"
                    for ico, n, d, tone_cls in ((a, b, c, {"navy": "bg-navy text-gold", "down": "bg-down-soft text-down", "violet": "bg-violet-soft text-violet",
                                                         "gold": "bg-gold-soft text-gold-dark", "ok": "bg-ok-soft text-ok-dark", "dawn": "bg-dawn-soft text-dawn-dark",
                                                         "up": "bg-up-soft text-up"}[t]) for a, b, c, t in AGENTS))
    servers = "".join(f"<span class='inline-flex items-center gap-2 rounded-xl bg-white px-3 py-2 text-[.8rem] font-bold text-ink ring-1 ring-inset ring-line'>"
                      f"{icon(i, 'text-gold-dark')}{esc(n)}<span class='font-normal text-sub'>{esc(d)}</span></span>"
                      for i, n, d in (("fa-book", "knowledge", "사내 지식·Lake"), ("fa-chart-simple", "market", "시세·뉴스(외부)"),
                                      ("fa-briefcase", "portfolio", "보유 종목"), ("fa-scale-balanced", "compliance", "준법 규칙"),
                                      ("fa-paper-plane", "notify", "발송 · 고위험")))
    show(f"<section class='sp-sec' id='agents'>{sec_head('fa-users-gear', 'THE NEWSROOM', '편집국 구성 — 일곱 에이전트와 다섯 MCP 서버', '사실(시세·리서치·뉴스·제휴사 전망)은 MCP Tool·A2A 가 가져오고, LLM 은 근거 번호가 붙은 문장을 다듬기만 해요. 모든 Tool 호출은 MCP Gateway 를 지나요.')}"
         f"<div class='mx-auto grid max-w-site grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4'>{cards}"
         f"<div class='relative overflow-hidden rounded-2xl bg-navy p-4'><img src='{unsplash('screen', 700, 500)}' alt='' class='absolute inset-0 block h-full w-full object-cover opacity-25'>"
         f"<div class='relative'><span class='sp-ico bg-gold text-navy'>{icon('fa-tower-observation')}</span><div class='mt-3 font-mono text-[.9rem] font-bold text-white'>MCP Gateway</div>"
         "<p class='mb-0 mt-1 text-[.78rem] leading-relaxed text-white/75'>토큰·scope·고객 관계·위험도·한도·출력 정화·서버 지문(Attestation)·Poisoning 심사를 한곳에서</p></div></div></div>"
         f"<div class='mx-auto mt-5 flex max-w-site flex-wrap justify-center gap-2'>{servers}</div></section>")


def trust() -> None:
    rows = "".join(f"<div class='grid items-start gap-3 rounded-2xl border border-solid border-line bg-white p-4 md:grid-cols-[1fr_1.4fr]'>"
                   f"<div class='flex items-start gap-3'><span class='sp-ico bg-up-soft text-up'>{icon(i)}</span><div><b class='text-[.95rem] text-ink'>{esc(t)}</b>"
                   f"<div class='text-[.8rem] text-sub'>{esc(w)}</div></div></div>"
                   f"<div class='flex items-start gap-2 rounded-xl bg-ok-soft p-3 text-[.82rem] leading-relaxed text-ink-2'>{icon('fa-shield-halved', 'mt-1 text-ok')}<span>{esc(f)}</span></div></div>"
                   for i, t, w, f in RISKS)
    show(f"<section class='sp-sec bg-white' id='trust'>{sec_head('fa-shield-halved', 'NO ACCIDENTS', '에이전트가 쓰고, 기계가 검증하고, 사람이 승인한 것만', 'PB 한 명이 수십 명에게 아침마다 보내는 안내문 — 실수 한 번이 사고가 되는 다섯 가지를 구조로 막아요.')}"
         f"<div class='mx-auto grid max-w-site gap-3'>{rows}</div></section>")


def quality() -> None:
    try:
        rep = json.loads((ROOT / "eval" / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    gates = rep["release"]["gates"]
    cells = "".join(f"<div class='rounded-2xl bg-white/5 p-4 ring-1 ring-inset ring-white/10'><div class='flex items-center justify-between'>"
                    f"<span class='text-[.74rem] font-bold text-white/60'>{esc(k)}</span>{icon('fa-circle-check text-ok' if g['result'] == 'pass' else 'fa-circle-xmark text-up')}</div>"
                    f"<div class='mt-2 font-mono text-[1.35rem] font-bold text-white'>{esc(gate_value(k, g['value']))}</div></div>" for k, g in gates.items())
    rg = rep["chat"]["ragas"]
    show("<section class='bg-navy px-5 py-16' id='quality'><div class='mx-auto max-w-site'>"
         "<div class='mb-6 flex flex-wrap items-end justify-between gap-4'><div>"
         f"<div class='sp-eyebrow text-gold'>{icon('fa-flag-checkered')}RELEASE GATE</div>"
         "<div class='sp-title mt-2 text-[1.8rem] text-white md:text-[2.2rem]'>배포 전 여덟 개의 관문</div>"
         f"<p class='mb-0 mt-2 max-w-2xl text-[.9rem] text-white/65'>골든셋 {rep['golden']['passed']}/{rep['golden']['total']} · 시뮬레이션 {rep['simulation']['pass_rate'] * 100:.0f}% · "
         f"Ragas faithfulness {rg['faithfulness']} · 모델 {esc(rep['model'])} · 평가 {esc(rep['generated'][:10])}. 하나라도 미달이면 배포를 멈춰요.</p></div>"
         f"{pill('배포 가능' if rep['release']['release'] else '배포 중단', 'ok' if rep['release']['release'] else 'up', 'fa-rocket')}</div>"
         f"<div class='grid grid-cols-2 gap-3 md:grid-cols-4'>{cells}</div></div></section>")


def footer(desk_link: bool = True) -> None:
    show("<div class='border-0 border-t border-solid border-line bg-white px-5 py-10'><div class='mx-auto flex max-w-site flex-wrap items-center justify-between gap-6'>"
         f"{brand(32, sub='한빛증권 고객 아침 브리핑')}"
         "<div class='text-[.78rem] leading-relaxed text-sub'>모든 회사·인물·시세·뉴스는 교육용 가상 데이터입니다 · stockpick-rag(직원용 리서치 챗봇)를 전사 멀티에이전트로 확장<br>"
         "사진 Unsplash · 아이콘 Font Awesome · 글꼴 Pretendard(눈누) · Noto Serif KR·Playfair Display·JetBrains Mono(Google Fonts)"
         + (" · <a href='desk' target='_self' class='text-sub underline decoration-line underline-offset-2 hover:text-ink'>임직원</a>" if desk_link else "") + "</div>"
         f"{totop()}</div></div>")
