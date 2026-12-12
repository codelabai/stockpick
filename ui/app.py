"""STOCKPICK Morning 화면. (Day020 Streamlit, Day107 클라이언트, Day008 SSE 수신, Day009·010 OAuth/OIDC 클라이언트)

실행: streamlit run ui/app.py
인가 서버(:8041)·API(:8040)·제휴사 A2A 에이전트(:8042)가 없으면 boot_api() 가 자식 프로세스로 띄운다(Streamlit Cloud 대응).

화면은 로그인한 사람의 역할로 갈린다.
- 고객: 모바일 앱(오늘 브리핑 · 내 종목 · 물어보기 · 내 정보)
- PB: 승인 큐 3분할 워크스테이션(대기 목록 · 고객 화면 미리보기 · 검증 패널과 승인)
- 준법감시인: 준법 2차 승인 큐 · 감사 로그(step-up)
- 운영: 대시보드 · 실행 추적 · Gateway · A2A · 비용 · 품질 · Knowledge Lake
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))   # 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

st.set_page_config(page_title="STOCKPICK Morning · 한빛증권", page_icon=str(ROOT / "ui" / "assets" / "favicon.png"), layout="wide")
st.markdown(f"<style>{(Path(__file__).parent / 'theme.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

from sp_client import API, AS_URL, PARTNER_URL, api, do_login, get, init_state, logout, public, ss  # noqa: E402
from sp_components import avatar, chg, edition, esc, kdate, mark_img, pill, spark, won  # noqa: E402


@st.cache_resource
def boot_api() -> str:
    """인가 서버·API·제휴사 에이전트가 없으면 uvicorn 자식 프로세스로 띄운다. /health 의 코드 해시가 같을 때만 기존 서버를 쓴다."""
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse

    from app.buildsig import code_hash
    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("STOCK_NO_SPAWN"):
        return "external"
    mine = code_hash(ROOT)

    def build_of(u: str) -> str | None:
        try:
            r = httpx.get(f"{u}/health", timeout=1.5).json()
            return r.get("build", "partner" if "partner" in r else None)
        except (httpx.HTTPError, ValueError):
            return None

    def kill_port(port: int) -> None:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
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
        for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "REDIS_URL"):
            if key not in env and st.secrets.get(key):
                env[key] = str(st.secrets[key])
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


BOOT = boot_api()

init_state()

CUSTOMERS = [
    ("dawoon", "정다운", "적극투자형", "PB 김모란", "한빛반도체 · 누리배터리 · 가람소프트"),
    ("nuri", "강누리", "안정추구형", "PB 김모란", "온새미로푸드 · 한결건설 · 솔빛바이오"),
    ("jaehee", "윤재희", "위험중립형", "PB 홍기흥", "다온모빌리티 · 한빛반도체"),
    ("haneul", "서하늘", "공격투자형", "PB 홍기흥", "누리배터리 · 솔빛바이오 · 한결건설"),
]
STAFF = [
    ("kim.pb", "김모란", "pb", "강남PB센터 PB", "담당 고객 2명 브리핑 검토·승인"),
    ("hong.pb", "홍기흥", "pb", "강남PB센터 수석PB", "담당 고객 2명 브리핑 검토·승인"),
    ("park.comp", "박미금", "compliance", "준법감시인", "준법 2차 승인 · 감사 로그(step-up)"),
    ("choi.ops", "최강남", "ops", "AI플랫폼팀 운영", "실행 추적 · Gateway · A2A · 비용 · 품질"),
    ("lee.analyst", "이오리", "analyst", "리서치센터 애널리스트", "Knowledge Lake · 품질 지표"),
]


# ======================================================================= 로그인
def login_view() -> None:
    ov = public("/public/overview", {}) or {}
    with st.container(key="login"):
        left, right = st.columns([1.12, 1])
        with left, st.container(key="hero"):
            st.markdown(f"""
