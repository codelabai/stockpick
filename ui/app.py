"""STOCKPICK Morning 화면 — 'AI 편집국 × 모닝 에디션'. (Day020 Streamlit, Day107 클라이언트, Day008 SSE 수신, Day009·010 OAuth/OIDC 클라이언트)

실행: streamlit run ui/app.py
인가 서버(:8041)·API(:8040)·제휴사 A2A 에이전트(:8042)가 없으면 boot_api() 가 자식 프로세스로 띄운다(Streamlit Cloud 대응).

화면은 로그인한 사람의 역할로 갈린다 — stockpick-rag('리서치 데스크')의 디자인 언어를 잇는다.
- sp_public   : 랜딩·로그인 — 새벽 도심 히어로 · 시세 전광판 · 조간 제작 라인 · 구독자 로그인 · 편집국 구성 · 사고 방지 · Release Gate
                입구는 주소로 나뉜다: '/' = 구독자(고객 앱), '/desk' = 편집국 출입(임직원). 고객 화면에는 푸터의 작은 '임직원' 링크만 둔다.
- sp_customer : 고객 — 휴대폰 속 조간(오늘 · 내 종목 · 물어보기 · 내 정보)
- sp_staff    : 임직원 — PB 교정쇄 데스크 · 준법 2차 승인 · 운영 콘솔(관제 · 추적 · Gateway · A2A · 비용 · 품질 · Lake)
- sp_frame    : 로그인 후 공통 상단 바(전광판 · 계정)    sp_client : 세션 · API · OAuth 2.1 + PKCE + OIDC    sp_kit : 디자인 부품
디자인: Tailwind 유틸리티(ui/tailwind.css, `npm run build:css` 로 생성) + theme.css(위젯·테마 장식)
· Pretendard(눈누) · Noto Serif KR·Playfair Display·JetBrains Mono(구글 폰트) · Font Awesome · Unsplash.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))   # 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

st.set_page_config(page_title="STOCKPICK Morning · 한빛증권 고객 아침 브리핑", page_icon=str(ROOT / "ui" / "assets" / "favicon.png"), layout="wide")

from sp_client import API, AS_URL, PARTNER_URL, init_state, ss  # noqa: E402
from sp_kit import callout, load_assets, show  # noqa: E402
from app.buildsig import code_hash  # noqa: E402

load_assets()


@st.cache_resource(show_spinner="편집국 서버를 준비하는 중… (처음 한 번만)")
def boot_api(mine: str) -> str:
    """인가 서버·API·제휴사 에이전트가 없으면 uvicorn 자식 프로세스로 띄운다. /health 의 코드 해시가 같을 때만 기존 서버를 쓴다.

    코드 해시(mine)를 캐시 키로 받는다 — Streamlit Cloud 는 푸시를 받으면 프로세스를 재시작하지 않고 화면만 다시 그려서,
    인자 없이 캐시하면 app/ 이 바뀌어도 옛 API 가 계속 돈다.
    """
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse

    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("STOCK_NO_SPAWN"):
        return "external"

    def build_of(u: str) -> str | None:
        try:
            r = httpx.get(f"{u}/health", timeout=1.5).json()
            return r.get("build", "partner" if "partner" in r else None)
        except (httpx.HTTPError, ValueError):
            return None

    def kill_port(port: int) -> None:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, errors="replace").stdout  # 한글 Windows 머리글(cp949) 대비
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    subprocess.run(["taskkill", "/PID", line.split()[-1], "/F", "/T"], capture_output=True)
            return
        inodes = set()
        for proto in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                for line in Path(proto).read_text().splitlines()[1:]:
                    p = line.split()
                    if p[3] == "0A" and int(p[1].split(":")[1], 16) == port:
                        inodes.add(f"socket:[{p[9]}]")
            except OSError:
                pass
        for proc in Path("/proc").iterdir():
            if proc.name.isdigit():
                try:
                    if any(os.readlink(fd) in inodes for fd in (proc / "fd").iterdir()):
                        os.kill(int(proc.name), signal.SIGTERM)
                except OSError:
                    continue

    targets = [("app.security.aserver:app", AS_URL), ("app.a2a.partner:app", PARTNER_URL), ("app.main:app", API)]
    builds = {u: build_of(u) for _, u in targets}
    if builds[API] == mine and builds[AS_URL] == mine and builds[PARTNER_URL]:
        return "already-running"
    for u, b in builds.items():
        if b is not None:
            kill_port(urlparse(u).port)
    time.sleep(1.0)
    env = dict(os.environ)
    try:
        for key, val in st.secrets.items():
            if key not in env and isinstance(val, (str, int, float, bool)) and str(val):
                env[key] = str(val)
    except Exception:
        pass
    env["API_PORT"] = str(url.port)
    log = open(ROOT / ".api_boot.log", "ab")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    for target, u in targets:
        subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(urlparse(u).port)],
                         cwd=str(ROOT), stdout=log, stderr=log, creationflags=flags, env=env)
    for _ in range(320):
        if build_of(API) == mine and build_of(AS_URL) == mine and build_of(PARTNER_URL):
            return "spawned"
        time.sleep(0.25)
    return "failed"



BOOT = boot_api(code_hash(ROOT))
init_state()
if ss.scroll_top:  # 화면을 바꾸면 Streamlit 은 스크롤 위치를 그대로 두므로 맨 위로 올린다
    ss.scroll_top = False
    st.html("<script>document.querySelector('[data-testid=stMain]')?.scrollTo({top: 0})</script>", unsafe_allow_javascript=True)
if BOOT == "failed":
    show(callout("stop", "API·인가 서버 자동 기동에 실패했어요", "저장소 루트의 <code>.api_boot.log</code> 를 확인하세요."))



def route(desk: bool) -> None:
    """로그인 전에는 주소가 입구를 정한다('/' 구독자 · '/desk' 편집국). 로그인 후에는 토큰의 역할이 화면을 정한다."""
    if ss.token:
        if ss.user["role"] == "customer":
            import sp_customer
            sp_customer.customer_view()
        else:
            import sp_staff
            sp_staff.staff_view()
        return
    import sp_public
    if desk:
        sp_public.desk_login()
    elif st.query_params.get("entry") == "desk":   # 예전 주소(?entry=desk) 북마크 → /desk
        st.query_params.clear()
        st.switch_page(DESK)
    else:
        sp_public.landing()


def subscriber_entry() -> None:
    route(desk=False)


def desk_entry() -> None:
    st.set_page_config(page_title="STOCKPICK 편집국 · 임직원 전용")   # 브라우저 탭에서도 사내 시스템임을 구분한다
    route(desk=True)


HOME = st.Page(subscriber_entry, title="STOCKPICK Morning · 한빛증권 고객 아침 브리핑", default=True)
DESK = st.Page(desk_entry, title="편집국 출입 · STOCKPICK", url_path="desk")
st.navigation([HOME, DESK], position="hidden").run()   # 메뉴 없이 주소로만 들어가는 입구 — 상용의 고객 도메인/사내 도메인 분리를 흉내 낸다
