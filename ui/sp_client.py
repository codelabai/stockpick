"""화면 ↔ API 공용: 세션 상태, API 호출, OAuth 2.1 + PKCE + OIDC 클라이언트. (Day009·010 클라이언트, Day016 step-up)"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
API = os.getenv("API_URL", "http://127.0.0.1:8040")      # localhost 는 Windows 에서 IPv6 시도로 지연된다
AS_URL = os.getenv("AS_URL", "http://127.0.0.1:8041")
PARTNER_URL = os.getenv("PARTNER_URL", "http://127.0.0.1:8042")
REDIRECT_URI = "http://localhost:8501/callback"
# 로그인 창(클라이언트)이 둘이다 — 고객 앱·편집국 콘솔. 인가 서버가 역할과 창이 맞는지 확인한다(app/security/clients.py)
APP_CLIENT, DESK_CLIENT = "stockpick-app", "stockpick-desk"
ENTRY_CLIENT = {"app": APP_CLIENT, "desk": DESK_CLIENT}
# 시연 모드: 켜면 로그인 화면에 시연 계정 목록(원클릭)이 보인다. 상용 구조를 보려면 DEMO_LOGIN=0
DEMO = os.getenv("DEMO_LOGIN", "1") != "0"
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "demo1234")
RESOURCE = os.getenv("RESOURCE_URI", "https://stockpick.hanbit.local/api")
LOGIN_SCOPE = {"customer": "openid briefing:read chat:ask",
               "pb": "openid briefing:read briefing:review briefing:approve run:create chat:ask",
               "compliance": "openid briefing:read briefing:review compliance:approve",
               "ops": "openid briefing:read ops:read run:create",
               "analyst": "openid briefing:read lake:read ops:read"}
STEP_UP = {"ops": "ops:admin", "compliance": "audit:read"}

CUSTOMERS = [  # (아이디, 이름, 투자성향, 담당 PB, 보유 종목)
    ("dawoon", "정다운", "적극투자형", "PB 김모란", "한빛반도체 · 누리배터리 · 가람소프트"),
    ("nuri", "강누리", "안정추구형", "PB 김모란", "온새미로푸드 · 한결건설 · 솔빛바이오"),
    ("jaehee", "윤재희", "위험중립형", "PB 홍기흥", "다온모빌리티 · 한빛반도체"),
    ("haneul", "서하늘", "공격투자형", "PB 홍기흥", "누리배터리 · 솔빛바이오 · 한결건설"),
]
STAFF = [  # (아이디, 이름, 역할, 직함, 하는 일)
    ("kim.pb", "김모란", "pb", "강남PB센터 PB", "담당 고객 2명 브리핑 검토·승인"),
    ("hong.pb", "홍기흥", "pb", "강남PB센터 수석PB", "담당 고객 2명 브리핑 검토·승인"),
    ("park.comp", "박미금", "compliance", "준법감시인", "준법 2차 승인 · 감사 로그(step-up)"),
    ("choi.ops", "최강남", "ops", "AI플랫폼팀 운영", "실행 추적 · Gateway · A2A · 비용 · 품질"),
    ("lee.analyst", "이오리", "analyst", "리서치센터 애널리스트", "Knowledge Lake · 품질 지표"),
]

ss = st.session_state
DEFAULTS = {"token": None, "user": None, "oauth": None, "chat": [], "sel": None, "flash": None, "role_tab": "고객",
            "need_stepup": False, "ctab": "오늘", "scroll_top": False}


def init_state() -> None:
    """세션마다 기본값을 채운다. 이 모듈은 프로세스당 한 번만 import 되므로 import 시점이 아니라 매 실행마다 불러야 한다
    (그렇지 않으면 두 번째 브라우저 세션부터 session_state 키가 없다)."""
    for k, v in DEFAULTS.items():
        if k not in ss:
            ss[k] = list(v) if isinstance(v, list) else v


def api(method: str, path: str, **kw) -> httpx.Response:
    """Bearer 토큰을 붙여 API 를 부른다. 토큰이 만료돼 401 이 오면 세션을 비우고 로그인 화면으로 돌아간다."""
    headers = {"Authorization": f"Bearer {ss.token}"} if ss.token else {}
    r = httpx.request(method, f"{API}{path}", headers=headers, timeout=120, **kw)
    if r.status_code == 401 and ss.token:
        logout("로그인이 만료됐어요. 다시 들어와 주세요.")
    return r


def get(path: str, default=None):
    try:
        r = api("GET", path)
        return r.json() if r.status_code == 200 else default
    except (httpx.HTTPError, ValueError):
        return default


def public(path: str, default=None):
    try:
        return httpx.get(f"{API}{path}", timeout=5).json()
    except (httpx.HTTPError, ValueError):
        return default


def detail_of(r: httpx.Response) -> str:
    if r.status_code == 429:
        return f"요청이 너무 많아요. {r.headers.get('retry-after', '1')}초 뒤에 다시 시도하세요."
    try:
        d = r.json().get("detail")
    except ValueError:
        return r.text[:200]
    return str(d.get("error_description") or d.get("message") or d.get("error") or d) if isinstance(d, dict) else str(d)


def oauth_login(username: str, password: str, scope: str, client_id: str) -> dict:
    """인가 코드 + PKCE(S256) + state + nonce, id_token 서명·aud·nonce 검증. 단계를 기록해 화면에 보여 준다.

    데모 단순화: 운영에서는 브라우저가 인가 서버 로그인 페이지로 이동한다. Streamlit Cloud 는 외부 포트가 하나라 화면 서버가 사용자 에이전트를 겸한다.
    """
    import jwt as pyjwt

    from app.security.oidc import validate_id_token
    from app.security.pkce import make_challenge, make_verifier
    verifier, state, nonce = make_verifier(), secrets.token_urlsafe(12), secrets.token_urlsafe(12)
    challenge = make_challenge(verifier)
    steps = [("PKCE", f"verifier → challenge(S256) {challenge[:14]}…")]
    r = httpx.post(f"{AS_URL}/authorize", follow_redirects=False, timeout=10, data={
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT_URI, "code_challenge": challenge,
        "code_challenge_method": "S256", "state": state, "nonce": nonce, "scope": scope, "resource": RESOURCE,
        "username": username, "password": password})
    if r.status_code != 302:
        d = r.json().get("detail", {})
        raise PermissionError(d.get("error_description") or d.get("error") if isinstance(d, dict) else str(d))
    loc = httpx.URL(r.headers["location"])
    if loc.params.get("state") != state:
        raise PermissionError("state 불일치 — CSRF 가능성으로 중단")
    code = loc.params["code"]
    steps.append(("인가 코드", f"{code[:10]}… (1회용 · 60초)"))
    r = httpx.post(f"{AS_URL}/token", timeout=10, data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI,
                                                        "client_id": client_id, "code_verifier": verifier, "resource": RESOURCE})
    if r.status_code != 200:
        raise PermissionError(f"토큰 교환 실패: {r.json().get('detail')}")
    data = r.json()
    access = pyjwt.decode(data["access_token"], options={"verify_signature": False})
    steps.append(("access_token", f"RS256 · aud={access['aud']} · role={access.get('role')}"))
    jwks = httpx.get(f"{AS_URL}/jwks.json", timeout=10).json()
    idc = validate_id_token(data["id_token"], jwks, access["iss"], client_id, nonce)
    steps.append(("id_token", f"서명·iss·aud·exp·nonce 검증 → {idc['name']}"))
    return {"token": data["access_token"], "steps": steps, "scope": data["scope"],
            "user": {"username": idc["sub"], "name": idc["name"], "role": access.get("role"), "customer_id": access.get("customer_id", ""),
                     "title": access.get("title", "")}}


def _enter(res: dict) -> None:
    for k in ("chat", "sel", "flash"):
        ss[k] = [] if k == "chat" else None
    ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}
    ss.scroll_top = True


def login(username: str, password: str, entry: str) -> bool:
    """로그인: 그 창(고객 앱·편집국 콘솔)의 클라이언트로 scope 를 비워 인가받으면 인가 서버가 역할별 기본 로그인 scope 를 준다
    (화면이 인가 서버 내부의 사용자 표를 읽지 않는다). 시연 계정 버튼도 이 경로를 그대로 탄다."""
    if not username or not password:
        st.error("아이디와 비밀번호를 입력하세요")
        return False
    client = ENTRY_CLIENT[entry]
    try:
        res = oauth_login(username, password, "", client)
    except (PermissionError, httpx.HTTPError, KeyError) as e:
        st.error(f"로그인 실패 — {e}")
        return False
    _enter(res)
    return True


def step_up(password: str) -> bool:
    """권한 상승(Day016): 비밀번호를 다시 입력받아 상승 scope 를 더한 토큰을 새로 받는다. 이 토큰은 10분만 유효하다."""
    role = ss.user["role"]
    try:
        res = oauth_login(ss.user["username"], password, f"{LOGIN_SCOPE[role]} {STEP_UP.get(role, '')}".strip(), DESK_CLIENT)
    except (PermissionError, httpx.HTTPError) as e:
        st.error(f"권한 상승 실패 — {e}")
        return False
    ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}   # 보던 화면·선택은 그대로
    ss.flash = f"권한 상승 완료 — {STEP_UP.get(role)} 이(가) 담긴 새 토큰(10분 유효)을 받았습니다(step-up)"
    return True


def logout(flash: str | None = None) -> None:
    for k in ("token", "user", "oauth", "sel"):
        ss[k] = None
    ss.chat, ss.need_stepup, ss.flash, ss.scroll_top = [], False, flash, True
    st.rerun()