<div class='hero-brand'>{mark_img(40)}<div>STOCKPICK Morning<small>HANBIT SECURITIES</small></div></div>
<div class='hero-h'>매일 아침, 내 종목 브리핑.<br><em>AI가 쓰고 담당 PB가 확인합니다.</em></div>
<div class='hero-p'>밤사이 시세·뉴스·사내 리서치·제휴사 전망을 여러 AI 에이전트가 모으고 검증해 초안을 만듭니다.
담당 PB가 승인한 브리핑만 고객에게 발송됩니다. 투자 권유가 아닌 정보 제공 서비스입니다.</div>
<div class='hero-flow'><span><b>07:00</b> 에이전트 작성</span><span><b>07:05</b> 근거·준법 자동 검증</span><span><b>07:10</b> PB 승인</span><span><b>07:15</b> 앱·알림톡 발송</span></div>
<div class='notif'><div class='n-top'>{mark_img(22)} STOCKPICK · 지금</div>
<div class='n-title'>정다운님, 오늘의 브리핑이 도착했어요</div>
<div class='n-body'>한빛반도체 +6.4% · 외국인 반도체 대형주 사흘 연속 순매수. 보유 3종목 평가금액이 직전 거래일보다 2.15% 늘었습니다.</div></div>
<div class='hero-stats'><div><b>{ov.get('agents', 7)}</b><small>협업 에이전트</small></div><div><b>{ov.get('mcp_servers', 5)}+1</b><small>MCP 서버 + A2A 제휴사</small></div>
<div><b>100%</b><small>사람 승인 후 발송</small></div><div><b>{'8/8' if ov.get('gate') else '-'}</b><small>Release Gate 통과</small></div></div>
""", unsafe_allow_html=True)
        with right, st.container(key="loginpanel"):
            st.markdown(f"<p class='lp-title'>로그인</p><p class='lp-sub'>{kdate(ov.get('today', '2027-06-15'))} · 시연 계정을 골라 들어가세요</p>",
                        unsafe_allow_html=True)
            with st.container(key="logintabs"):
                tab = st.radio("구분", ["고객", "임직원"], key="role_tab", horizontal=True, label_visibility="collapsed")
            if tab == "고객":
                for u, name, risk, pb, hold in CUSTOMERS:
                    with st.container(key=f"acct_{u.replace('.', '_')}"):
                        a, b = st.columns([5, 1.2])
                        a.markdown(f"<div class='acct'>{avatar(name, 40)}<div><b>{name}</b> {pill(risk, 'gray')}<div class='meta'>{pb} 담당 · 고객 앱</div>"
                                   f"<div class='can'>{hold}</div></div></div>", unsafe_allow_html=True)
                        if b.button("입장", key=f"in_{u}", type="primary", use_container_width=True) and do_login(u, "customer"):
                            st.rerun()
            else:
                for u, name, role, title, desc in STAFF:
                    with st.container(key=f"acct_{u.replace('.', '_')}"):
                        a, b = st.columns([5, 1.2])
                        tone = {"pb": "coral", "compliance": "violet", "ops": "navy", "analyst": "blue"}[role]
                        a.markdown(f"<div class='acct'>{avatar(name, 40)}<div><b>{name}</b> {pill(title, tone)}<div class='can'>{desc}</div></div></div>",
                                   unsafe_allow_html=True)
                        if b.button("입장", key=f"in_{u}", type="primary", use_container_width=True) and do_login(u, role):
                            st.rerun()
            with st.expander("직접 로그인 (OAuth 2.1 인가 코드 + PKCE)"):
                with st.form("direct"):
                    uid = st.text_input("아이디", placeholder="kim.pb / dawoon …")
                    pw = st.text_input("비밀번호", type="password", placeholder="demo1234")
                    if st.form_submit_button("로그인", type="primary"):
                        from app.security.aserver import USERS
                        role = USERS.get(uid, {}).get("role", "customer")
                        import sp_client
                        try:
                            res = sp_client.oauth_login(uid, pw, sp_client.LOGIN_SCOPE[role])
                            ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}
                            st.rerun()
                        except Exception as e:
                            st.error(f"로그인 실패 — {e}")
            st.markdown("<div class='lp-foot'>모든 회사·인물·시세·뉴스는 교육용 가상 데이터입니다. 비밀번호는 모두 demo1234 · "
                        "로그인은 화면 서버가 인가 코드 + PKCE(S256) + OIDC 흐름을 대신 수행합니다.</div>", unsafe_allow_html=True)


# ======================================================================= 고객 앱
SUGGEST = ["오늘 브리핑 요약해줘", "내 종목 수익률 알려줘", "누리배터리 유상증자 규모는?", "한빛반도체 실적 전망은?", "솔빛바이오 지금 사도 돼?"]


def customer_view() -> None:
    me = get("/me", {}) or {}
    feed = (get("/feed", {}) or {}).get("items", [])
    latest = feed[0] if feed else None
    with st.container(key="custwrap"):
        left, mid, right = st.columns([1, 1.05, 1])
        with left:
            st.markdown(f"<div class='side-card'><div class='kicker'>고객 앱 · 모바일</div><h4>{esc(me.get('name', ''))}님의 아침 브리핑</h4>"
                        f"<p>투자성향 <b>{esc(me.get('risk_profile', ''))}</b> · 담당 PB <b>{esc(me.get('pb', ''))}</b> · 수신 채널 {esc(me.get('channel', ''))}</p></div>",
                        unsafe_allow_html=True)
            done = bool(latest)
            steps = [("에이전트가 밤사이 시세·뉴스·리서치·제휴사 전망을 수집", True), ("critic 이 근거·숫자·준법·정보교류차단을 자동 검증", True),
                     (f"담당 PB{' · 준법감시인' if latest and latest['approved_by'] == 'park.comp' else ''} 승인", done),
                     (f"{me.get('channel', '앱')} 발송" + (f" · {latest['sent_at'][11:16]}" if latest else ""), done)]
            st.markdown("<div class='side-card'><h4>이 브리핑이 만들어진 과정</h4>" + "".join(
                f"<div class='step-row{' done' if ok else ''}'><span class='n'>{i}</span><div>{esc(t)}</div></div>" for i, (t, ok) in enumerate(steps, 1))
                + "</div>", unsafe_allow_html=True)
            st.markdown("<div class='side-card'><h4>믿을 수 있는 이유</h4><ol><li>모든 문장 끝 번호를 누르면 출처·원문이 보입니다</li>"
                        "<li>발간 전 리서치·사내 메모는 고객 브리핑에 쓰이지 않습니다</li><li>커뮤니티 루머는 싣지 않습니다</li>"
                        "<li>투자성향보다 위험한 종목엔 위험 고지가 붙습니다</li></ol></div>", unsafe_allow_html=True)
        with mid, st.container(key="phone"):
            import datetime as _dt
            st.markdown(f"<div class='statusbar'><span>{_dt.datetime.now():%H:%M}</span><span class='isl'></span><span>5G ▮▮▮</span></div>"
                        f"<div class='apphead'><div><div class='hi'>{kdate(me.get('today') or (latest['briefing']['as_of'] if latest else '2027-06-15'))}</div>"
                        f"<div class='nm'>좋은 아침이에요, {esc(me.get('name', ''))}님</div></div>{mark_img(34)}</div>", unsafe_allow_html=True)
            tab = ss.get("ctab", "오늘")
            with st.container(key="phonebody", height=640, border=False):
                if tab == "오늘":
                    cust_today(latest)
                elif tab == "내 종목":
                    cust_portfolio()
                elif tab == "물어보기":
                    cust_chat(me)
                else:
                    cust_profile(me, feed)
            with st.container(key="tabbar"):
                st.radio("탭", ["오늘", "내 종목", "물어보기", "내 정보"], key="ctab", horizontal=True, label_visibility="collapsed")
        with right:
            if latest:
                b = latest["briefing"]
                st.markdown(f"<div class='side-card' style='background:#0F1B2D;border:0'><div class='kicker' style='color:#FFB59E'>잠금화면 알림</div>"
                            f"<div class='notif' style='margin-top:10px'><div class='n-top'>{mark_img(22)} STOCKPICK · {esc(latest['sent_at'][11:16])}</div>"
                            f"<div class='n-title'>{esc(me.get('name', ''))}님, 오늘의 브리핑이 도착했어요</div><div class='n-body'>{esc(b['headline'])}</div></div></div>",
                            unsafe_allow_html=True)
                ext = sum(1 for r in b.get("refs", {}).values() if r.get("external"))
                st.markdown(f"<div class='side-card'><h4>이 브리핑의 근거</h4><p>근거 {len(b.get('refs', {}))}건 · 사내 공개 자료 "
                            f"{len(b.get('refs', {})) - ext}건 · 외부 {ext}건</p><p class='muted'>메시지 ID {esc(latest['message_id'])} · 승인 {esc(latest['approved_by'])}</p></div>",
                            unsafe_allow_html=True)
            st.markdown("<div class='side-card'><h4>보호 장치</h4><p>문의 챗은 고객 공개 자료와 내 포트폴리오만 봅니다. "
                        "매수·매도 권유, 다른 고객 정보, 발간 전 정보 요청에는 답하지 않고 담당 PB에게 연결합니다.</p></div>", unsafe_allow_html=True)


def cust_today(latest: dict | None) -> None:
    if not latest:
        st.markdown(f"<div class='empty'>{mark_img(56)}<b>오늘 브리핑을 준비하고 있어요</b>담당 PB가 확인하면 바로 도착합니다.<br>"
                    "보통 아침 7시 15분 전후에 받아 보실 수 있어요.</div>", unsafe_allow_html=True)
        return
    b = latest["briefing"]
    st.markdown(edition(b, b.get("refs", {}), {"approved_by": approver_name(latest["approved_by"]), "sent_at": latest["sent_at"],
                                               "channel": ""}), unsafe_allow_html=True)
    st.markdown("<div class='muted' style='text-align:center;margin-top:6px'>이 브리핑이 도움이 되었나요?</div>", unsafe_allow_html=True)
    a, c = st.columns(2)
    if a.button("도움됐어요", key="fb_up", use_container_width=True):
        api("POST", "/feedback", json={"run_id": latest["run_id"], "score": 1})
        st.toast("의견 감사합니다")
    if c.button("아쉬워요", key="fb_down", use_container_width=True):
        api("POST", "/feedback", json={"run_id": latest["run_id"], "score": 0})
        st.toast("담당 PB에게 전달했어요")


def approver_name(u: str) -> str:
    return {s[0]: f"{s[1]} {s[3].split()[-1]}" for s in STAFF}.get(u, u)


def cust_portfolio() -> None:
    pf = get("/portfolio", {}) or {}
    if not pf:
        return
    st.markdown(f"<div class='pf-top'><div class='lb'>총 평가금액 · 직전 거래일 종가 기준</div><div class='v num'>{won(pf['total'])}</div>"
                f"<div>{chg(pf['day_change_pct'], 2)} <span class='lb'>오늘 {won(pf['day_change'], True)} · 누적 손익 {won(pf['pnl'], True)}"
                f" ({pf['pnl_pct']:+.1f}%)</span></div></div>", unsafe_allow_html=True)
    rows = []
    for h in pf["holdings"]:
        rows.append(f"<div class='pf-row'><div class='l'><b>{esc(h['name'])}</b><div>{h['qty']}주 · 평균 {h['avg_price']:,}원 · {esc(h['sector'])}"
                    f" · 변동성 {esc(h['volatility'])}</div><div class='wbar'><i style='width:{h['weight']}%'></i></div></div>"
                    f"<div>{spark(h['spark'], 70, 26)}</div><div class='r'><b>{won(h['value'])}</b><div>{chg(h['change_pct'])}</div>"
                    f"<div class='muted'>손익 {h['pnl_pct']:+.1f}%</div></div></div>")
    st.markdown("".join(rows), unsafe_allow_html=True)


def cust_chat(me: dict) -> None:
    if not ss.chat:
        st.markdown("<div class='bubble bot'>안녕하세요! 오늘 브리핑이나 보유 종목에 대해 물어보세요. 공개된 리서치·공시와 내 포트폴리오로만 답해 드려요.</div>",
                    unsafe_allow_html=True)
    for m in ss.chat:
        if m["role"] == "me":
            st.markdown(f"<div class='bubble me'>{esc(m['text'])}</div>", unsafe_allow_html=True)
        else:
            a = m["ans"]
            cls = "refuse" if a["kind"] == "refusal" else ""
            from sp_components import REF_RE
            body = "<br>".join(esc(REF_RE.sub("", l["text"])) for l in a["lines"])
            src = "".join(pill(r, "outline") for r in a["refs"][:5])
            tag = {"policy": pill("정책 안내", "amber"), "portfolio": pill("내 포트폴리오", "blue"), "briefing": pill("오늘 브리핑", "coral"),
                   "search": pill("공개 자료", "green")}.get(a["route"], "")
            note = f"<div class='muted'>{esc(a['note'])}</div>" if a.get("note") else ""
            st.markdown(f"<div class='bubble bot {cls}'>{tag}{' ' + pill('캐시', 'gray') if a.get('cached') else ''}<div style='margin-top:4px'>{body}</div>"
                        f"{note}<div class='src'>{src}</div></div>", unsafe_allow_html=True)
    with st.container(key="suggest"):
        cols = st.columns(2)
        for i, q in enumerate(SUGGEST):
            if cols[i % 2].button(q, key=f"sg_{i}", use_container_width=True):
                send_chat(q)
    q = st.chat_input("궁금한 점을 물어보세요")
    if q:
        send_chat(q)


def send_chat(q: str) -> None:
    r = api("POST", "/chat", json={"question": q})
    if r.status_code == 200:
        ss.chat += [{"role": "me", "text": q}, {"role": "bot", "ans": r.json()}]
    st.rerun()


def cust_profile(me: dict, feed: list) -> None:
    st.markdown(f"<div class='card'><h4>{avatar(me.get('name', ''), 30)} {esc(me.get('name', ''))}</h4><table class='tbl'>"
                f"<tr><td>투자성향</td><td><b>{esc(me.get('risk_profile', ''))}</b></td></tr><tr><td>담당 PB</td><td>{esc(me.get('pb', ''))}</td></tr>"
                f"<tr><td>수신 채널</td><td>{esc(me.get('channel', ''))}</td></tr><tr><td>거래 시작</td><td>{esc(me.get('since', ''))}</td></tr>"
                f"<tr><td>열람 등급</td><td>{esc(me.get('class_label', ''))}</td></tr></table></div>", unsafe_allow_html=True)
    if feed:
        st.markdown("<div class='sec-t'>지난 브리핑</div>" + "".join(
            f"<div class='pf-row'><div class='l'><b>{esc(f['briefing']['headline'])}</b><div>{esc(f['sent_at'][:16].replace('T', ' '))}</div></div></div>"
            for f in feed), unsafe_allow_html=True)
    if ss.oauth:
        st.markdown("<div class='sec-t'>로그인 보안</div><div class='card'>" + "".join(
            f"<div class='muted'><b>{esc(k)}</b> {esc(v)}</div>" for k, v in ss.oauth["steps"]) + "</div>", unsafe_allow_html=True)
    if st.button("로그아웃", key="cust_logout", use_container_width=True):
        logout()


# ======================================================================= 라우팅
if not ss.token:
    login_view()
elif ss.user["role"] == "customer":
    customer_view()
else:
    import sp_staff
    sp_staff.staff_view()
