# stockpick — 작업 인계 문서

STOCKPICK Morning — 한빛증권(가상) 고객 아침 브리핑 멀티에이전트 플랫폼. 과정 전체(Day002~121) 범위: LangGraph · MCP 5종 + Gateway · A2A · OAuth(OBO) · HITL · 관측 · FinOps · Release Gate.
RAG 프로젝트 stockpick-rag(직원용 리서치 챗봇)를 확장한 최종 프로젝트 예시. 라이브: https://stockpick-m.streamlit.app · 포트폴리오: `index.html`(GitHub Pages).

## 실행 · 검증

- 가상환경: `py -3.11 -m venv .venv && set PYTHONUTF8=1 && .venv\Scripts\pip install -r requirements.txt` (requirements.txt 한글 주석 → UTF-8 모드 필수)
- 실행: `run.bat` 또는 `.venv/Scripts/python -m streamlit run ui/app.py --server.port 8501` — 인가 서버(:8041)·제휴사 A2A(:8042)·API(:8040)는 화면이 자동으로 띄운다
  (boot_api, `/health` 의 build = **기동 시점** 코드 해시가 다르면 그 포트의 서버를 죽이고 재기동). 8501 이 다른 프로젝트에 쓰이면 `--server.port` 만 바꾼다.
- 상태: `data/state/<날짜>/`(SQLite·감사·발송함, git 무시). 깨끗한 상태로 시연·캡처하려면 `STOCK_STATE_DIR=<빈 폴더>` 로 띄운다(지우지 않아도 된다). 라이브(Neon)에서는 운영 콘솔 '데모 상태 초기화' 버튼 또는 `POST /ops/demo/reset`(ops:admin step-up 필요) — 실행을 지우지 않고 **보관**(`archived`) 처리하고, 고객 앱에 나간 브리핑은 발송 취소(retract)로 내리고, 장애 주입을 해제한 뒤 아침 배치를 다시 돌린다. 발송 원장(outbox·retracted)·실행 원장 기록은 지우지 않으며, 보관된 실행은 교정쇄·대시보드에서 숨기고 재개(승인)는 409로 막는다. 배치 중복 방지도 보관분은 건너뛴다(2026-12-16 추가).
- 테스트: `PYTHONUTF8=1 .venv/Scripts/python -m pytest -q` (79개, 약 40초 — pgserver 가 있으면 PostgreSQL 끊김 복구도 실제 서버로 검사)
- 린트: `.venv/Scripts/python -m pyflakes ui app eval tests streamlit_app.py`
- 평가: `PYTHONUTF8=1 .venv/Scripts/python -m eval.run_eval` — `eval/report.*` 를 덮어쓴다. 시간 수치만 바뀌었으면 커밋하지 말 것
- 로그인 입구가 둘이다: 고객 = 랜딩 '구독자 로그인'(클라이언트 stockpick-app), 임직원 = '편집국 출입' 화면 `/desk`(stockpick-desk). `ui/app.py` 의 `st.navigation(position="hidden")` 이 '/'·'/desk' 두 입구를 만들고, 예전 `?entry=desk` 는 `/desk` 로 `switch_page` 한다. 고객 랜딩에는 푸터의 작은 '임직원' 링크(상대 경로 `desk`)만 둔다 — 상용의 고객/사내 도메인 분리 흉내. 인가 서버·API 가 역할과 클라이언트를 대조한다(`app/security/clients.py`). 시연 계정 목록은 `DEMO_LOGIN=1`(기본)일 때만, 연속 5회 실패 시 5분 잠금, step-up 은 비밀번호 재입력 + 10분 토큰, 로그인 감사는 `state_dir/auth_audit.jsonl`.
- 평가는 `.env` 의 실제 LLM 키를 쓰지 않게 돌릴 것 — Git Bash 의 `GEMINI_API_KEY= ...` 는 빈 값이 전달되지 않아 실제 키로 호출된다. 파이썬 안에서 `os.environ[k] = ""` 후 `runpy.run_module("eval.run_eval")`.
- 계정(비밀번호 demo1234): 고객 dawoon·nuri·jaehee·haneul · PB kim.pb·hong.pb · 준법 park.comp(audit:read step-up) · 운영 choi.ops(ops:admin step-up) · 애널리스트 lee.analyst

## UI 디자인 시스템 ('AI 편집국 × 모닝 에디션')

- stockpick-rag '리서치 데스크'의 색(남색 · 금색 · 아이보리 · 상승 빨강/하락 파랑)·글꼴(Pretendard · Noto Serif KR · JetBrains Mono)을 잇는다. 제호만 Playfair Display.
- **구조**: `ui/app.py`(부팅·라우터) → `sp_public.landing()`(로그인 전) / `sp_customer.customer_view()`(고객 휴대폰 앱) / `sp_staff.staff_view()`(PB·준법·운영·Lake).
  공통 상단바(시세 전광판 · 계정) `sp_frame`, 세션·API·OAuth `sp_client`, HTML 부품(전광판·조간 지면·체크리스트·워터폴·도식) `sp_kit`.
