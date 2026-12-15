"""로그인 후 공통 틀 — 상단 고정 바(시세 전광판 · 브랜드 · 계정 메뉴)와 판권 푸터(맨 위로 버튼). 고객 앱과 임직원 콘솔이 함께 쓴다."""
from __future__ import annotations

import streamlit as st

from sp_client import logout, public, ss
from sp_kit import brand, esc, pill, show, ticker_html, totop


@st.cache_data(ttl=300, show_spinner=False)
def tape() -> list[dict]:
    """전광판 데이터(지수·종목 전일 종가). 공개 시장 정보라 세션과 무관하게 5분 캐시한다."""
    return (public("/public/overview", {}) or {}).get("tape", [])


def topbar(sub: str, me: dict) -> None:
    u = ss.user
    with st.container(key="topbar"):
        show(ticker_html(tape()))
        a, b, c = st.columns([2.2, 4, 1.6], vertical_alignment="center")
        show(brand(32, dark=True, sub=sub), a)
        with b, st.container(key="tb_tape"):
            show(f"<div class='hidden items-center justify-end gap-2 xl:flex'>{pill(me.get('class_label') or '', 'glass', 'fa-shield-halved')}"
                 f"{pill(me.get('today') or '', 'glass', 'r:fa-calendar')}</div>")
        with c, st.popover(f"{u['name']} · {me.get('role_label') or u.get('title') or ''}", icon=":material/account_circle:", width="stretch"):
            account_menu(me)


def footer(me: dict) -> None:
    """신문 판권란 모양의 푸터 — 긴 브리핑·콘솔 화면 끝에서 '1면으로'(맨 위로) 돌아간다."""
    day = f" · 기준일 {esc(me['today'])}" if me.get("today") else ""
    show(f"<div class='sp-colophon' role='contentinfo'><div class='sp-colophon-in'><div class='sp-colophon-l'>"
         f"<span class='sp-colophon-mast'>STOCKPICK Morning</span><span>한빛증권(가상) 고객 아침 브리핑{day}</span>"
         f"<span>모든 회사·인물·시세·뉴스는 교육용 가상 데이터이며 투자 권유가 아닙니다</span></div>{totop()}</div></div>")


def account_menu(me: dict) -> None:
    scopes = "".join(pill(s, "violet" if s in ("ops:admin", "audit:read", "notify:send") else "down", "fa-key")
                     for s in (me.get("scope") or ss.oauth["scope"].split()) if s != "openid")
    show(f"<div class='text-[1rem] font-extrabold text-ink'>{esc(ss.user['name'])}</div>"
         f"<div class='text-[.76rem] text-sub'>{esc(me.get('title') or me.get('role_label') or '')} · 열람 등급 {esc(me.get('class_label') or '-')}</div>"
         f"<div class='mt-3 text-[.68rem] font-bold uppercase tracking-widest text-muted'>허용 범위 (scope)</div><div class='mt-1.5 flex flex-wrap gap-1'>{scopes}</div>")
    if ss.oauth:
        with st.expander("로그인 경로 · PKCE · OIDC", icon=":material/route:"):
            show("".join(f"<div class='flex gap-2 py-1 text-[.78rem] leading-relaxed text-ink-2'><span class='font-mono font-bold text-gold-dark'>{i}</span>"
                         f"<div><b>{esc(k)}</b> — {esc(v)}</div></div>" for i, (k, v) in enumerate(ss.oauth["steps"], 1)))
    if st.button("로그아웃", key="logout", type="primary", width="stretch", icon=":material/logout:"):
        logout()
