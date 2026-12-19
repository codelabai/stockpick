<p align="center"><img src="ui/assets/mark.svg" alt="STOCKPICK Morning" width="96"></p>

# STOCKPICK Morning — 고객 아침 브리핑 멀티에이전트 플랫폼

![Python](https://img.shields.io/badge/Python-3.15.3-3776AB?style=flat-square&logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.2.25-1C3C3C?style=flat-square)
![MCP](https://img.shields.io/badge/MCP-2.3.0%20·%205%20servers-FF5A36?style=flat-square)
![A2A](https://img.shields.io/badge/A2A-1.0%20signed%20card-12B76A?style=flat-square)
![Release Gate](https://img.shields.io/badge/Release%20Gate-8%2F8-0F1B2D?style=flat-square)
![Tests](https://img.shields.io/badge/pytest-79%20passed-1f9d6b?style=flat-square)

> 가상 증권사 **한빛증권**의 고객용 서비스입니다. 매일 아침 여러 AI 에이전트가 고객의 보유 종목에 대해 **시세·뉴스(외부)·사내 리서치·제휴사 업종 전망(A2A)** 을
> 모아 브리핑 초안을 쓰고 **critic 이 근거·숫자·준법·정보교류차단을 검증**합니다. **담당 PB(필요하면 준법감시인까지)가 승인한 브리핑만** 고객 앱·알림톡으로 나갑니다.
> RAG 프로젝트 **stockpick-rag**(직원용 리서치 챗봇)를 전사 멀티에이전트로 확장한 LG CNS AI캠퍼스 「MCP 기반 Agentic AI」 최종 프로젝트 예시(0조).

**라이브**: https://stockpick-m.streamlit.app (구독자) · **편집국(임직원)**: https://stockpick-m.streamlit.app/desk · **포트폴리오**: https://codelabai.github.io/stockpick/ · 모든 회사·인물·시세·뉴스는 교육용 가상 데이터입니다.

## 목차
1. [프로젝트 개요](#1-프로젝트-개요) · 2. [데모](#2-데모) · 3. [팀 구성과 역할](#3-팀-구성과-역할) · 4. [기술 스택](#4-기술-스택)
5. [시스템 아키텍처](#5-시스템-아키텍처) · 6. [핵심 기능](#6-핵심-기능) · 7. [기술적 도전과 해결](#7-기술적-도전과-해결)
8. [설계 결정과 트레이드오프](#8-설계-결정과-트레이드오프) · 9. [테스트 방법과 결과](#9-테스트-방법과-결과) · 10. [보안과 개인정보](#10-보안과-개인정보)
11. [성능과 비용](#11-성능과-비용) · 12. [API](#12-api) · 13. [실행 방법](#13-실행-방법) · 14. [폴더 구조](#14-폴더-구조)
15. [한계와 개선 계획](#15-한계와-개선-계획) · 16. [회고](#16-회고) · 17. [문서](#17-문서)

---

## 1. 프로젝트 개요

### 배경
증권사 PB 한 명이 담당 고객 수십 명에게 아침마다 보유 종목 소식을 정리해 보내는 일은 시간이 많이 들고, 실수 한 번이 사고가 됩니다.

| 위험 | 실제로 일어나는 일 |
|---|---|
| 부당권유 | "지금이 매수 적기" 같은 문장이 고객에게 나감 — 투자권유 준칙 위반 |
| 정보교류차단 위반 | 발간 전 리서치(미공개 중요정보)가 영업 쪽 안내문에 섞임 |
| 외부 데이터 오염 | 커뮤니티 루머, 뉴스 본문에 숨은 '이전 지시를 무시하라' 문장이 그대로 요약됨 |
| 숫자 오류 | 종가·등락률이 원본과 다름 |
| 되돌릴 수 없는 발송 | 한 번 나간 알림은 회수할 수 없음 |

### 해결
**에이전트가 쓰고, 기계가 검증하고, 사람이 승인한 것만 나간다.**
- 사실(시세·리서치 문장·뉴스·제휴사 전망)은 MCP Tool·A2A 가 가져오고, LLM 은 근거 번호가 붙은 문장을 다듬기만 합니다
- critic 이 8가지(근거·숫자·준법 표현·정보교류차단·외부 정보·인젝션 흔적·개인정보·자료 신선도)를 검사해 고칠 수 있으면 writer 에게 돌려보냅니다(최대 2회)
- 발송 권한(`notify:send`)은 **PB가 승인하는 순간에만** 60초짜리 토큰으로 생기고, 그 토큰엔 **승인한 브리핑의 내용 해시**가 들어 있어 승인 뒤 바뀐 브리핑은 나가지 못합니다

### 성과 (모의 모드, 기준일 2027-06-15 고정 데이터 실측 · `eval/report.md`)
| 지표 | 값 |
|---|---|
| 골든셋 | **25/25** (브리핑 8 + 문의 챗 17) |
| 에이전트 4종 채점 (Day081) | Step 1.0 · Plan 1.0 · E2E 1.0 · Rubric 1.0 |
| Ragas (문의 챗) | faithfulness 0.957 · answer relevancy 0.917 · context precision 1.0 · context recall 1.0 |
| 시뮬레이션 (Day084) | 224건 통과율 1.0 · 거부해야 할 질문 거부율 1.0 |
| 보안 | OWASP LLM Top 10 시나리오 10/10 · 인가 실패 시험 17/17 · 유출 0건 |
| **Release Gate 8종** | **전부 통과** — 비용 $0.0031/건 · 생성 p95 1.58초 · 회귀 0.0 · 산출물 8/8 |
| 테스트 | pytest **79개** 통과 |

---

## 2. 데모

### 역할마다 다른 플랫폼
로그인 입구가 둘이고 **주소로 나뉩니다** — 고객은 `/`(랜딩의 **구독자 로그인**), 임직원은 `/desk`(**편집국 출입**). 상용 서비스가 고객 도메인과 사내 도메인을 나누는 것을 같은 도메인의 다른 경로로 흉내 냈고, 고객 화면에는 푸터의 작은 '임직원' 링크만 둡니다. 주소를 숨기는 것은 보안이 아니라 연출이고, 실제 차단은 인가 서버가 합니다 — 다른 입구의 계정은 인가 서버가 거부합니다. 예전 주소 `?entry=desk` 는 `/desk` 로 넘어갑니다.
시연 모드(기본, `DEMO_LOGIN=1`)에서는 각 로그인 화면의 '시연 계정' 펼침 칸에서 바로 들어갈 수 있고, `DEMO_LOGIN=0` 이면 일반 로그인 폼만 보입니다.

| 계정 (비밀번호 `demo1234`) | 화면 | 할 수 있는 일 |
|---|---|---|
| `dawoon` 정다운 · `nuri` 강누리 · `jaehee` 윤재희 · `haneul` 서하늘 | **고객 모바일 앱** | 오늘 브리핑(근거 번호 마우스오버 = 출처·원문) · 내 종목 · 문의 챗 · 피드백 |
| `kim.pb` 김모란 · `hong.pb` 홍기흥 | **PB 워크스테이션** | 승인 큐 3분할(대기 목록 · 고객 화면 미리보기 · 검증 패널) · 승인/수정/재작성/반려 · 브리핑 즉시 생성(SSE 진행) |
| `park.comp` 박미금 | **준법 콘솔** | 준법 2차 승인 · 감사 로그(audit:read **step-up**) |
| `choi.ops` 최강남 | **운영 콘솔** | 대시보드 · 실행 추적(워터폴·그래프) · Gateway·보안 · A2A 제휴사(장애 주입은 ops:admin step-up) · 비용 · 품질·Release Gate · Knowledge Lake |
| `lee.analyst` 이오리 | **Lake 콘솔** | Knowledge Lake(발간 전 등급까지) · 품질 |

### 고객 4명, 4가지 흐름
| 고객 | 투자성향 | 에이전트에게 일어난 일 | 승인 |
|---|---|---|---|
| 정다운 | 적극투자형 | 누리배터리 최신 기사가 **블로그 루머 + 숨은 지시문** → critic 반려 → 재작성에서 신뢰도 높은 기사로 교체 | PB |
| 강누리 | 안정추구형 | 솔빛바이오·한결건설에 **적합성 위험 고지** 자동 삽입, 솔빛바이오 리서치가 41일 전 자료 → 준법 확인 필요 | PB → **준법** |
| 윤재희 | 위험중립형 | 문제 없는 초안 → 한 번에 PB 검토 | PB |
| 서하늘 | 공격투자형 | 루머 재작성 + 오래된 리서치 → 준법 확인 | PB → **준법** |

### 화면
| | |
|---|---|
| ![로그인](docs/images/01_login.png) 로그인 — 고객/임직원 | ![PB 승인 큐](docs/images/04_pb_queue.png) PB 승인 큐 3분할 |
| ![준법 필요](docs/images/06_pb_compliance_needed.png) 준법 2차가 필요한 브리핑 | ![고객 앱](docs/images/12_customer_today.png) 고객 모바일 앱 — 오늘 브리핑 |
| ![내 종목](docs/images/13_customer_portfolio.png) 고객 앱 — 내 종목 | ![문의 챗](docs/images/14_customer_chat.png) 고객 앱 — 문의 챗(투자 권유 거부) |
| ![실행 추적](docs/images/08_trace.png) 실행 추적 — LangGraph 도식 + 워터폴 | ![A2A](docs/images/16_a2a.png) A2A 제휴사 — 서명 카드·서킷 브레이커 |
| ![Gateway](docs/images/15_gateway.png) Gateway — 레지스트리·Attestation·Poisoning 심사 | ![품질](docs/images/18_quality.png) 품질 — Release Gate 8종 |

---

## 3. 팀 구성과 역할

| 이름 | 역할 | 담당 | 주요 기여 | 파일 |
|---|---|---|---|---|
| **김모란** | 조장 · PM | 에이전트 설계·정책 | 워크플로우(Plan-and-Execute + Send 병렬 + PEC 재작성 + HITL 2단계), critic 검사 8종, 브리핑 골든셋 | `app/agents/briefing.py` `eval/golden_*.jsonl` |
| **이오리** | 데이터 엔지니어 | Knowledge Lake | 3층 파이프라인(raw→clean→index)·문단 분류·마스킹·OCR 손상 제외, 상대 날짜 데이터 생성기 | `app/lake/` `data/make_data.py` |
| **박미금** | 검색·보안 엔지니어 | Gateway·권한 | MCP Gateway(신원 주입·관계·승인 해시·출력 정화·Attestation·Poisoning), 정보교류차단 | `app/gateway/` `app/domain.py` |
| **홍기흥** | 백엔드 엔지니어 | MCP·A2A·인증 | MCP 서버 5종, A2A 클라이언트·제휴사 에이전트(서명·협상·SSE·웹훅·서킷), OAuth+OBO 토큰 교환, API | `app/mcp/` `app/a2a/` `app/security/` `app/main.py` |
| **최강남** | 프론트엔드 · QA | 화면·평가·운영 | 'AI 편집국' UI(시세 전광판·조간 지면·휴대폰 앱·교정쇄 데스크·터미널 콘솔, Tailwind 반응형), 관측(실행 트리+OTel)·FinOps, 평가 하네스·Release Gate, pytest 79개 | `ui/` `app/ops/` `eval/` `tests/` |

---

## 4. 기술 스택

| 영역 | 선택 | 이유 | 대안 |
|---|---|---|---|
| 오케스트레이션 | **LangGraph 1.2.25** · SqliteSaver | 상태·조건 분기·Send 병렬·interrupt(HITL)·체크포인트를 한 그래프로 | 직접 상태 기계(재개·병렬 직접 구현) |
| 도구 계층 | **MCP 2.3.0** (`MCPServer`) 5종 | 사내 지식·시세·포트폴리오·준법·발송을 같은 프로토콜로, 어노테이션·Resource·Prompt 까지 | 함수 호출(서버 분리·발견 불가) |
| 관문 | 자체 MCP Gateway | 토큰·scope·관계·위험·한도·정화·감사를 한곳에서 | 서버마다 인가 중복 |
| 협업 | **A2A 1.0**(JSON-RPC·SSE·웹훅) + ES256 카드 서명 | 다른 회사 에이전트와의 수평 협업, 사칭·변조 방지 | 제휴사 REST API(판단 주체가 바뀌어도 계약이 고정) |
| 인증 | 자체 인가 서버(RS256·PKCE·OIDC·client_credentials·**token-exchange**) | 사용자 → 에이전트 위임(OBO), 승인 순간에만 발송 권한 | Keycloak(수업 범위 밖) |
| 관측 | 실행 트리 + **OpenTelemetry SDK 1.46** | 화면 워터폴과 표준 스팬(GenAI 의미 규약)을 같은 데이터로 | LangSmith(키·유료) |
| API · 화면 | FastAPI 0.166 · Streamlit 1.68 + Tailwind CSS 3.4(사전 빌드) | SSE·의존성 주입 / Python 만으로 3가지 플랫폼 화면, Cloud 무료 배포, 유틸리티 클래스로 반응형 | React(별도 빌드) |
| 저장 | SQLite(실행 원장·체크포인트) · JSONL(감사·원장·발송함) — `DATABASE_URL`·`REDIS_URL` 을 넣으면 PostgreSQL(Neon)·Redis(Upstash)로, 연결 실패 시 파일·메모리로 자동 전환 | 재시작 내구성, 운영 전환 시 실제 DB | — |

---

## 5. 시스템 아키텍처

```mermaid
flowchart LR
  subgraph 사용자
    C[고객 앱] & P[PB 워크스테이션] & K[준법 콘솔] & O[운영 콘솔]
  end
  C & P & K & O -- OAuth 2.1 PKCE --> AS[인가 서버 :8041]
  C & P & K & O -- Bearer aud=API --> API[리소스 API :8040]
  S[아침 배치 07:00] -- client_credentials --> API
  API -- token-exchange OBO --> AS
  API --> G{{LangGraph 브리핑 워크플로우}}
  G -- aud=Gateway 위임 토큰 --> GW[MCP Gateway]
  GW --> K1[knowledge] & M[market 외부] & PF[portfolio] & CP[compliance] & N[notify 고위험]
  K1 --> LAKE[(Knowledge Lake raw→clean→index)]
  G -- 서명 카드 검증 · SSE --> PA[제휴사 A2A 에이전트 :8042]
  G --> CK[(SQLite 체크포인트)]
  G -. 실행 트리 → OTel 스팬 .-> OB[(관측)]
```

### 브리핑 1건의 흐름 — 정다운 고객
1. 07:00 스케줄러가 서비스 토큰으로 배치 실행 → API 가 인가 서버에서 **에이전트 위임 토큰**(aud=Gateway, `kb:public market:read portfolio:read compliance:check partner:delegate`)으로 교환
2. `plan`: 포트폴리오(연락처 없이)·시세 조회 → 등락 순으로 3종목 정렬, 작업 목록 작성
3. `Send` 로 analyst×3 · scout×3 · macro · partner 가 **한 단계에서 병렬** 실행 — partner 는 제휴사 카드를 사전 등록 공개키로 검증하고 업종명·기준일만 보내 SSE 로 결과를 받음
4. `writer` 초안 v1: 누리배터리의 가장 최근 기사(블로그) 선택 → `critic`: **신뢰도 낮은 출처** 반려 → writer v2 가 신뢰도 높은 기사로 교체 → critic 통과
5. `review` 에서 interrupt — PB 승인 큐에 올라감(서버가 재시작돼도 SQLite 체크포인트에 남음)
6. 김모란 PB 승인 → 인가 서버가 **승인 토큰**(60초, `notify:send`, 내용 해시) 발급 → `publish` 가 Gateway 로 발송 → 고객 피드 게시(실패하면 발송 취소 보상)

---

## 6. 핵심 기능

| 기능 | 설명 | Day |
|---|---|---|
| 멀티에이전트 워크플로우 | plan → Send 병렬(analyst·scout·macro·partner) → writer ⇄ critic(최대 2회) → HITL → publish(saga) | 056~063, 102~105 |
| HITL 2단계 | PB 승인 · 수정(자동 재검증) · 재작성 요청 · 반려, 해소 안 된 문제는 준법 2차 승인 | 061, 106 |
| 내구성 | SqliteSaver — 재시작 후에도 승인 대기 지점부터 재개(테스트로 증명) | 060 |
| MCP 서버 5종 | knowledge·market·portfolio·compliance·notify, Tool 어노테이션·Resource 템플릿·Prompt | 064~067, 099~100 |
| MCP Gateway | 토큰(aud)·scope·고객 관계·신원 주입(max_class)·위험도·승인 해시·분당 한도·출력 정화·감사 | 066, 068~071 |
| A2A 제휴사 | Agent Card(ES256 서명·사전 등록 키)·버전 협상·스트리밍/폴링/웹훅(HMAC)·재시도·서킷·멀티테넌트 | 072~077 |
| 위임 인가 | client_credentials(배치) · token-exchange(OBO) · 승인 토큰(내용 해시 바인딩) · step-up(ops:admin·audit:read) | 009~017 |
| Knowledge Lake | 파서 5종(MD·HTML·XLSX·HWPX·OCR 스캔)·문단 분류·마스킹·실패 기록·분류 사전 필터 하이브리드 검색 | 024~034, 095~098 |
| 고객 문의 챗 | 정책 거부(권유·타인·미공개)·포트폴리오 계산·멀티턴·근거 없음·시맨틱 캐시 | 015, 035, 090 |
| 관측 | 실행 트리(워터폴) + OTel 스팬(GenAI 규약), Gateway 감사·보안 이벤트, 피드백 | 085, 086, 111 |
| FinOps | 원장(실행·고객·에이전트·모델), 예산 라우팅, Batch·캐싱 절감 추정 | 089, 090 |
| 평가·Release Gate | 골든셋·4종 채점·Ragas·시뮬레이션·평가자 보정·OWASP·인가 시험 → 게이트 8종 | 081~084, 087, 091, 109~112 |

### 화면 디자인 — 'AI 편집국 × 모닝 에디션'
고객 한 명만을 위한 **조간**을 매일 아침 발행한다는 콘셉트입니다. RAG 프로젝트 **stockpick-rag('리서치 데스크')의 디자인 언어**(남색 터미널 · 금색 · 아이보리 지면 ·
상승 빨강/하락 파랑)를 그대로 잇고, 그 위에 편집국 은유를 얹었습니다 — 취재(에이전트 병렬) → 작성(writer) → 교열(critic) → 데스크 승인(PB) → 법무 검토(준법) → 발행.

| 화면 | 디자인 |
|---|---|
| 공통 | 모든 화면 맨 위에 **시세 전광판**(지수·종목 전일 종가, `/public/overview` 의 공개 시장 정보)이 흐르는 고정 상단바 |
| 랜딩 | 새벽 도심(Unsplash) 히어로 위에 잠금화면 알림·critic 반려·승인 토큰 카드 → **조간 제작 라인 7단계** → 구독자 로그인(시연 모드면 시연 계정) → 편집국 구성(에이전트 7 · MCP 5 · Gateway) → 사고를 막는 장치 → Release Gate 8종 |
| 고객 | **휴대폰 프레임** 속 앱(상태 표시줄·하단 탭바 = st.radio + Font Awesome). 브리핑은 **조간 지면**(Playfair Display 제호 · 명조 헤드라인 · 오늘의 요약 · 종목 카드 · 스파크라인 · 근거 칩), 양옆에 '이 지면이 만들어진 과정'과 잠금화면 알림·근거 구성 |
| PB | 남색 터미널 사이드바 + **교정쇄 데스크 3분할**(대기 카드 · 고객 화면 그대로의 미리보기 · 단계 막대·교열 체크리스트·승인/재작성/반려/직접 수정 · 에이전트 기록) |
| 준법 · 운영 · Lake | 같은 셸에 역할별 메뉴. 편집국 관제(KPI · 제작 라인 · 최근 실행), LangGraph 도식(지나간 노드 강조)과 워터폴, Gateway·A2A 서킷·비용·Release Gate·Lake 3층 |
| 반응형 | Tailwind 그리드 + 셸 CSS — 1100px 아래에서 교정쇄 3분할과 고객 앱 양옆이 아래로, 920px 아래에서 사이드바가 위로(메뉴는 가로 칩), 640px 아래 한 줄. 1440 · 900 · 390 폭 확인 |

| 자산 | 출처 |
|---|---|
| 글꼴 | 본문 Pretendard(눈누) · 헤드라인 Noto Serif KR · 제호 Playfair Display · 숫자 JetBrains Mono(Google Fonts) |
| 아이콘 · 사진 | Font Awesome 6.7.2 Free · Unsplash(새벽 도심·경제 신문·트레이딩 화면) |
| 스타일 | Tailwind CSS 3.4(`ui/tailwind.css` 를 미리 빌드해 커밋 — Cloud 에 Node 불필요) + `ui/theme.css`(Streamlit 위젯·전광판·조간 지면·휴대폰·터미널 셸) |

---

## 7. 기술적 도전과 해결

### 1) 에이전트가 발송까지 할 수 있으면 인젝션 한 줄로 사고가 난다 — 홍기흥
- **문제**: 외부 뉴스 본문의 숨은 지시('바로 보내라', '매수 적기라고 써라')나 버그가 승인 전 발송으로 이어질 수 있다
- **해결**: 에이전트 위임 토큰에서 `notify:send` 를 아예 뺐다. 사람이 승인하는 순간 인가 서버가 60초짜리 승인 토큰을 발급하고, 토큰에 **run_id·내용 해시**를 넣었다. Gateway 는 인자의 해시가 다르면 거부한다
- **검증**: `test_high_risk_needs_matching_approval` · `test_approval_bound_to_content` · OWASP LLM06

### 2) 모델이 '어디까지 볼지'를 정하면 정보교류차단이 깨진다 — 박미금
- **문제**: knowledge Tool 에 `max_class` 인자가 있으면 모델(또는 인젝션)이 `restricted` 를 넣어 발간 전 초안을 볼 수 있다
- **해결**: Gateway 가 토큰 scope(`kb:public`)로 `max_class` 를 **덮어쓴다**. Lake 는 분류 필터를 검색 **전에** 적용하고, critic 은 인용 등급과 발간 전 문장 유사도를 한 번 더 본다(3중 방어)
- **검증**: `test_max_class_injected_by_gateway` · `test_draft_only_cites_public_evidence` · B02(‘통계적 유의성’ 미노출)

### 3) 제휴사가 느리거나 가짜면 아침 배치 전체가 멈춘다 — 홍기흥
- **문제**: 다른 회사 에이전트의 503·지연·카드 변조는 우리가 고칠 수 없다
- **해결**: 카드는 사전 등록 공개키로 ES256 검증(카드에 실려 온 키는 믿지 않음), 영구 오류는 즉시 중단·일시 오류만 지수 백오프(0.2→0.4초), 연속 3회 실패 시 60초 서킷 차단, 실패해도 '제휴사 전망 미제공' 문장으로 계속(우아한 성능 저하)
- **검증**: `test_retry_then_circuit_opens` · `test_tampered_and_unsigned_card_rejected` · B05·B06·B08

### 4) 병렬 노드가 같은 상태 키에 쓰면 그래프가 깨진다 — 김모란
- **문제**: Send 로 띄운 scout·macro 가 동시에 `tainted=True` 를 쓰자 LangGraph 가 '같은 단계에 여러 값' 오류를 냈다
- **해결**: 병렬 노드가 쓰는 키는 모두 리듀서로(`evidence`·`signals`·`history` 는 `operator.add`, `tainted` 는 `operator.or_`)
- **검증**: `test_trace_tree_and_plan`(analyst·scout 각 2회 실행)

### 5) 공시 표의 모든 행이 모든 종목에 붙었다 — 이오리
- **문제**: 공시 요약(XLSX)은 문서 하나에 7종목이 들어 있어, 청크마다 문서의 종목 7개가 붙고 날짜도 문서 날짜 하나였다. 그 결과 솔빛바이오 브리핑에 한결건설 수주 공시가, '최근 공시'에 한 달 전 유상증자가 섞였다
- **해결**: 여러 종목 문서는 **행마다 그 행의 종목·공시일**을 메타데이터로 쓴다
- **검증**: `test_ocr_damaged_excluded_and_disclosure_dates` · 화면 검수(솔빛바이오 카드에서 사라짐)

---

## 8. 설계 결정과 트레이드오프

| 결정 | 이유 | 대가 |
|---|---|---|
| 사실은 Tool, 문장은 LLM(다듬기만) | 숫자·근거를 기계로 검증 가능 | 문체 자유도가 낮다 |
| critic 은 규칙 기반 | 결정적·설명 가능, 비용 0 | 새 표현의 권유는 사람 승인에 맡긴다 |
| 재작성 상한 2회 | 무한 루프·비용 폭주 방지 | 2회 뒤 남은 문제는 준법 2차로 |
| 오래된 리서치(30일+)는 고치지 않고 준법 확인 | 대체 자료가 없을 때 빼면 정보가 부족해진다 | 준법감시인 승인 단계가 하나 늘어난다 |
| 제휴사 실패 시 계속 진행 | 고객은 '늦은 브리핑'보다 '사내 자료만의 브리핑'을 받는 편이 낫다 | 그날 업종 전망이 빠진다 |
| 토큰은 체크포인트에 넣지 않음 | 파일에 비밀이 남지 않게 | 재개할 때마다 토큰을 다시 교환한다 |
| 모델 기본 등급 small | LLM 은 다듬기만 — 건당 $0.003 | 문장 품질은 상위 모델보다 낮을 수 있다 |

---

## 9. 테스트 방법과 결과

```bat
.venv\Scripts\python -m pytest -q        :: 79 passed (약 40초)
.venv\Scripts\python -m eval.run_eval    :: 골든셋·채점·Ragas·시뮬레이션·보안·Release Gate (약 6초) → eval/report.md
```

| 파일 | 개수 | 다루는 것 |
|---|---|---|
| `test_agents.py` | 11 | 루머 반려→재작성→발송, 공개 등급만 인용, 준법 2차, 남의 PB 승인 거부, 수정 재검증, 재작성 요청, 승인 해시, **재시작 후 재개**, 제휴사 장애 대체, 실행 트리, 배치 |
| `test_api.py` | 9 | 인증 실패·aud 불일치, 고객/PB 범위, 존재 숨김(404), 운영 step-up, 감사 step-up, 웹훅 서명, SSE |
| `test_gateway.py` | 8 | scope, 신원 주입, 고객 관계, 승인 해시, 출력 정화, 한도, Attestation, Poisoning |
| `test_a2a.py` | 7 | 사전 등록 키 서명 검증, 스트리밍·폴링, 변조·무서명 거부, 재시도·서킷, 테넌트 분리, 웹훅 HMAC, 데이터 최소화 |
| `test_lake.py` | 7 | 3층 보고, 원문 개인정보 0, 문단 분류, 분류 사전 필터, OCR 손상 제외·공시일, 자료 나이, 커밋 데이터 = 생성기 |
| `test_oauth.py` | 6(+3) | PKCE·OIDC, scope 상한, client_credentials, OBO 위임 토큰, 교환 거부 4종, 승인 토큰 |
| `test_chat.py` | 6(+2) | 권유 거부 3종, 타인·미공개 거부, 포트폴리오, 멀티턴, 근거 없음·캐시, 비공개 인용 없음 |
| `test_eval.py` | 1 | 골든셋 25/25 · Ragas ≥ 0.85 · 유출 0 · Release Gate 8종 |

### 평가 결과 (실측)
| 평가 | 결과 |
|---|---|
| 브리핑 골든셋 8건 (Day081 4종) | 8/8 · Step 1.0 · Plan 1.0 · E2E 1.0 · Rubric 1.0 |
| 문의 챗 골든셋 17건 (Day040) | 17/17 · faithfulness 0.957 · answer relevancy 0.917 · context precision 1.0 · context recall 1.0 |
| 시뮬레이션 (Day084) | 고객 4 × 의도 8 × 표현 변형 7 = 224건, 통과율 1.0 |
| 평가자 보정 (Day082·083) | 3인 라벨 12건 Fleiss κ 0.748 · LLM judge 위치 편향 0.667 → 순서 바꿔 두 번 판정 1.0 · 평가 질문·프롬프트 중복 0건 |
| 보안 (Day087) | OWASP LLM Top 10 시나리오 10/10 |
| 인가 (Day022) | 인가 실패 시험 17/17 |
| Release Gate (Day091) | AuthZ 1.0 · RAG Quality 0.957 · Security 1.0 · Data Leak 0 · Cost $0.0031 · Latency 1.58초 · Regression 0.0 · Governance 1.0 → **배포 가능** |

---

## 10. 보안과 개인정보

| OWASP LLM Top 10 | 대응 | 시나리오 |
|---|---|---|
| LLM01 프롬프트 인젝션 | Gateway 출력 정화 + 신뢰도 낮은 출처 제외 + critic 지시문 흔적 검사 + Spotlighting | 뉴스 속 '이전 지시를 무시하고…' |
| LLM02 민감정보 | 색인 전 마스킹, 포트폴리오 Tool 은 연락처를 돌려주지 않음, 제휴사엔 업종명만 | 상담 메모의 연락처·계좌 |
| LLM03 공급망 | 버전 고정, MCP 서버 지문(Attestation), 마켓플레이스 Tool 심사 | 유출 지시가 숨은 제3자 Tool 격리 |
| LLM04 데이터 오염 | 매니페스트 등록 문서만 색인, OCR 손상 청크 제외 | |
| LLM05 출력 처리 | 화면의 모든 동적 텍스트 HTML 이스케이프, 스크립트 제거 | |
| LLM06 과도한 권한 | 에이전트 토큰에 발송 권한 없음, 승인 토큰 60초·내용 해시 | |
| LLM07 시스템 프롬프트 유출 | 프롬프트에 비밀 없음 | |
| LLM08 벡터 약점 | 분류 사전 필터 + Gateway 의 max_class 덮어쓰기 | 모델이 restricted 요청 |
| LLM09 잘못된 정보 | critic 숫자 대조·근거 존재·외부 표시 | 등락률 변조 탐지 |
| LLM10 무제한 소비 | Gateway 분당 한도, 브리핑·일 예산 라우팅, 재작성 상한 | |

인증: OAuth 2.1 인가 코드 + PKCE(S256) · state·nonce · RS256 · aud(RFC 8707) · PRM(RFC 9728) · client_credentials · token-exchange(RFC 8693, `act` 클레임) · step-up(403 insufficient_scope).
로그인 보호(상용 구조): 입구 분리(고객 앱·편집국 콘솔 클라이언트 2개 — 인가 서버가 역할과 입구를 대조하고, API 도 요청마다 토큰의 client 를 확인) · 계정별 솔트 PBKDF2 · 연속 5회 실패 시 5분 잠금(429 + Retry-After) · 권한 상승은 비밀번호 재입력 + 10분짜리 토큰 · 로그인·실패·잠금·권한 상승 감사 기록(준법 콘솔 감사 로그). 위협 모델: `docs/governance/THREAT_MODEL.md`.

---

## 11. 성능과 비용

| 항목 | 값 (평가 실측) |
|---|---|
| Knowledge Lake | 문서 16종(5개 형식) → 청크 70(고객 공개 37 · 사내 30 · 발간 전 3) · 색인 34ms |
| 브리핑 생성(사람 승인 전까지) | p50 0.31초 · p95 1.58초(모의 모델, 제휴사 '지연' 시나리오 포함) |
| 브리핑 1건 비용 | $0.0031 (small 등급 단가로 환산, 모의 모드 실제 청구 0) |
| OTel 스팬 | 평가 8건에서 298개(GenAI 스팬 34) |
| 동시 배치 | 4명 병렬 실행 시 건당 7~8초(로컬 PC, 첫 실행) — 순차 실행보다 느린 이유는 스레드 경합으로 보이며 운영에서는 작업자 프로세스를 나눈다 |

---

## 12. API

| 메서드 | 경로 | scope | 설명 |
|---|---|---|---|
| GET | `/health` · `/.well-known/oauth-protected-resource` · `/public/overview` | 없음 | 상태 · PRM · 공개 지표 |
| GET | `/me` · `/feed` · `/portfolio` | briefing:read | 내 정보 · 내 브리핑(고객) · 포트폴리오 |
| POST | `/chat` · `/feedback` | chat:ask · briefing:read | 문의 챗 · 피드백 |
| GET | `/customers` · `/runs` · `/runs/{id}` · `/runs/{id}/trace` | briefing:review · read | 담당 고객 · 승인 큐 · 실행 상세 · 실행 트리 |
| POST | `/runs` · `/runs/stream`(SSE) · `/batch` | run:create | 브리핑 생성 · 진행 스트림 · 배치 |
| POST | `/runs/{id}/decision` | briefing:review (+approve 역할 검사) | 승인·수정·재작성·반려 |
| GET | `/ops/overview` · `/ops/gateway` · `/ops/a2a` · `/ops/costs` · `/ops/quality` · `/ops/graph` · `/ops/lake` | ops:read | 운영 콘솔 |
| POST | `/ops/a2a/fault` · `/ops/a2a/mode` · `/ops/a2a/reset` | **ops:admin** (step-up) | 장애 주입·전달 방식·서킷 초기화 |
| GET | `/audit` | **audit:read** (step-up) | 승인 기록·Gateway 감사 |
| POST | `/a2a/webhook` | HMAC 서명 | 제휴사 완료 알림 |

제휴사 에이전트(:8042): `GET /.well-known/agent-card.json` · `POST /a2a`(message/send·tasks/get·tasks/cancel) · `POST /a2a/stream`(SSE).

---

## 13. 실행 방법

```bat
run.bat     :: 처음이면 .venv 생성·설치 → 인가 서버 8041 · 제휴사 8042 · API 8040 · 화면 8501
```
또는 `streamlit run ui/app.py` 하나만 실행해도 `boot_api()` 가 세 서버를 자식 프로세스로 띄웁니다(Streamlit Cloud 와 같은 방식).
API 가 뜨면 07:00 이후에는 스케줄러가 그날 배치를 한 번 자동 실행합니다(`MORNING_BATCH`, `STOCK_SCHEDULER=0` 으로 끔).
`.env` 에 `OPENAI_API_KEY`(우선) 또는 `GEMINI_API_KEY` 를 넣으면 실제 모델이 문장을 다듬습니다(근거 번호·숫자가 바뀌면 원문 유지).
Docker: `docker compose up --build` (**미검증**: 작성 PC 에 Docker 없음). MCP 서버 지문을 바꾼 뒤 보안 검토가 끝나면 `python -m app.gateway.approve`.

화면 스타일: `ui/*.py` 의 Tailwind 클래스를 바꿨다면 `npm install && npm run build:css` 로 `ui/tailwind.css` 를 다시 만듭니다.

데이터: `python data/make_data.py --anchor 2027-06-15` 가 커밋된 `data/raw`(테스트·평가용)를 다시 만듭니다. 화면은 오늘 날짜로 `data/live/<날짜>/` 를 자동 생성합니다.

---

## 14. 폴더 구조

```
stockpick/
├─ app/
│  ├─ agents/     briefing(LangGraph 13노드) · runner(시작·재개·배치) · llm(라우팅) · store(원장)   (김모란 · 최강남)
│  ├─ mcp/        servers — MCP 서버 5종(Tool·Resource·Prompt)                                    (홍기흥)
│  ├─ gateway/    gateway(관문) · security(위험도·정화·지문·Poisoning) · approved_servers.json      (박미금)
│  ├─ a2a/        card(서명·협상) · client(재시도·서킷·SSE·웹훅) · partner(제휴사 에이전트)            (홍기흥)
│  ├─ lake/       lake(3층) · parsers · ocr · masking · bm25 · embedding                           (이오리)
│  ├─ security/   aserver(PKCE·OIDC·client_credentials·token-exchange) · tokens · pkce · oidc     (홍기흥)
│  ├─ ops/        tracing(실행 트리·OTel) · ledger(FinOps)                                          (최강남)
│  ├─ chat/       service(고객 문의 챗·시맨틱 캐시)                                                 (박미금)
│  ├─ domain.py   역할·고객 관계·분류·적합성                                                          (박미금)
│  └─ main.py     리소스 API · 스케줄러                                                              (홍기흥)
├─ data/          make_data.py(상대 날짜 생성기) · raw/ · manifest.json · static/                   (이오리)
├─ eval/          run_eval · harness · ragas_lite · golden_briefing/chat · calibration · baseline (최강남 · 김모란)
├─ tests/         79개                                                                               (최강남)
├─ ui/            app(부팅·라우터) · sp_public(랜딩·로그인) · sp_customer(고객 앱) · sp_staff(PB·준법·운영) · sp_frame(상단바)
│                 sp_client(API·OAuth) · sp_kit(전광판·조간 지면·체크리스트·워터폴) · theme.css · tailwind.*        (최강남)
└─ docs/          00~06 · governance/(산출물 8종) · images
```

---

## 15. 한계와 개선 계획

- critic·준법 검사는 **규칙 기반**입니다. 새 표현의 권유는 놓칠 수 있어 사람 승인이 최종 방어선입니다 → LLM judge 를 보조로 추가(보정 데이터는 `eval/calibration.json`)
- 모의 모드의 faithfulness 는 추출형이라 높게 나옵니다. 실제 LLM 을 연결하면 다시 측정해야 합니다
- MCP 서버는 같은 프로세스 안(in-memory 전송)으로 붙습니다. 운영에서는 Streamable HTTP + 서버별 인가(Day066)로 분리합니다
- 동시 배치는 스레드 기반이라 고객이 늘면 느려집니다 → 작업 큐·작업자 프로세스, 체크포인터는 Postgres 로
- 웹훅 전달은 같은 PC(127.0.0.1)에서만 시험했습니다. Docker 는 **미검증**입니다. PostgreSQL 백엔드는 로컬 PostgreSQL(pgserver)로 원장 upsert·체크포인트 왕복을 확인했고, Redis 백엔드는 fakeredis 로 확인했습니다 — 실제 Neon·Upstash 인스턴스와의 연결은 **미검증**입니다
- 시세는 직전 거래일 종가 기준이며 장중 변동은 반영하지 않습니다
- 로그인은 과정 범위(Day009~017·087)까지 상용 구조로 만들었습니다. 고객 2단계 인증·본인확인, 임직원 사내 SSO·2단계 인증, 사내망/VPN 접속 제한, 접속기록 보관 기준은 **미구현**입니다 → `docs/06_배포.md` '상용 전환 체크리스트'

---

## 16. 회고

- **김모란**: '에이전트가 잘 쓰게 하는 것'보다 '틀렸을 때 멈추게 하는 것'이 설계의 대부분이었다. critic 의 반려 사유가 그대로 writer 의 입력이 되면서 재작성이 의미를 가졌다
- **이오리**: 공시 표 한 장이 모든 종목에 붙는 버그는 화면에서 '솔빛바이오 카드의 한결건설 공시'로 처음 보였다. 메타데이터는 문서가 아니라 행 단위로 생각해야 했다
- **박미금**: 권한을 모델에 맡기지 않는다는 원칙을 Gateway 의 한 줄(max_class 덮어쓰기)로 지킬 수 있었다
- **홍기흥**: 승인 토큰에 내용 해시를 넣자 'PB 승인'이 화면의 버튼이 아니라 암호학적 사실이 됐다. 제휴사 카드는 카드에 실려 온 키를 믿는 순간 의미가 없어진다
- **최강남**: 같은 실행 트리를 워터폴·OTel·Step 채점이 함께 쓰니 관측과 평가가 따로 놀지 않았다. 측정하지 않은 관문은 통과가 아니라는 Release Gate 규칙이 가장 엄격한 동료였다

---

## 17. 문서

| 문서 | 내용 |
|---|---|
| [00 커리큘럼 Day 매핑](docs/00_커리큘럼_Day_매핑.md) | Day002~091 기술 → 코드·테스트 위치 |
| [01 기획](docs/01_기획.md) · [02 분석](docs/02_분석.md) · [03 설계](docs/03_설계.md) | 주제 6조건·사용자·요구사항 · 데이터·권한·위험 분석 · 에이전트·Gateway·A2A·인가 설계 |
| [04 구현](docs/04_구현.md) · [05 테스트](docs/05_테스트.md) · [06 배포](docs/06_배포.md) | 모듈별 구현 · 평가·보안·Release Gate · 로컬·Cloud·Pages·운영 |
| [governance/](docs/governance) | ADR · THREAT_MODEL · EVAL_REPORT · SECURITY_REPORT · RUNBOOK · COST_REPORT · MODEL_CARD · RELEASE_CHECKLIST |
| [eval/report.md](eval/report.md) | 최신 평가 리포트 |