- **Tailwind**: `ui/tailwind.css` 는 미리 컴파일해 커밋한다. ui/*.py 의 클래스를 바꾸면 `npm install` 후 `npm run build:css`. preflight 끔 · `important: "#root"` ·
  테마 색은 `ui/tailwind.config.js`, 공용 컴포넌트(`sp-card`·`sp-pill`·`sp-th`/`sp-td`…)는 `ui/tailwind.in.css`. 클래스는 완전한 문자열로(`sp_kit.TONE` 맵). space-*·divide-* 금지.
- **theme.css**: st.html 로 주입 — **꺾쇠 문자 금지**(DOMPurify 가 style 을 통째로 지움). 빌드 후 `grep -c ">" ui/tailwind.css ui/theme.css` 가 둘 다 0.
- **HTML 은 `sp_kit.show()`(= st.markdown)** — 인라인 SVG(스파크라인·워크플로우 도식)가 살아 있다. st.html 은 스타일·스크롤 스크립트에만. 동적 텍스트는 `esc()`.
- 위젯 카드는 `st.container(key=...)` → `.st-key-<키>`. 키: `pubnav`·`gate`·`gatecust`·`gatestaff`·`acct_<id>`(랜딩) `deskportal`·`deskside`·`deskcard`(편집국 출입 /desk) `topbar`·`tb_tape`(상단바)
  `custwrap`·`custside`·`custside_r`·`phone`·`phonebody`·`tabbar`·`suggest`(고객) `shell`·`side`·`nav`·`main`·`qlist`·`qfilter`·`q_`/`qsel_`·`qpreview`·`qreview`·`panel_*`·`card_*`(임직원).
- 라디오 메뉴 아이콘은 `nav_icons(key, icons)`(FA 유니코드 `::before`, `stRadioOption:has(input[value='n'])`). 라디오 CSS 는 `label[data-testid='stRadioOption']` 로 한정(숨긴 위젯 라벨까지 잡지 않게).
- 위젯 키 값(예: 메뉴 라디오)은 위젯이 그려진 뒤 바꿀 수 없다 → `ss.goto` 에 담아 다음 실행에서 라디오를 만들기 전에 옮긴다.
- 로그인·로그아웃·메뉴 이동 뒤에는 `ss.scroll_top` 으로 stMain 을 맨 위로(st.html + unsafe_allow_javascript).
- sticky 는 컨테이너가 아니라 감싼 래퍼(`[data-testid=stLayoutWrapper]:has(.st-key-topbar)`)에, 최상위 블록 간격은 `:has(.st-key-topbar)` 로 0.
- **스크린샷**: Playwright + 설치된 Chrome(`channel="chrome"`), 1440 · 900 · 390. stMain 이 내부 스크롤이라 뷰포트 높이를 크게. `docs/images/` 19장은 1600×1000.
- **파이썬 UI 모듈을 고친 뒤에는 Streamlit 을 재시작**(sp_* 는 다시 불러오지 않는다). CSS 는 매 실행 다시 읽는다.

## 상용형 로그인 확장 현황 (2026-12-16, 다른 PC 에서 이어서 할 때)
- 완료·푸시: stockpick(기준 구현) · carpick · trippick · cafepick — 입구 분리(클라이언트 2개, 다른 프로젝트는 `?entry=desk` · stockpick 은 2026-12-16 부터 `/desk` 경로) · 시연 모드(`DEMO_LOGIN`) · 연속 5회 실패 5분 잠금 · 계정별 솔트 · step-up 비밀번호 재입력 + 10분 토큰 · 로그인 감사 · 인가 실패 시험 17종 · 문서(readme §2·§10·§15, docs/06 상용 전환 체크리스트).
- RAG 프로젝트 4개(stockpick-rag · carpick-rag · buddypick · meetpick)도 적용(2026-12-16): 직원 전용이라 클라이언트 분리 없이 로그인 폼(scope 비움 → 역할별 기본 scope) · 시연 모드(`DEMO_LOGIN`) · 연속 5회 실패 5분 잠금 · 계정별 솔트 · step-up 비밀번호 재입력 + 10분 토큰(만료되면 화면이 기본 토큰으로 복귀) · 로그인 감사(`authlog` → `state_dir/auth_audit.jsonl`, 감사 화면에 표) · 회귀 테스트 5종 · 문서. RAG 평가에는 인가 시험 묶음이 없어 pytest 로만 검증한다.
- 참고 구현: 이 저장소의 `app/security/aserver.py`(FAILS·audit·DEFAULT_SCOPE·STEPUP_TTL·CREDENTIALS) · `ui/sp_client.py`(login·step_up) · `ui/sp_public.py`(login_form·demo_accounts·desk_login) · `tests/test_oauth.py` 끝의 로그인 보호 테스트. 작업 PC 의 `_devtools/patch_login*.py` 는 저장소 밖이라 다른 PC 에는 없다.
- 평가는 실제 키 없이: 파이썬 안에서 `os.environ[k] = ""` 로 OPENAI/GEMINI/DATABASE_URL/REDIS_URL 을 비운 뒤 `runpy.run_module("eval.run_eval", run_name="__main__")`(Git Bash 는 빈 환경 변수를 넘기지 않는다).
- 화면 검증 때 Git Bash 에서 `/runs` 같은 인자는 경로로 바뀐다 → `MSYS_NO_PATHCONV=1`.

